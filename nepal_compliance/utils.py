import ast
import json

import frappe
from frappe import _
from frappe.utils import cint, flt, get_link_to_form, round_based_on_smallest_currency_fraction
from frappe.utils.safe_exec import safe_eval
from frappe.model.naming import make_autoname, validate_name
from typing import Union

REPORT_QUERY_BATCH_SIZE = 500

# A tax formula is arithmetic over taxable_salary: numbers, + - * / // %,
# comparisons, and/or/not, and conditional expressions such as
# "a if taxable_salary <= 1000000 else b", which is how the default income tax
# slab formula is written. safe_eval already blocks code execution, but it does
# not stop an expression from hanging or exhausting memory, for example
# 9**9**9, 1 << 10**10 or (0,) * 10**9. The parsed formula is checked against
# this allow list before it is evaluated, so those never reach safe_eval. The
# length limit is only a sanity bound and sits well above the default formula.
MAX_TAX_FORMULA_LENGTH = 5000
ALLOWED_TAX_FORMULA_NODES = (
    ast.Expression, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp,
    ast.Name, ast.Load, ast.Constant,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod,
    ast.UAdd, ast.USub, ast.Not, ast.And, ast.Or,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
)


def validate_tax_formula(formula):
    if not isinstance(formula, str) or not formula.strip():
        frappe.throw(_("Tax formula is missing."))

    if len(formula) > MAX_TAX_FORMULA_LENGTH:
        frappe.throw(_("Tax formula is too long. Keep it under {0} characters.").format(MAX_TAX_FORMULA_LENGTH))

    try:
        tree = ast.parse(formula.strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        frappe.throw(_("Tax formula is not a valid expression."))

    for node in ast.walk(tree):
        allowed = isinstance(node, ALLOWED_TAX_FORMULA_NODES)
        if isinstance(node, ast.Constant) and type(node.value) not in (int, float, bool):
            allowed = False
        if not allowed:
            frappe.throw(_("Tax formula contains an operation that is not allowed."))

def prevent_invoice_deletion(doc, method):
    if (doc.docstatus == 1):
        frappe.throw(_(f"Deletion of {doc.name} is not allowed due to compliance rule."))

def custom_autoname(doc, method):
    try:
        full_series = doc.naming_series
        if not full_series:
            naming_field = frappe.get_meta(doc.doctype).get_field("naming_series")
            if naming_field and naming_field.options:
                options = [opt.strip() for opt in naming_field.options.split("\n") if opt.strip()]
                if options:
                    full_series = options[0]
                else:
                    frappe.throw(_("No valid naming series found for {0}").format(doc.doctype))
            else:
                frappe.throw(_("No naming series found for {0}").format(doc.doctype))
        max_attempts = 50
        for attempt in range(max_attempts):
            proposed_name = make_autoname(full_series, doc=doc)
            if not proposed_name:
                frappe.throw(_("Failed to generate name using series {0}").format(full_series))
             
            if not frappe.db.exists(doc.doctype, proposed_name):
                doc.name = proposed_name
                return

        frappe.throw(_("Could not generate unique name after {0} attempts").format(max_attempts))
    except Exception as e:
        frappe.log_error(f"Custom autoname error: {str(e)}")
        raise

def _manual_sales_invoice_settings(company):
    """Return (allowed, attachment_required) for one company's manual invoice numbering.

    Hand bills are a per-company arrangement: one company may issue them while
    another on the same site stays on the naming series, so the switches live on
    the company row rather than on the Single.
    """
    settings = frappe.get_cached_doc("Nepal Compliance Settings")
    for row in settings.get("vat_accounts") or []:
        if row.company == company:
            return (
                bool(row.get("allow_manual_sales_invoice_number")),
                bool(row.get("require_manual_sales_invoice_attachment")),
            )
    return (False, False)


def get_manual_sales_invoice_name(doc):
    """Return the hand bill number to use as the Sales Invoice name, if one was entered.

    Amendments are skipped: Frappe copies no_copy fields on amend and names the new
    document <original>-1, which is the number the bill book already accounts for.
    """
    if doc.doctype != "Sales Invoice" or doc.get("amended_from"):
        return None

    manual_no = (doc.get("manual_invoice_no") or "").strip()
    if not manual_no:
        return None

    allowed, _required = _manual_sales_invoice_settings(doc.company)
    if not allowed:
        frappe.throw(
            _("Manual Sales Invoice numbering is not enabled for Company {0}. Enable <b>Allow Manual Sales Invoice Number</b> on that company's row in Nepal Compliance Settings, or clear the <b>Manual Invoice No</b> field.").format(
                frappe.bold(doc.company)
            ),
            title=_("Manual Numbering Disabled"),
        )

    if frappe.db.exists(doc.doctype, manual_no):
        frappe.throw(
            _("Sales Invoice {0} already exists. Enter the next unused number from the bill book.").format(frappe.bold(manual_no)),
            title=_("Duplicate Manual Invoice No"),
        )

    return manual_no


def set_manual_sales_invoice_name(doc, method):
    """Name a Sales Invoice after the hand bill number entered on it.

    Runs on before_insert, which Frappe calls ahead of set_new_name, so the number
    also takes precedence over any Document Naming Rule set up for Sales Invoice.
    """
    manual_no = get_manual_sales_invoice_name(doc)
    if not manual_no:
        return

    doc.name = validate_name(doc.doctype, manual_no)
    doc.flags.name_set = True


def validate_manual_sales_invoice_name(doc, method):
    """Keep Manual Invoice No in step with the name it produced.

    read_only_depends_on only guards the form. frappe.client.set_value saves the
    document without running before_insert, so without this a changed value could
    be stored while doc.name stayed as it was, leaving the field disagreeing with
    the invoice number that the IRD registers and CBMS actually use.
    """
    if doc.doctype != "Sales Invoice" or doc.is_new() or doc.get("amended_from"):
        return

    previous = doc.get_doc_before_save()
    stored = (
        previous.get("manual_invoice_no")
        if previous is not None
        else frappe.db.get_value(doc.doctype, doc.name, "manual_invoice_no")
    )
    stored = (stored or "").strip()
    manual_no = (doc.get("manual_invoice_no") or "").strip()

    if stored:
        # Clearing it is rejected as firmly as changing it: an empty value would
        # make require_manual_sales_invoice_attachment skip the hand bill while
        # the invoice keeps its manual name.
        if manual_no != stored:
            frappe.throw(
                _("<b>Manual Invoice No</b> is the invoice number and cannot be changed or cleared after the invoice is created. It must stay {0}.").format(
                    frappe.bold(stored)
                ),
                title=_("Manual Invoice No Locked"),
            )
        return

    if manual_no and manual_no != doc.name:
        frappe.throw(
            _("<b>Manual Invoice No</b> cannot be added to an existing invoice, because it is the invoice number. Create a new invoice with the hand bill number instead."),
            title=_("Manual Invoice No Locked"),
        )


def require_manual_sales_invoice_attachment(doc, method):
    """Require the hand bill scan when a Sales Invoice carries a manual invoice number."""
    if doc.doctype != "Sales Invoice" or not (doc.get("manual_invoice_no") or "").strip():
        return

    allowed, required = _manual_sales_invoice_settings(doc.company)
    if not (allowed and required):
        return

    if not doc.get("attach_sales_invoice"):
        frappe.throw(_("<b>Attach Sales Invoice</b> is mandatory before submitting a Sales Invoice with a manual invoice number. Please attach the hand bill document."))


def set_signed_by(doc, method=None):
    """Record the submitting user, whose signature the invoice print formats show."""
    doc.signed_by = frappe.session.user


@frappe.whitelist()
def get_sales_invoice_requirements(company: str | None = None) -> dict:
    """Return one company's manual numbering requirements, for the Sales Invoice form."""
    allowed, required = _manual_sales_invoice_settings(company)
    return {
        "manual_number": int(allowed),
        "attachment": int(allowed and required),
    }


@frappe.whitelist()
def evaluate_tax_formula(formula: str, taxable_salary: Union[str, float]) -> float:
    validate_tax_formula(formula)

    try:
        taxable_salary = flt(taxable_salary)
        context = {
            'taxable_salary': taxable_salary,
            'if': lambda x, y, z: y if x else z
        }

        # Formula is evaluated using frappe safe_eval
        # nosemgrep: frappe-semgrep-rules.rules.security.frappe-codeinjection-eval
        result = safe_eval(formula, {"__builtins__": {}}, context)
        return flt(result)
    except Exception as e:
        frappe.throw(_("Invalid tax formula: {0}. Payroll calculation stopped. Please fix the formula.").format(str(e)))

def set_vat_numbers(doc, method):
    if doc.get("__islocal") and doc.is_opening == "Yes":
        if doc.doctype == "Purchase Invoice":
            if doc.supplier and not doc.vat_number:
                try:
                    supplier_vat = frappe.db.get_value("Supplier", doc.supplier, "supplier_vat_number")
                    if supplier_vat:
                        doc.vat_number = supplier_vat
                except Exception as e:
                    frappe.log_error(f"Error fetching supplier VAT: {str(e)}")
            if doc.company and not doc.customer_vat_number:
                try:
                    company_vat = frappe.db.get_value("Company", doc.company, "company_vat_number")
                    if company_vat:
                        doc.customer_vat_number = company_vat
                except Exception as e:
                    frappe.log_error(f"Error fetching company VAT: {str(e)}")
        elif doc.doctype == "Sales Invoice":
            if doc.customer and not doc.vat_number:
                customer_vat = frappe.db.get_value("Customer", doc.customer, "customer_vat_number")
                if customer_vat:
                    doc.vat_number = customer_vat
            if doc.company and not doc.supplier_vat_number:
                company_vat = frappe.db.get_value("Company", doc.company, "company_vat_number")
                if company_vat:
                    doc.supplier_vat_number = company_vat

def load_nepali_date(doc, method):
    if not hasattr(doc, "nepali_date"):
        return

    ad_field = "posting_date" if hasattr(doc, "posting_date") else (
        "transaction_date" if hasattr(doc, "transaction_date") else None
    )
    if not ad_field:
        return

    ad_value = doc.get(ad_field)
    if not ad_value:
        doc.nepali_date = None
        return

    from nepal_compliance.nepali_date_utils.utils import bs_date, nepal_compliance_enabled

    if not nepal_compliance_enabled():
        return

    bs = bs_date(ad_value)
    # bs_date() returns the input unchanged when conversion is skipped or fails;
    # only store the result when it actually differs from the AD value.
    if bs and str(bs).strip() != str(ad_value).strip():
        doc.nepali_date = str(bs).strip()

def bill_no_required(doc, method):
    if doc.doctype != "Purchase Invoice":
        return
    
    if not doc.get("bill_no") or not str(doc.bill_no).strip():
        frappe.throw(_("<b>Supplier Invoice No</b> is mandatory before submitting a Purchase Invoice. This is required for auditing."))

def check_app_permission():
    if frappe.session.user == "Administrator":
        return True

    if frappe.has_permission("Nepal Compliance Settings", ptype="read"):
        return True

    return False

def apply_pan_bill_vat_override(doc):
    """Set configured VAT to zero for a PAN/abbreviated Purchase Invoice."""
    if doc.doctype != "Purchase Invoice" or not doc.get(
        "is_pan_or_abbreviated_bill"
    ):
        return

    accounts = get_configured_vat_accounts().get(doc.company, {})
    vat_account = accounts.get("purchase")
    if not vat_account:
        frappe.throw(
            _(
                "Purchase VAT Account is required in Nepal Compliance Settings "
                "before a PAN/Abbreviated Bill can suppress VAT."
            ),
            title=_("Purchase VAT Account Not Configured"),
        )

    configured_vat_accounts = {
        account for account in accounts.values() if account
    }
    for item in doc.get("items") or []:
        detail = _parse_item_tax_rate(item.get("item_tax_rate"))
        for account in configured_vat_accounts:
            detail.pop(account, None)
        detail[vat_account] = 0
        item.item_tax_rate = json.dumps(detail)


def apply_nontaxable_item_vat_override(doc):
    """Zero the configured VAT on items flagged non-taxable.

    apply_vat_exemption_for_nontaxable_items assigns the VAT Exempt template on
    before_validate, but ERPNext's validate_item_tax_template then re-derives
    item_tax_template from the Item's own Item Tax rows and discards it, so VAT
    was still charged on exempt items. Re-apply the zero rate after ERPNext has
    rebuilt the item tax map, the same way PAN bills are handled.
    """
    if doc.doctype not in ("Sales Invoice", "Purchase Invoice"):
        return

    flagged = [item for item in doc.get("items") or [] if item.get("is_nontaxable_item")]
    if not flagged:
        return

    side = "sales" if doc.doctype == "Sales Invoice" else "purchase"
    vat_account = get_configured_vat_accounts().get(doc.company, {}).get(side)
    if not vat_account:
        return

    for item in flagged:
        detail = _parse_item_tax_rate(item.get("item_tax_rate"))
        charged = [account for account in vat_accounts(doc.company, side) if flt(detail.get(account))]
        if not charged:
            continue
        for account in charged:
            detail[account] = 0
        item.item_tax_rate = json.dumps(detail)


@frappe.whitelist()

def get_purchase_invoice_requirements() -> dict:
    """Return submit-time purchase requirements used by the form UI."""
    settings = frappe.get_cached_doc("Nepal Compliance Settings")
    return {
        "bill_date": int(bool(settings.get("require_supplier_bill_date"))),
        "attachment": int(bool(settings.get("require_purchase_invoice_attachment"))),
    }

def parse_item_vat_entry(value):
    """Return (rate, amount) from stored or ERPNext item_wise_tax_detail values.

    Accepts [rate, amount], a dict with tax_rate/tax_amount, or a bare amount
    (legacy item_vat_detail JSON written before rates were stored).
    """
    if value is None:
        return 0.0, 0.0
    if isinstance(value, dict):
        rate = value.get("tax_rate")
        if rate is None:
            rate = value.get("rate")
        amount = value.get("tax_amount")
        if amount is None:
            amount = value.get("amount")
        return flt(rate), flt(amount)
    if isinstance(value, (list, tuple)):
        rate = flt(value[0]) if len(value) > 0 else 0.0
        amount = flt(value[1]) if len(value) > 1 else 0.0
        return rate, amount
    return 0.0, flt(value)

def accumulate_item_vat(item_vat, item_key, rate, amount):
    """Add a VAT row contribution, blending rates when the same item is taxed twice."""
    prev_rate, prev_amount = parse_item_vat_entry(item_vat.get(item_key))
    amount = flt(amount)
    rate = flt(rate)
    total_amount = prev_amount + amount
    if prev_amount and prev_rate and rate and abs(prev_rate - rate) > 1e-9:
        prev_base = prev_amount / (prev_rate / 100.0)
        new_base = amount / (rate / 100.0)
        total_base = prev_base + new_base
        blended = (total_amount / total_base * 100.0) if total_base else rate
        item_vat[item_key] = [blended, total_amount]
    else:
        item_vat[item_key] = [rate or prev_rate, total_amount]

LEGACY_ITEM_WISE_TAX_FIELD = "item_wise_tax_detail"
# ERPNext 15 stored unrounded item amounts; their total differs from the row's tax by rounding only.
LEGACY_ITEM_WISE_TAX_TOLERANCE = 0.05


def parse_item_wise_tax_detail(value):
    """Return an ERPNext 15 item_wise_tax_detail value (JSON text or dict) as a dict."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return {}
    return value if isinstance(value, dict) else {}


def legacy_item_wise_tax_is_current(detail, base_tax_amount):
    """True when ERPNext 15 item amounts still add up to the tax row's amount.

    A draft saved again on ERPNext 16 keeps its old JSON in the database, but the
    row's amount is recalculated, so the two stop agreeing once the items change.
    """
    total = sum(parse_item_vat_entry(entry)[1] for entry in detail.values())
    return abs(abs(total) - abs(flt(base_tax_amount))) <= LEGACY_ITEM_WISE_TAX_TOLERANCE


def collect_item_wise_tax(rows):
    """Fold (item key, rate, amount) rows into {item key: [rate, amount]}.

    Rows of the same item are added up under one key, the way ERPNext 15 kept
    them, because the per-row split is redone from net amounts afterwards.
    """
    detail = {}
    for item_key, rate, amount in rows:
        previous = detail.get(item_key)
        detail[item_key] = [flt(rate), flt(amount) + (previous[1] if previous else 0.0)]
    return detail


def get_item_wise_tax_detail(doc, tax):
    """Item-wise amounts of one tax row as {item code or name: [rate, amount]}.

    ERPNext 16 replaced the JSON on the tax row with rows: on the document while
    taxes are being calculated, and in the Item Wise Tax Detail child table once
    it is saved. A document last calculated on ERPNext 15 still has its JSON,
    which stays the source while it agrees with the row's tax amount: the
    upgrade's conversion spreads the tax over every item when an item's tax
    rates name another account than the tax row (a renamed VAT account).
    """
    calculated = doc.get("_item_wise_tax_details")
    if isinstance(calculated, list):
        return collect_item_wise_tax(
            (row.item.get("item_code") or row.item.get("item_name"), row.rate, row.amount)
            for row in calculated
            if row.get("tax") is tax and row.get("item") is not None
        )

    legacy = parse_item_wise_tax_detail(tax.get(LEGACY_ITEM_WISE_TAX_FIELD))
    saved = [
        row
        for row in doc.get("item_wise_tax_details") or []
        if tax.get("name") and row.get("tax_row") == tax.get("name")
    ]
    if legacy and (
        not saved
        or legacy_item_wise_tax_is_current(legacy, tax.get("base_tax_amount_after_discount_amount"))
    ):
        return legacy

    item_keys = {
        item.get("name"): item.get("item_code") or item.get("item_name")
        for item in doc.get("items") or []
    }
    return collect_item_wise_tax(
        (item_keys[row.item_row], row.rate, row.amount) for row in saved if row.item_row in item_keys
    )


def add_item_wise_vat(item_vat, item_wise_tax_detail):
    """Merge one tax row's item-wise detail into the per-item VAT map."""
    detail = parse_item_wise_tax_detail(item_wise_tax_detail)
    for item_key, rate_amount in detail.items():
        rate, amount = parse_item_vat_entry(rate_amount)
        accumulate_item_vat(item_vat, item_key, rate, amount)

def taxable_base_from_vat(vat_amount, rate, net_amount, precision=2):
    """Amount VAT was charged on (net + prior rows such as excise/duty).

    Falls back to net_amount when rate is 0 (manually booked VAT, zero-rated).
    """
    if flt(rate):
        # round() matches Frappe's default banker's rounding and does not
        # depend on System Settings (flt(x, 2) can collapse to 0 without them).
        return round(flt(vat_amount) / (flt(rate) / 100.0), precision)
    return flt(net_amount)

def item_taxable_amount(item, row_vat, item_vat_map, precision=2):
    """Taxable base for one item row: VAT ÷ rate, falling back to net amount."""
    key = item.get("item_code") or item.get("item_name")
    rate, _amount = parse_item_vat_entry(item_vat_map.get(key))
    return taxable_base_from_vat(row_vat, rate, item.get("net_amount"), precision)

def tax_row_amount(tax):
    """Tax amount after discount when set, else tax_amount."""
    return flt(
        tax.tax_amount_after_discount_amount
        if tax.tax_amount_after_discount_amount is not None
        else tax.tax_amount
    )

PREVIOUS_ROW_VAT_CHARGE_TYPES = ("On Previous Row Total", "On Previous Row Amount")


def vat_charged_on_added_taxes(doc, vat_account=None):
    """True when VAT is calculated on a previous tax row (duty, excise, etc.).

    Item-net × 13% is not the VAT base in that stack, so Taxable Summary
    Refresh must not rewrite these invoices from the itemwise check.
    """
    if doc.doctype not in ("Sales Invoice", "Purchase Invoice"):
        return False
    if not vat_account:
        side = "sales" if doc.doctype == "Sales Invoice" else "purchase"
        vat_account = get_configured_vat_accounts().get(doc.company, {}).get(side)
    if not vat_account:
        return False
    accounts = {vat_account, *vat_accounts(doc.company, "sales" if doc.doctype == "Sales Invoice" else "purchase")}
    return any(
        tax.account_head in accounts
        and tax.charge_type in PREVIOUS_ROW_VAT_CHARGE_TYPES
        for tax in (doc.get("taxes") or [])
    )

VAT_EXEMPT_TEMPLATE_TITLE = "VAT Exempt"

def get_configured_vat_accounts():
    settings = frappe.get_cached_doc("Nepal Compliance Settings")
    accounts = {}
    for row in settings.get("vat_accounts") or []:
        if row.company:
            accounts[row.company] = {
                "sales": row.sales_vat_account,
                "purchase": row.purchase_vat_account,
                "purchase_import": row.get("purchase_import_vat_account"),
            }
    return accounts


def vat_accounts(company, side):
    """Every VAT ledger of a side: purchase also counts the optional Import VAT Account (customs VAT)."""
    accounts = get_configured_vat_accounts().get(company, {})
    names = [accounts.get(side)] + ([accounts.get("purchase_import")] if side == "purchase" else [])
    return tuple(dict.fromkeys(name for name in names if name))

def get_or_create_vat_exempt_template(company, vat_account, side):
    """Return the side-specific 0% VAT-exempt template, creating it if needed."""
    title = vat_exempt_template_title(side)
    taxes = [{"tax_type": account, "tax_rate": 0} for account in dict.fromkeys((vat_account, *vat_accounts(company, side)))]
    existing = frappe.get_all(
        "Item Tax Template",
        filters={"company": company, "title": title},
        pluck="name",
    )
    if existing:
        template = frappe.get_doc("Item Tax Template", existing[0])
        if sorted((row.tax_type, flt(row.tax_rate)) for row in template.taxes) != sorted(
            (row["tax_type"], 0.0) for row in taxes
        ):
            template.set("taxes", taxes)
            template.save(ignore_permissions=True)
        return template.name or existing[0]

    template = frappe.get_doc({
        "doctype": "Item Tax Template",
        "title": title,
        "company": company,
        "taxes": taxes,
    }).insert(ignore_permissions=True)
    return template.name

def apply_vat_exemption_for_nontaxable_items(doc, method):
    flagged = [item for item in doc.get("items") or [] if item.get("is_nontaxable_item")]
    if not flagged:
        return

    side = "sales" if doc.doctype == "Sales Invoice" else "purchase"
    vat_account = get_configured_vat_accounts().get(doc.company, {}).get(side)
    if not vat_account:
        frappe.msgprint(
            _("Some items are marked as non-taxable, but no {0} VAT account is configured for company {1}. VAT will still be charged on them. Please set the account under {2}.").format(
                _("Sales") if side == "sales" else _("Purchase"),
                frappe.bold(doc.company),
                get_link_to_form("Nepal Compliance Settings", "Nepal Compliance Settings", _("Nepal Compliance Settings > IRD VAT Accounts")),
            ),
            indicator="orange",
            alert=True,
        )
        return

    if not any(tax.account_head == vat_account for tax in doc.get("taxes") or []):
        return

    template_name = get_or_create_vat_exempt_template(doc.company, vat_account, side)
    for item in flagged:
        item.item_tax_template = template_name
        item.item_tax_rate = json.dumps({vat_account: 0})

@frappe.whitelist()
def is_purchase_invoice_attachment_required() -> int:
    settings = frappe.get_cached_doc("Nepal Compliance Settings")
    return int(bool(settings.get("require_purchase_invoice_attachment")))

def require_purchase_invoice_attachment(doc, method):
    if doc.doctype != "Purchase Invoice":
        return

    settings = frappe.get_cached_doc("Nepal Compliance Settings")
    if not settings.get("require_purchase_invoice_attachment"):
        return

    if not doc.get("attach_purchase_invoice"):
        frappe.throw(_("<b>Attach Purchase Invoice</b> is mandatory before submitting a Purchase Invoice. Please attach the supplier's invoice document."))

def validate_duplicate_bill_no(doc, method):
    if doc.doctype != "Purchase Invoice":
        return

    settings = frappe.get_cached_doc("Nepal Compliance Settings")
    if not settings.get("enable_duplicate_bill_no_check"):
        return

    if not doc.bill_no or not doc.supplier:
        return

    # a customs bill carries the supplier's own invoice number (CI), so it always repeats one: not checked
    if doc.get("customs_declaration_number"):
        return

    normalized_bill_no = str(doc.bill_no).strip().lstrip("0") or "0"

    fiscal_year = None
    if doc.posting_date:
        fiscal_year = frappe.db.get_value(
            "Fiscal Year",
            {
                "year_start_date": ["<=", doc.posting_date],
                "year_end_date": [">=", doc.posting_date]
            },
            ["name", "year_start_date", "year_end_date"],
            as_dict=True
        )
    if not fiscal_year:
        return

    invoices = frappe.get_all(
        "Purchase Invoice",
        filters={
            "supplier": doc.supplier,
            "docstatus": ["<", 2],
            "name": ["!=", doc.name],
            "posting_date": ["between", [fiscal_year.year_start_date, fiscal_year.year_end_date]]
        },
        fields=["name", "bill_no"]
    )

    for inv in invoices:
        existing_bill = (str(inv.bill_no or "").strip().lstrip("0") or "0")
        if existing_bill.lower() == normalized_bill_no.lower():
            supplier_name = frappe.db.get_value("Supplier", doc.supplier, "supplier_name") or doc.supplier
            invoice_link = get_link_to_form("Purchase Invoice", inv.name)
            frappe.msgprint(
                _("<b>Duplicate Bill No Detected.</b><br><br>Supplier: {0}<br>Bill No: {1}<br>Fiscal Year: {2}<br><br>Existing Invoice: {3}<br><small>Click the invoice link above to view the existing record.</small>").format(
                    f"{supplier_name} ({doc.supplier})",
                    doc.bill_no,
                    fiscal_year.name,
                    invoice_link
                ),
                indicator="red",
                alert=True,
                title=_("Duplicate Bill Number")
            )
            frappe.throw(
                _("Duplicate Bill Number '{0}' not allowed for supplier '{1}' in fiscal year '{2}'. Please check invoice {3}.").format(
                    doc.bill_no, supplier_name, fiscal_year.name, inv.name
                )
            )

SALES_DOCTYPES = ("Sales Invoice", "Sales Order")


def vat_side(doctype):
    """Return the VAT side a doctype belongs to."""
    return "sales" if doctype in SALES_DOCTYPES else "purchase"


def set_taxable_amounts(doc, method, consider_is_non_taxable_item=False):
    """Set IRD taxable summary fields and return an optional VAT calculation check.

    The normal document-event path keeps the historical item-wise VAT
    classification. The settings recompute can instead classify items solely
    from the item's Is Non-Taxable Item flag.
    """
    side = vat_side(doc.doctype)
    vat_account = get_configured_vat_accounts().get(doc.company, {}).get(side)

    item_vat = {}
    vat_amount = 0.0
    vat_divisor = 1.0
    if vat_account:
        all_vat_accounts = vat_accounts(doc.company, side)
        for tax in doc.get("taxes") or []:
            if tax.account_head not in all_vat_accounts:
                continue
            vat_amount += tax_row_amount(tax)
            add_item_wise_vat(item_vat, get_item_wise_tax_detail(doc, tax))
            if tax.get("included_in_print_rate") and flt(tax.get("rate")):
                vat_divisor = 1 + flt(tax.rate) / 100

    items = list(doc.get("items") or [])
    row_vat = distribute_item_vat(items, item_vat)
    include_added_taxes = vat_charged_on_added_taxes(doc, vat_account)

    taxable_amount = non_taxable_amount = taxable_discount = tds_taxable_amount = 0.0
    force_all_non_taxable = bool(
        doc.get("is_pan_or_abbreviated_bill")
        or (
            doc.doctype == "Purchase Invoice"
            and (not doc.get("taxes") or not flt(vat_amount))
        )
    )
    for item, item_row_vat in zip(items, row_vat, strict=True):
        amt = flt(item.get("net_amount"))
        if doc.doctype == "Purchase Invoice":
            # Taxable amount of the row for TDS; read by get_purchase_item_tds_bases.
            item._tds_taxable_amount = 0.0
        if consider_is_non_taxable_item:
            is_non_taxable = bool(
                force_all_non_taxable or item.get("is_nontaxable_item")
            )
        else:
            item_key = item.get("item_code") or item.get("item_name")
            is_non_taxable = bool(
                item.get("is_nontaxable_item")
                or not flt(parse_item_vat_entry(item_vat.get(item_key))[1])
            )
        if is_non_taxable:
            non_taxable_amount += amt
            continue
        # as printed on the bill: a non-taxable item keeps its discount inside its own amount,
        # a taxable one shows its item and invoice discount on the Discount line, before VAT.
        # The invoice-level discount comes off the net amount, which ERPNext keeps excluding VAT.
        taxable_discount += flt(item.get("distributed_discount_amount"))
        # An item-row discount is in rate terms, which include VAT on a tax-inclusive template.
        # ERPNext writes discount_amount = price_list_rate - rate on every save, so with Ignore
        # Pricing Rule a typed rate shows as a price gap, not a discount, and a rate above the
        # price list is never a negative discount.
        if not doc.get("ignore_pricing_rule"):
            taxable_discount += max(flt(item.get("discount_amount")), 0) * flt(item.get("qty")) / vat_divisor
        if include_added_taxes:
            # VAT was charged on net + prior rows (duty/excise). Use VAT ÷ rate
            # so expected VAT is 13% of that same base.
            item_taxable = item_taxable_amount(item, item_row_vat, item_vat)
        else:
            item_taxable = amt
        taxable_amount += item_taxable
        if item_applies_tds(item):
            tds_taxable_amount += item_taxable
            if doc.doctype == "Purchase Invoice":
                item._tds_taxable_amount = item_taxable

    doc.taxable_amount = taxable_amount
    if doc.doctype == "Purchase Invoice":
        # TDS base for the rows with Apply TDS ticked; not a stored field.
        doc.tds_taxable_amount = tds_taxable_amount
    doc.non_taxable_amount = non_taxable_amount
    doc.vat_amount = vat_amount
    doc.taxable_discount = taxable_discount
    doc.bill_subtotal = taxable_amount + non_taxable_amount + taxable_discount
    if doc.doctype in ("Sales Invoice", "Purchase Invoice"):
        from nepal_compliance.excise import _company_excise_config

        excise_account, record_separately = _company_excise_config(doc.company)
        if excise_account and record_separately:
            # a licensed company keeps excise as a tax row; folded excise is set by excise.py
            doc.excise_amount = sum(
                tax_row_amount(tax) for tax in doc.get("taxes") or [] if tax.account_head == excise_account
            )
    if vat_account:
        # Freeze the item-wise VAT alongside the summary. The IRD registers prefer
        # this stored map over a live recompute, so writing it here keeps the
        # per-item figures and the summary on the invoice from drifting apart.
        # Left untouched when no VAT account is configured, so the registers keep
        # falling back to the live breakup rather than reading an empty map.
        doc.item_vat_detail = json.dumps(item_vat)
    # Bill Total is grand_total plus TDS: ERPNext deducts TDS from grand_total,
    # IRD wants the billed value (net + VAT) before withholding.
    set_bill_total(doc, vat_account)

    if not consider_is_non_taxable_item:
        return None

    expected_vat = flt(taxable_amount * 0.13, 2)
    recorded_vat = flt(vat_amount, 2)
    difference = flt(recorded_vat - expected_vat, 2)
    return {
        "expected_vat": expected_vat,
        "recorded_vat": recorded_vat,
        "vat_difference": difference,
        "has_vat_mismatch": abs(difference) >= 0.01,
        "vat_on_added_taxes": include_added_taxes,
    }


def vat_free_item_keys(doc):
    """Jinja: keys (item code, else name) of doc's items that carry no VAT in its stored item_vat_detail.

    set_taxable_amounts counts these items as non-taxable, so the VAT invoice prints
    them the same way. Empty when the map was never stored.
    """
    if not doc.get("item_vat_detail"):
        return []
    item_vat = frappe.parse_json(doc.item_vat_detail) or {}
    keys = {item.get("item_code") or item.get("item_name") for item in doc.get("items") or []}
    return sorted(key for key in keys if not flt(parse_item_vat_entry(item_vat.get(key))[1]))


BILL_SUMMARY_FIELDS = (
    "bill_subtotal", "excise_amount", "taxable_discount", "non_taxable_amount", "taxable_amount", "vat_amount",
    "summary_grand_total",
)


@frappe.whitelist()
def get_bill_summary(doc: str | dict) -> dict | None:
    """Bill Summary figures for a form that is still being edited, so they follow the items before a save.

    Runs ERPNext's own totals on the unsaved document, which also spreads the invoice discount
    over the items, then the same summary the save writes. Nothing is stored.
    """
    doc = frappe.get_doc(frappe.parse_json(doc))
    if doc.doctype not in ("Sales Invoice", "Purchase Invoice", "Sales Order"):
        frappe.throw(_("A Bill Summary is not available for {0}.").format(_(doc.doctype)))
    frappe.has_permission(doc.doctype, "write", throw=True)
    try:
        doc.calculate_taxes_and_totals()
        set_taxable_amounts(doc, None)
    except frappe.ValidationError:
        # a half-filled form cannot be totalled yet; the save shows the reason
        frappe.clear_messages()
        return None
    return {fieldname: doc.get(fieldname) for fieldname in BILL_SUMMARY_FIELDS}

def get_vat_breakup(invoice_doctype, invoice_company_map):
    """
    Return per-invoice VAT amounts from the invoice's taxes table, considering only
    the tax rows whose account head matches the VAT account configured for the
    invoice's company in Nepal Compliance Settings.

    Returns {invoice_name: {"item_vat": {item_code: amount}, "total_vat": float,
    "configured": bool}}.
    """
    if not invoice_company_map:
        return {}

    is_sales = invoice_doctype == "Sales Invoice"
    side = "sales" if is_sales else "purchase"
    taxes_doctype = "Sales Taxes and Charges" if is_sales else "Purchase Taxes and Charges"

    configured = get_configured_vat_accounts()
    result = {
        name: {
            "item_vat": {},
            "total_vat": 0.0,
            "configured": bool(configured.get(company, {}).get(side)),
        }
        for name, company in invoice_company_map.items()
    }
    missing = sorted({c for c in invoice_company_map.values() if c and not configured.get(c, {}).get(side)})
    if missing:
        frappe.msgprint(
            _("VAT account is not configured for the following companies: {0}. VAT amounts will be shown as 0 in this report. Please set the {1} VAT Account under {2}.").format(
                ", ".join(frappe.bold(c) for c in missing),
                _("Sales") if is_sales else _("Purchase"),
                get_link_to_form("Nepal Compliance Settings", "Nepal Compliance Settings", _("Nepal Compliance Settings > IRD VAT Accounts")),
            ),
            indicator="orange",
            alert=True,
        )

    fields = [
        "name",
        "parent",
        "account_head",
        "tax_amount",
        "tax_amount_after_discount_amount",
        "base_tax_amount_after_discount_amount",
    ]
    # ERPNext 16 no longer has the field; the column stays on a site upgraded from 15.
    if frappe.db.has_column(taxes_doctype, LEGACY_ITEM_WISE_TAX_FIELD):
        fields.append(LEGACY_ITEM_WISE_TAX_FIELD)

    tax_rows = []
    invoice_names = list(invoice_company_map)
    for start in range(0, len(invoice_names), REPORT_QUERY_BATCH_SIZE):
        tax_rows.extend(
            frappe.get_all(
                taxes_doctype,
                filters={
                    "parent": [
                        "in",
                        invoice_names[start : start + REPORT_QUERY_BATCH_SIZE],
                    ],
                    "parenttype": invoice_doctype,
                },
                fields=fields,
            )
        )

    company_accounts = {company: vat_accounts(company, side) for company in set(invoice_company_map.values())}
    vat_rows = [
        row
        for row in tax_rows
        if row.account_head in company_accounts.get(invoice_company_map.get(row.parent), ())
    ]

    # Rows whose ERPNext 15 JSON still adds up are read from it; the rest from the child table.
    legacy_detail = {}
    table_rows = []
    for row in vat_rows:
        detail = parse_item_wise_tax_detail(row.get(LEGACY_ITEM_WISE_TAX_FIELD))
        legacy_detail[row.name] = detail
        if not detail or not legacy_item_wise_tax_is_current(
            detail, row.base_tax_amount_after_discount_amount
        ):
            table_rows.append(row)
    saved_detail = get_saved_item_wise_tax_detail(invoice_doctype, table_rows)

    for row in vat_rows:
        entry = result[row.parent]
        entry["total_vat"] += flt(
            row.tax_amount_after_discount_amount
            if row.tax_amount_after_discount_amount is not None
            else row.tax_amount
        )
        detail = saved_detail.get(row.name) or legacy_detail[row.name]
        for item_key, rate_amount in detail.items():
            if isinstance(rate_amount, (list, tuple)) and len(rate_amount) > 1:
                entry["item_vat"][item_key] = entry["item_vat"].get(item_key, 0.0) + flt(rate_amount[1])

    return result


def get_saved_item_wise_tax_detail(invoice_doctype, tax_rows):
    """Item Wise Tax Detail rows of the given tax rows as {tax row name: {item key: [rate, amount]}}."""
    if not tax_rows or not frappe.db.exists("DocType", "Item Wise Tax Detail"):
        return {}

    tax_row_names = {row.name for row in tax_rows}
    parents = sorted({row.parent for row in tax_rows})
    collected = {}
    for start in range(0, len(parents), REPORT_QUERY_BATCH_SIZE):
        batch = parents[start : start + REPORT_QUERY_BATCH_SIZE]
        item_keys = {
            item.name: item.item_code or item.item_name
            for item in frappe.get_all(
                f"{invoice_doctype} Item",
                filters={"parent": ["in", batch], "parenttype": invoice_doctype},
                fields=["name", "item_code", "item_name"],
            )
        }
        details = frappe.get_all(
            "Item Wise Tax Detail",
            filters={"parent": ["in", batch], "parenttype": invoice_doctype},
            fields=["tax_row", "item_row", "rate", "amount"],
            order_by="parent, idx",
        )
        for detail in details:
            if detail.tax_row in tax_row_names and detail.item_row in item_keys:
                collected.setdefault(detail.tax_row, []).append(
                    (item_keys[detail.item_row], detail.rate, detail.amount)
                )
    return {tax_row: collect_item_wise_tax(rows) for tax_row, rows in collected.items()}


def distribute_item_vat(items, item_vat_map):
    """
    Split item_code-level VAT (from item_wise_tax_detail) across individual item
    rows, proportionally to each row's net_amount. The last row of each item code
    takes the residual so the distributed amounts always sum back to the map total.

    Returns a list of VAT amounts aligned with `items` by index.
    """
    groups = {}
    for idx, item in enumerate(items):
        key = item.get("item_code") or item.get("item_name")
        groups.setdefault(key, []).append(idx)

    row_vat = [0.0] * len(items)
    for key, idxs in groups.items():
        total_vat = parse_item_vat_entry(item_vat_map.get(key))[1]
        total_net = sum(flt(items[i].get("net_amount")) for i in idxs)
        allocated = 0.0
        for pos, i in enumerate(idxs):
            if pos == len(idxs) - 1:
                share = total_vat - allocated
            else:
                share = (total_vat * flt(items[i].get("net_amount")) / total_net) if total_net else 0.0
            row_vat[i] = share
            allocated += share

    return row_vat

VAT_TAXABLE_TEMPLATE_TITLE = "Nepal Tax"

def vat_exempt_template_title(side):
    """Return the stable side-specific title for a VAT-exempt template."""
    return f"{VAT_EXEMPT_TEMPLATE_TITLE} ({'Sales' if side == 'sales' else 'Purchase'})"


def format_vat_rate(rate):
    """Return a stable compact rate string for Item Tax Template titles."""
    value = flt(rate)
    return f"{value:.6f}".rstrip("0").rstrip(".")

def vat_taxable_template_title(side, rate):
    """Return the stable side-and-rate-specific taxable VAT template title."""
    label = "Sales" if side == "sales" else "Purchase"
    return f"{VAT_TAXABLE_TEMPLATE_TITLE} ({label} - {format_vat_rate(rate)}%)"

def get_or_create_vat_taxable_template(company, vat_account, side, rate):
    """Return a side-and-rate-specific VAT template without changing its rate."""
    rate = flt(rate)
    if rate <= 0:
        frappe.throw(_("Taxable VAT rate must be greater than zero."))

    title = vat_taxable_template_title(side, rate)
    existing = frappe.get_all(
        "Item Tax Template",
        filters={"company": company, "title": title},
        pluck="name",
    )
    taxes = [{"tax_type": vat_account, "tax_rate": rate}]
    if existing:
        template = frappe.get_doc("Item Tax Template", existing[0])
        if len(template.taxes) != 1 or flt(template.taxes[0].tax_rate) != rate:
            frappe.throw(
                _("Item Tax Template {0} does not match its VAT rate {1}%.").format(
                    frappe.bold(template.name), format_vat_rate(rate)
                )
            )
        if template.taxes[0].tax_type != vat_account:
            template.taxes[0].tax_type = vat_account
            template.save(ignore_permissions=True)
        return template.name

    template = frappe.get_doc(
        {
            "doctype": "Item Tax Template",
            "title": title,
            "company": company,
            "taxes": taxes,
        }
    ).insert(ignore_permissions=True)
    return template.name

def _parse_item_tax_rate(value):
    """Return an item tax-rate dict without discarding unrelated tax entries."""
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return {}
        return dict(parsed) if isinstance(parsed, dict) else {}
    return {}

def _managed_taxable_template_side(title):
    """Return sales/purchase for a managed rate-specific template title."""
    title = title or ""
    if title.startswith(f"{VAT_TAXABLE_TEMPLATE_TITLE} (Sales - "):
        return "sales"
    if title.startswith(f"{VAT_TAXABLE_TEMPLATE_TITLE} (Purchase - "):
        return "purchase"
    return None

def sync_managed_vat_taxable_templates(company, vat_account, side):
    """Repoint managed templates to a VAT account while preserving every rate."""
    prefix = f"{VAT_TAXABLE_TEMPLATE_TITLE} ({'Sales' if side == 'sales' else 'Purchase'} - "
    names = frappe.get_all(
        "Item Tax Template",
        filters={"company": company, "title": ["like", f"{prefix}%"]},
        pluck="name",
    )
    for name in names:
        template = frappe.get_doc("Item Tax Template", name)
        if len(template.taxes) != 1 or flt(template.taxes[0].tax_rate) <= 0:
            continue
        if template.taxes[0].tax_type != vat_account:
            template.taxes[0].tax_type = vat_account
            template.save(ignore_permissions=True)

def _legacy_vat_template_rate(template_name, company, vat_accounts):
    """Return the positive VAT rate for an eligible shared legacy template."""
    if not template_name:
        return None
    template = frappe.get_cached_doc("Item Tax Template", template_name)
    if template.company != company or _managed_taxable_template_side(template.title):
        return None
    if not (template.title or "").startswith(VAT_TAXABLE_TEMPLATE_TITLE):
        return None

    configured = {account for account in vat_accounts.values() if account}
    matching = [
        row for row in template.get("taxes") or []
        if row.tax_type in configured and flt(row.tax_rate) > 0
    ]
    if len(template.get("taxes") or []) != 1 or len(matching) != 1:
        return None
    return flt(matching[0].tax_rate)

def ensure_side_specific_item_tax_mappings(doc, method=None):
    """Allow both side/rate templates wherever a shared legacy template is allowed."""
    if doc.doctype not in ("Item", "Item Group"):
        return

    companies = get_configured_vat_accounts()
    existing = {
        (
            row.get("item_tax_template"),
            row.get("tax_category"),
            row.get("valid_from"),
            flt(row.get("minimum_net_rate")),
            flt(row.get("maximum_net_rate")),
        )
        for row in doc.get("taxes") or []
    }
    additions = []
    for row in list(doc.get("taxes") or []):
        template_name = row.get("item_tax_template")
        if not template_name:
            continue
        company = frappe.get_cached_value("Item Tax Template", template_name, "company")
        vat_accounts = companies.get(company, {})
        rate = _legacy_vat_template_rate(template_name, company, vat_accounts)
        if rate is None:
            continue

        for side in ("sales", "purchase"):
            account = vat_accounts.get(side)
            if not account:
                continue
            target = get_or_create_vat_taxable_template(company, account, side, rate)
            key = (
                target,
                row.get("tax_category"),
                row.get("valid_from"),
                flt(row.get("minimum_net_rate")),
                flt(row.get("maximum_net_rate")),
            )
            if key in existing:
                continue
            additions.append(
                {
                    "item_tax_template": target,
                    "tax_category": row.get("tax_category"),
                    "valid_from": row.get("valid_from"),
                    "minimum_net_rate": row.get("minimum_net_rate"),
                    "maximum_net_rate": row.get("maximum_net_rate"),
                }
            )
            existing.add(key)

    for values in additions:
        doc.append("taxes", values)

def apply_side_specific_vat_template(doc, method):
    """Replace the opposite-side VAT account on taxable invoice items.

    Legacy ``Nepal Tax`` Item Tax Templates were shared by Sales and Purchase
    transactions, so their single VAT ledger could only be correct for one
    side. Preserve each item's VAT rate while moving it to the configured
    side-specific template and account.
    """
    if doc.doctype not in ("Sales Invoice", "Purchase Invoice"):
        return

    side = "sales" if doc.doctype == "Sales Invoice" else "purchase"
    accounts = get_configured_vat_accounts().get(doc.company, {})
    vat_account = accounts.get(side)
    other_account = accounts.get("purchase" if side == "sales" else "sales")
    if not vat_account or not other_account or vat_account == other_account:
        return

    repaired_accounts = set()
    for item in doc.get("items") or []:
        detail = _parse_item_tax_rate(item.get("item_tax_rate"))
        source_template_name = item.get("item_tax_template")
        if not source_template_name:
            continue
        source_template = frappe.get_cached_doc(
            "Item Tax Template", source_template_name
        )
        source_side = _managed_taxable_template_side(source_template.title)
        legacy_rate = _legacy_vat_template_rate(
            source_template_name, doc.company, accounts
        )
        is_legacy_or_opposite = legacy_rate is not None or (
            source_side and source_side != side
        )
        if not is_legacy_or_opposite:
            continue

        source_account = (
            other_account
            if flt(detail.get(other_account)) > 0
            else vat_account
        )
        rate = flt(detail.get(source_account)) or flt(legacy_rate)
        if rate <= 0:
            continue
        item.item_tax_template = get_or_create_vat_taxable_template(
            doc.company, vat_account, side, rate
        )
        detail.pop(source_account, None)
        detail[vat_account] = rate
        item.item_tax_rate = json.dumps(detail)
        if source_account == other_account:
            repaired_accounts.add(other_account)

    if not repaired_accounts:
        return

    # Item Tax Template rows appear on the parent as zero-rate "On Net Total"
    # rows. Remove only that known legacy shape; preserve manual adjustments.
    doc.set(
        "taxes",
        [
            tax
            for tax in (doc.get("taxes") or [])
            if not (
                tax.account_head in repaired_accounts
                and tax.get("charge_type") == "On Net Total"
                and not flt(tax.get("rate"))
                and not tax.get("is_tax_withholding_account")
            )
        ],
    )

def is_purchase_tds_row(tax, vat_account=None):
    """True when a Purchase Invoice tax row is TDS (withholding or Deduct).

    Nepal TDS rates are not fixed, so rows are identified by ERPNext's
    withholding/deduct flags, never by rate. The configured VAT account is
    never treated as TDS.
    """
    if vat_account and tax.account_head == vat_account:
        return False
    return bool(tax.get("is_tax_withholding_account")) or tax.get("add_deduct_tax") == "Deduct"

def get_tds_amount(doc, vat_account=None):
    """Sum Purchase Invoice TDS (signed, so returns stay negative)."""
    if doc.doctype != "Purchase Invoice":
        return 0.0
    tds_amount = 0.0
    for tax in doc.get("taxes") or []:
        if is_purchase_tds_row(tax, vat_account):
            tds_amount += tax_row_amount(tax)
    return tds_amount

def set_bill_total(doc, vat_account=None):
    """Bill Total is grand_total, plus TDS on Purchase Invoice (TDS is deducted from grand_total).

    A document that rounds its total (Disable Rounded Total off) has its bill rounded the same
    way ERPNext rounds the Rounded Total, so the Bill Total, the print and the amount in words
    agree. With TDS the bill itself is rounded, not the amount left after withholding.
    """
    total = flt(doc.grand_total) + get_tds_amount(doc, vat_account)
    if flt(doc.get("rounded_total")) and not cint(doc.get("disable_rounded_total")):
        precision = doc.precision("rounded_total") if callable(getattr(doc, "precision", None)) else 2
        total = round_based_on_smallest_currency_fraction(total, doc.get("currency"), precision)
    doc.summary_grand_total = total

def invoice_ird_total(inv):
    """IRD register total: Taxable Summary Bill Total, else rounded/grand total."""
    if inv.get("summary_grand_total") is not None:
        return flt(inv.summary_grand_total)
    return flt(inv.rounded_total) or flt(inv.grand_total)

def use_legacy_ird_report_calculation():
    """Whether IRD reports should reproduce the pre-frozen calculation method."""
    settings = frappe.get_cached_doc("Nepal Compliance Settings")
    return bool(settings.get("use_legacy_ird_report_calculation"))

def legacy_ird_item_is_exempt(item, invoice_total_tax):
    """Apply the item classification used by IRD reports at commit ee01aef."""
    return bool(
        item.get("is_nontaxable_item")
        or (not flt(invoice_total_tax) and not item.get("item_tax_template"))
    )

def allocate_legacy_ird_tax(amounts, invoice_total_tax):
    """Allocate total invoice tax proportionally across legacy taxable buckets."""
    total = sum(flt(amount) for amount in amounts)
    tax = flt(invoice_total_tax)
    return tuple((flt(amount) / total * tax) if total and tax else 0.0 for amount in amounts)

def category_calculates_tds_on_taxable_amount(category_name):
    """True when the Tax Withholding Category is set to use Purchase Invoice taxable amount."""
    if not category_name:
        return False
    if not frappe.db.has_column("Tax Withholding Category", "calculate_tds_on_taxable_amount"):
        return False
    return bool(
        frappe.db.get_value(
            "Tax Withholding Category", category_name, "calculate_tds_on_taxable_amount"
        )
    )

def get_purchase_tds_categories(doc):
    """Tax Withholding Categories ERPNext withholds for on a Purchase Invoice.

    ERPNext 16 moved the category from the invoice to its item rows and
    withholds per category for the rows with Apply TDS ticked.
    """
    if not doc.get("apply_tds"):
        return []
    categories = []
    for item in doc.get("items") or []:
        category = item.get("tax_withholding_category")
        if category and cint(item.get("apply_tds")) and category not in categories:
            categories.append(category)
    return categories


def get_purchase_tds_category(doc):
    """Return the invoice or supplier Tax Withholding Category.

    The first item category when there is one; an invoice saved on ERPNext 15
    may still carry its own, and a document without either uses the supplier's.
    """
    categories = get_purchase_tds_categories(doc)
    if categories:
        return categories[0]
    return doc.get("tax_withholding_category") or frappe.db.get_value(
        "Supplier", doc.get("supplier"), "tax_withholding_category"
    )


def get_taxable_amount_tds_categories(doc):
    """Categories on the invoice that are set to withhold on Taxable Amount."""
    return [
        category
        for category in get_purchase_tds_categories(doc)
        if category_calculates_tds_on_taxable_amount(category)
    ]

def get_purchase_taxable_tds_base(doc, throw_on_unavailable=True):
    """Compute the transaction-currency taxable base or report it unavailable."""
    accounts = get_configured_vat_accounts().get(doc.company, {})
    vat_account = accounts.get("purchase")
    if doc.get("is_pan_or_abbreviated_bill"):
        set_taxable_amounts(doc, None)
        # A PAN bill has no taxable split, so the rows with Apply TDS ticked
        # take their net-amount share of the Bill Total.
        items = doc.get("items") or []
        net_total = sum(flt(item.get("net_amount")) for item in items)
        tds_net = sum(flt(item.get("net_amount")) for item in items if item_applies_tds(item))
        share = tds_net / net_total if net_total else 1
        return flt(doc.get("summary_grand_total")) * share, None

    reason = None
    if not vat_account:
        reason = _("Purchase VAT Account is not configured for company {0}.").format(
            frappe.bold(doc.company)
        )
    elif not any(
        tax.get("account_head") in vat_accounts(doc.company, "purchase") for tax in doc.get("taxes") or []
    ):
        reason = _(
            "No Purchase VAT row using {0} was found, so Taxable Amount cannot be verified."
        ).format(frappe.bold(vat_account))

    if reason:
        if throw_on_unavailable:
            frappe.throw(
                _(
                    "Nepal Compliance cannot calculate TDS on Taxable Amount. {0} "
                    "Correct the VAT configuration or invoice taxes; net total will not be used as a fallback."
                ).format(reason),
                title=_("TDS Taxable Base Unavailable"),
            )
        return None, reason

    set_taxable_amounts(doc, None)
    if doc.get("taxable_amount") is None:
        reason = _("The invoice Taxable Amount could not be calculated.")
        if throw_on_unavailable:
            frappe.throw(reason, title=_("TDS Taxable Base Unavailable"))
        return None, reason
    if doc.get("tds_taxable_amount") is not None:
        return flt(doc.tds_taxable_amount), None
    return flt(doc.taxable_amount), None

def item_applies_tds(item):
    """Purchase Invoice Item 'Apply TDS'; a row without the field counts as ticked."""
    return item.get("apply_tds") is None or bool(cint(item.get("apply_tds")))

def get_purchase_item_tds_bases(doc, throw_on_unavailable=True):
    """Transaction-currency TDS base of every item row, in the order of doc.items.

    Returns (bases, None), or (None, reason) when the taxable base cannot be
    worked out. The bases add up to get_purchase_taxable_tds_base.
    """
    _total, reason = get_purchase_taxable_tds_base(doc, throw_on_unavailable=throw_on_unavailable)
    if reason:
        return None, reason

    items = doc.get("items") or []
    if doc.get("is_pan_or_abbreviated_bill"):
        # No taxable split on a PAN bill: each Apply TDS row takes its share of the Bill Total.
        net_total = sum(flt(item.get("net_amount")) for item in items)
        bill_total = flt(doc.get("summary_grand_total"))
        return [
            bill_total * flt(item.get("net_amount")) / net_total
            if net_total and item_applies_tds(item)
            else 0.0
            for item in items
        ], None

    return [
        flt(item.get("_tds_taxable_amount")) if item_applies_tds(item) else 0.0 for item in items
    ], None


def apply_taxable_amount_as_tds_base(doc, category_details=None):
    """Make ERPNext withhold on Taxable Amount for the categories that ask for it.

    ERPNext 16 takes each Apply TDS row's net amount as its withholding base
    and adds them up per category. This replaces both with the row's taxable
    amount (a non-taxable row counts as zero). It has to run after taxes are
    calculated, so that VAT is known, and before ERPNext creates the Tax
    Withholding Entries: category_details is the controller's own map, whose
    taxable_amount the entries are built from.
    """
    if doc.doctype != "Purchase Invoice" or not doc.get("apply_tds"):
        return False
    categories = get_taxable_amount_tds_categories(doc)
    if not categories:
        return False

    bases, _reason = get_purchase_item_tds_bases(doc)
    conversion_rate = flt(doc.get("conversion_rate") or 1)
    precision = (
        doc.precision("base_net_rate", "items")
        if callable(getattr(doc, "precision", None))
        else None
    )
    totals = dict.fromkeys(categories, 0.0)
    for item, base in zip(doc.get("items") or [], bases, strict=True):
        category = item.get("tax_withholding_category")
        if category not in totals or not cint(item.get("apply_tds")):
            continue
        item._base_tax_withholding_net_total = flt(base * conversion_rate, precision)
        totals[category] += item._base_tax_withholding_net_total

    for category, total in totals.items():
        if category_details and category in category_details:
            category_details[category]["taxable_amount"] = flt(total, precision)
    return True

def resolve_report_vat_source(inv, vat_breakup):
    """
    Decide the per-item VAT source for an invoice row in IRD reports.

    Returns (item_vat_map, stored, breakup). When the invoice has frozen taxable
    summary values (stored_taxable_amount is not None), the stored
    item_vat_detail JSON is the source and the result is immune to later VAT
    account changes. Otherwise fall back to the live account-based breakup from
    get_vat_breakup (legacy invoices and unconfigured companies).
    """
    breakup = vat_breakup.get(inv.get("invoice"), {}) or {}
    live_map = breakup.get("item_vat") if isinstance(breakup.get("item_vat"), dict) else {}

    if inv.get("stored_taxable_amount") is not None:
        item_vat_map = parse_stored_item_vat_map(inv.get("stored_item_vat_detail"))
        if item_vat_map is not None:
            return item_vat_map, True, breakup
        # Invalid stored JSON must not become {} (that would look like exemption).
        return live_map, False, breakup
    return live_map, False, breakup

def parse_stored_item_vat_map(raw):
    """Return a dict VAT map, or None when stored detail is missing or the wrong shape."""
    if raw is None or raw == "":
        return None
    parsed = raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return None
    if not isinstance(parsed, dict):
        return None
    return parsed

def is_exempt_report_item(item, item_vat, item_vat_map, stored, breakup):
    """Exempt classification for an invoice item row in IRD reports.

    With frozen (stored) values, mirror the rule that produced them at save
    time so report rows always sum back to the stored invoice totals. With the
    live fallback, defer to classify_item_taxability.
    """
    if stored:
        return bool(item.get("is_nontaxable_item")) or not flt(item_vat)
    breakup = breakup or {}
    return classify_item_taxability(
        item, item_vat, item_vat_map, breakup.get("total_vat"), breakup.get("configured")
    ) == "exempt"

def classify_item_taxability(item, item_vat, item_vat_map, invoice_total_vat, vat_configured):
    """
    Classify an invoice item row as "exempt" or "taxable" for IRD reports.

    Exemption is deliberate: the item is flagged is_nontaxable_item, or the VAT
    breakdown explicitly records 0 VAT for it. When the invoice carries VAT but
    the item is missing from the breakdown (or no VAT account is configured, so
    no breakdown could be built), the data is unavailable - report the row as
    taxable with 0 VAT instead of inventing an exemption.
    """
    if item.get("is_nontaxable_item"):
        return "exempt"
    key = item.get("item_code") or item.get("item_name")
    if key in item_vat_map:
        return "taxable" if flt(item_vat) else "exempt"
    return "taxable"
