import hashlib

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate
from frappe.utils.background_jobs import enqueue

from nepal_compliance.utils import (
    get_configured_vat_accounts,
    get_purchase_item_tds_bases,
    get_taxable_amount_tds_categories,
    tax_row_amount,
)


BATCH_SIZE = 500
PREVIEW_TABLE_LIMIT = 100


def _ensure_permission():
    if not frappe.has_permission("Nepal Compliance Settings", "write"):
        frappe.throw(_("Not permitted to audit Nepal TDS bases."), frappe.PermissionError)
    if not frappe.has_permission("Purchase Invoice", "write"):
        frappe.throw(_("Not permitted to update Purchase Invoice."), frappe.PermissionError)


def _resolve_dates(from_date, to_date, fiscal_year=None):
    if fiscal_year:
        dates = frappe.db.get_value(
            "Fiscal Year", fiscal_year, ["year_start_date", "year_end_date"], as_dict=True
        )
        if not dates:
            frappe.throw(_("Fiscal Year {0} does not exist.").format(fiscal_year))
        from_date = from_date or dates.year_start_date
        to_date = to_date or dates.year_end_date
    from_date = getdate(from_date) if from_date else None
    to_date = getdate(to_date) if to_date else None
    if not from_date or not to_date:
        frappe.throw(_("From Posting Date and To Posting Date are required."))
    if from_date > to_date:
        frappe.throw(_("From Posting Date cannot be after To Posting Date."))
    return from_date, to_date


def _filters(from_date, to_date):
    return {
        "docstatus": 1,
        "apply_tds": 1,
        "posting_date": ["between", [from_date, to_date]],
    }


def _iter_rows(from_date, to_date):
    start = 0
    while True:
        rows = frappe.get_all(
            "Purchase Invoice",
            filters=_filters(from_date, to_date),
            fields=["name", "company", "posting_date"],
            order_by="posting_date, name",
            limit_start=start,
            limit_page_length=BATCH_SIZE,
        )
        if not rows:
            return
        yield from rows
        if len(rows) < BATCH_SIZE:
            return
        start += BATCH_SIZE


def _job_id(operation, from_date, to_date):
    user = frappe.session.user or "Guest"
    user_key = hashlib.sha256(user.encode()).hexdigest()[:16]
    return f"nepal-tds-base-{operation}-{user_key}-{from_date}-{to_date}"


def _wrong_historical_vat_ledger(doc):
    accounts = get_configured_vat_accounts().get(doc.company, {})
    purchase_account = accounts.get("purchase")
    sales_account = accounts.get("sales")
    if not sales_account or sales_account == purchase_account:
        return None
    if any(
        tax.get("account_head") == sales_account and abs(tax_row_amount(tax)) > 0.000001
        for tax in doc.get("taxes") or []
    ):
        return sales_account
    return None


def _own_withholding_entries(doc, category):
    """Tax Withholding Entries that record this invoice's own base for a category.

    ERPNext 16 keeps the withholding base as the entry's taxable_amount, in
    company currency. Entries for other documents (an older invoice caught up
    here) are not this invoice's base.
    """
    return [
        entry
        for entry in doc.get("tax_withholding_entries") or []
        if entry.taxable_doctype == doc.doctype
        and entry.taxable_name == doc.name
        and entry.tax_withholding_category == category
    ]


def _exception(row, reason):
    return {
        "name": row.name,
        "company": row.company,
        "posting_date": str(row.posting_date),
        "reason": reason,
    }


def _audit_row(row):
    if not frappe.has_permission("Purchase Invoice", "write", doc=row.name):
        return "denied", None, None

    doc = frappe.get_doc("Purchase Invoice", row.name)
    categories = get_taxable_amount_tds_categories(doc)
    if not categories:
        return "option_off", None, doc

    wrong_account = _wrong_historical_vat_ledger(doc)
    if wrong_account:
        return (
            "wrong_ledger",
            {
                "name": row.name,
                "company": row.company,
                "posting_date": str(row.posting_date),
                "wrong_vat_account": wrong_account,
            },
            doc,
        )

    bases, reason = get_purchase_item_tds_bases(doc, throw_on_unavailable=False)
    if reason:
        return "unavailable", _exception(row, reason), doc

    precision = doc.precision("taxable_amount", "tax_withholding_entries")
    conversion_rate = flt(doc.get("conversion_rate") or 1)
    expected = dict.fromkeys(categories, 0.0)
    for item, base in zip(doc.get("items") or [], bases, strict=True):
        category = item.get("tax_withholding_category")
        if category in expected and cint(item.get("apply_tds")):
            expected[category] += base * conversion_rate

    changes = []
    for category in categories:
        entries = _own_withholding_entries(doc, category)
        if len(entries) != 1:
            # A base split over several entries (threshold or lower deduction
            # certificate) cannot be reassigned without an accounting decision.
            return (
                "unavailable",
                _exception(
                    row,
                    _("{0} Tax Withholding Entries record the base for {1}; exactly one is expected.").format(
                        len(entries), category
                    ),
                ),
                doc,
            )
        old = flt(entries[0].taxable_amount, precision)
        corrected = flt(expected[category], precision)
        if old != corrected:
            changes.append(
                {
                    "entry": entries[0].name,
                    "tax_withholding_category": category,
                    "old_taxable_amount": old,
                    "new_taxable_amount": corrected,
                }
            )

    if not changes:
        return "unchanged", None, doc

    return (
        "changed",
        {
            "name": row.name,
            "company": row.company,
            "posting_date": str(row.posting_date),
            "entries": changes,
        },
        doc,
    )


def _scan(from_date, to_date):
    result = {
        "scanned": 0,
        "changed": 0,
        "unchanged": 0,
        "option_off": 0,
        "unavailable": 0,
        "wrong_ledger": 0,
        "denied": 0,
        "failed": 0,
        "changes": [],
        "exceptions": [],
    }
    for row in _iter_rows(from_date, to_date):
        result["scanned"] += 1
        try:
            status, detail, _doc = _audit_row(row)
        except Exception:
            result["failed"] += 1
            frappe.log_error(
                title=f"Nepal TDS base preview failed for {row.name}",
                message=frappe.get_traceback(),
            )
            continue
        result[status] += 1
        if status == "changed" and len(result["changes"]) < PREVIEW_TABLE_LIMIT:
            result["changes"].append(detail)
        elif status in ("unavailable", "wrong_ledger") and len(result["exceptions"]) < PREVIEW_TABLE_LIMIT:
            result["exceptions"].append(detail)
    result["hidden_changes"] = max(result["changed"] - len(result["changes"]), 0)
    return result


def _apply(from_date, to_date):
    result = {
        "updated": 0,
        "unchanged": 0,
        "option_off": 0,
        "unavailable": 0,
        "wrong_ledger": 0,
        "denied": 0,
        "failed": 0,
    }
    batch_count = 0
    for row in _iter_rows(from_date, to_date):
        savepoint = "nepal_tds_base_invoice"
        frappe.db.savepoint(savepoint)
        try:
            status, detail, doc = _audit_row(row)
            if status != "changed":
                result[status] += 1
                frappe.db.release_savepoint(savepoint)
                continue
            for change in detail["entries"]:
                frappe.db.set_value(
                    "Tax Withholding Entry",
                    change["entry"],
                    "taxable_amount",
                    change["new_taxable_amount"],
                    update_modified=False,
                )
            doc.add_comment(
                "Comment",
                _(
                    "Nepal Compliance TDS-base backfill: {0}. "
                    "Historical TDS tax, VAT rows, and GL entries were not changed."
                ).format(
                    "; ".join(
                        _("{0} taxable amount {1} → {2}").format(
                            change["tax_withholding_category"],
                            change["old_taxable_amount"],
                            change["new_taxable_amount"],
                        )
                        for change in detail["entries"]
                    )
                ),
            )
        except Exception:
            frappe.db.rollback(save_point=savepoint)
            result["failed"] += 1
            frappe.log_error(
                title=f"Nepal TDS base apply failed for {row.name}",
                message=frappe.get_traceback(),
            )
            continue
        frappe.db.release_savepoint(savepoint)
        result["updated"] += 1
        batch_count += 1
        if batch_count >= BATCH_SIZE:
            frappe.db.commit()  # nosemgrep
            batch_count = 0
    if batch_count:
        frappe.db.commit()  # nosemgrep
    return result


