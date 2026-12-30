from contextlib import contextmanager

import frappe
from frappe import _
from frappe.model import no_value_fields
from frappe.utils import cint


def create_custom_fields(quiet=False):
    """Create Nepal Compliance custom fields on standard doctypes (idempotent)."""
    with stop_if_table_busy():
        return _create_custom_fields(quiet)


@contextmanager
def stop_if_table_busy():
    """Adding a column waits for every open transaction on its table; stop after 30 seconds instead of freezing the site."""
    if frappe.db.db_type != "mariadb":
        yield
        return
    previous = frappe.db.sql("SELECT @@SESSION.lock_wait_timeout")[0][0]
    frappe.db.sql("SET SESSION lock_wait_timeout = 30")
    try:
        yield
    except frappe.QueryTimeoutError as e:
        raise Exception(
            "Could not add the Nepal Compliance fields: another connection kept a table busy for 30 seconds. "
            "Stop the web server, workers and scheduler, then run bench migrate again."
        ) from e
    finally:
        frappe.db.sql("SET SESSION lock_wait_timeout = %s", (int(previous),))


def add_missing_columns(doctype, fields):
    # an interrupted migrate can leave a field saved without its column
    meta = frappe.get_meta(doctype)
    if meta.issingle or meta.get("is_virtual"):
        return
    columns = frappe.db.get_table_columns(doctype)
    if any(f["fieldtype"] not in no_value_fields and f["fieldname"] not in columns for f in fields):
        frappe.db.updatedb(doctype)


def _create_custom_fields(quiet):
    custom_fields = {
        "Company": [
            {"fieldname": "logo_for_printing", "label": "Logo For Printing", "fieldtype": "Attach", "insert_after": "parent_company"},
            {"fieldname": "company_stamp", "label": "Company Stamp", "fieldtype": "Attach Image", "insert_after": "logo_for_printing",
            "description": "Printed on submitted invoices when enabled for the print format in Nepal Compliance Settings. Kept as a private file that only System Managers can download. A transparent PNG works best."},
            {"fieldname": "company_vat_number", "label": "Vat/Pan Number", "fieldtype": "Data", "insert_after": "default_holiday_list", "allow_on_submit": 1}
        ],
        "Tax Withholding Category": [
            {
                "fieldname": "calculate_tds_on_taxable_amount",
                "label": "Calculate TDS on Taxable Amount",
                "fieldtype": "Check",
                "insert_after": "round_off_tax_amount",
                "default": "1",
                "permlevel": 1,
                "description": "If checked, Purchase Invoice TDS is calculated on Taxable Amount instead of item net total. Nepal default. Only Accounts Manager can change this.",
            }
        ],
        "Item": [
            {"fieldname": "is_nontaxable_item", "label": "Is Non-Taxable Item", "fieldtype": "Check", "insert_after": "is_stock_item"},
            {"fieldname": "hs_code", "label": "H.S. Code", "fieldtype": "Data", "insert_after": "stock_uom", "description": "Harmonized System Code for the item, used for customs and trade purposes."}
        ],
        "Sales Invoice Item": [
            {"fieldname": "excise_amount", "label": "Excise Duty", "fieldtype": "Currency", "options": "currency", "insert_after": "net_amount", "read_only": 1, "allow_on_submit": 1, "no_copy": 1},
            {"fieldname": "is_nontaxable_item", "label": "Is Non-Taxable Item", "fieldtype": "Check", "insert_after": "is_free_item", "fetch_from": "item_code.is_nontaxable_item", "read_only": 1},
            {"fieldname": "hs_code", "label": "H.S. Code", "fieldtype": "Data", "insert_after": "uom", "fetch_from": "item_code.hs_code"}
        ],
        "Purchase Invoice Item": [
            {"fieldname": "excise_amount", "label": "Excise Duty", "fieldtype": "Currency", "options": "currency", "insert_after": "net_amount", "read_only": 1, "allow_on_submit": 1, "no_copy": 1},
            {"fieldname": "is_nontaxable_item", "label": "Is Non-Taxable Item", "fieldtype": "Check", "insert_after": "is_free_item", "fetch_from": "item_code.is_nontaxable_item", "read_only": 1},
            {"fieldname": "hs_code", "label": "H.S. Code", "fieldtype": "Data", "insert_after": "uom", "fetch_from": "item_code.hs_code"}
        ],
        "User": [
            {"fieldname": "use_ad_date", "label": "Use Ad Date", "fieldtype": "Check", "insert_after": "username",
            "description": "<b>Disclaimer:</b> Checking this means you prefer using the default date picker (AD format) as your preferred format."},
            {"fieldname": "signature_image", "label": "Signature", "fieldtype": "Attach Image", "insert_after": "use_ad_date",
            "description": "Printed on Sales Invoices you submit, when enabled for the print format in Nepal Compliance Settings. Kept as a private file that only you and System Managers can download. A transparent PNG works best."},
        ],
        "Employee": [
            {"fieldname": "revised_salary", "label": "Revised Salary", "fieldtype": "Currency", "insert_after": "payroll_cost_center", "reqd": 0, "allow_on_submit": 1},
        ],
        "Expense Claim": [
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", 'allow_on_submit': 1},
        ],
        "Supplier": [
            {"fieldname": "supplier_vat_number", "label": "Supplier Vat/Pan Number", "fieldtype": "Data", "insert_after": "country", "allow_on_submit": 1},
            {
                "fieldname": "is_not_vat_registered",
                "label": "Is Not VAT Registered (PAN)",
                "fieldtype": "Check",
                "insert_after": "is_transporter",
                "description": "For Company suppliers in Nepal that issue PAN or abbreviated bills without VAT.",
            },
            {"fieldname": "supplier_email_address", "label": "Supplier Email Address", "fieldtype": "Data", "insert_after": "supplier_vat_number"}
        ],
        "Customer": [
            {"fieldname": "customer_vat_number", "label": "Customer Vat/Pan Number", "fieldtype": "Data", "insert_after": "customer_group", "allow_on_submit": 1},
            {"fieldname": "customer_email_address", "label": "Customer Email Address", "fieldtype": "Data", "insert_after": "customer_vat_number"},
            {"fieldname": "deduct_tds_on_receipt", "label": "Deduct TDS on Receipt", "fieldtype": "Check", "insert_after": "customer_email_address", "description": "Customer withholds TDS when paying a Sales Invoice. Payment Entry books it to the TDS Receivable Account set in Nepal Compliance Settings, at the Customer TDS Rate on the invoice's Taxable Amount."}
        ],
        "Salary Component":[
            {"fieldname": "include_in_taxable_salary", "label": "Include In Taxable Salary", "fieldtype": "Check", "insert_after": "is_income_tax_component", "allow_on_submit": 1, "description": "Check this if this component is to be included in taxable salary calculation of Nepal Compliance."},
        ],
        "Salary Slip": [
            {"fieldname": "nepali_start_date", "label": "Nepali Start Date", "fieldtype": "Data", "insert_after": "start_date", "allow_on_submit": 1},
            {"fieldname": "nepali_end_date", "label": "Nepali End Date", "fieldtype": "Data", "insert_after": "end_date", "allow_on_submit": 1},
            {"fieldname": "taxable_salary", "label": "Taxable Salary", "fieldtype": "Currency", "insert_after": "total_deduction", "allow_on_submit": 1},
        ],
        "Attendance": [
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "attendance_date", "allow_on_submit": 1},
        ],
        "Fiscal Year": [
            {"fieldname": "nepali_year_start_date", "label": "Nepali Year Start Date", "fieldtype": "Data", "insert_after": "year_start_date", "allow_on_submit": 1},
            {"fieldname": "nepali_year_end_date", "label": "Nepali Year end Date", "fieldtype": "Data", "insert_after": "year_end_date", "allow_on_submit": 1}
        ],
        "Holiday List":[
            {"fieldname": "nepali_from_date", "label": "Nepali From Date", "fieldtype": "Data", "insert_after": "total_holidays", "allow_on_submit": 1},
            {"fieldname": "nepali_to_date", "label": "Nepali To Date", "fieldtype": "Data", "insert_after": "nepali_from_date", "allow_on_submit": 1}
        ],
        "Holiday": [
            {"fieldname":"nepali_date_holiday", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "holiday_date", "allow_on_submit": 1}
        ],
        "Leave Allocation":[
            {"fieldname": "from_nepali_date_leave_allocation", "label": "From Date BS", "fieldtype": "Data", "insert_after": "from_date", "allow_on_submit": 1},
            {"fieldname": "to_nepali_date_leave_allocation", "label": "To Date BS", "fieldtype": "Data", "insert_after": "to_date", "allow_on_submit": 1}
        ],
        "Leave Type": [
            {"fieldname": "medical_certificate_required_after", "label": "Medical Certificate Required After (Days)", "fieldtype": "Int", "non_negative": 1, "insert_after": "max_continuous_days_allowed", "description": "Longer leave can be approved only with a medical certificate. 0 turns it off."},
            {"fieldname": "allocate_leave_on_start_of_bs_month", "label": "Allocate Leave on Start of BS Month", "fieldtype": "Check", "insert_after": "max_continuous_days_allowed", "description": "Make sure Is Earned Leave is unchecked if you check it.", "allow_on_submit": 1},
            {"fieldname": "bs_monthly_allocation_amount", "label": "BS Monthly Allocation Amount", "fieldtype": "Float", "insert_after": "allocate_leave_on_start_of_bs_month", "depends_on": "eval:doc.allocate_leave_on_start_of_bs_month == 1", "mandatory_depends_on": "eval:doc.allocate_leave_on_start_of_bs_month == 1", "description": "Amount of leave to be allocated at the start of each BS month eg: 0.5 for half day, 1.0 for full day.", "allow_on_submit": 1}
        ],
        "Leave Application": [
            {"fieldname": "from_nepali_date_leave_application", "label": "From Date BS", "fieldtype": "Data", "insert_after": "from_date", "allow_on_submit": 1},
            {"fieldname": "to_nepali_date_leave_application", "label": "To Date BS", "fieldtype": "Data", "insert_after": "to_date", "allow_on_submit": 1},
            {"fieldname": "medical_certificate_required", "label": "Medical Certificate Required", "fieldtype": "Check", "insert_after": "description", "hidden": 1, "read_only": 1, "no_copy": 1, "print_hide": 1},
            {"fieldname": "medical_certificate_on_paper", "label": "Medical Certificate handed on paper", "fieldtype": "Check", "insert_after": "medical_certificate_required", "depends_on": "eval:doc.medical_certificate_required || doc.medical_certificate_on_paper", "no_copy": 1, "description": "Tick this if you gave medical proof to HR or approver on paper."},
        ],
        "Purchase Order":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "transaction_date", "allow_on_submit": 1},
            {
                "fieldname": "is_pan_or_abbreviated_bill",
                "label": "Is PAN/Abbreviated Bill",
                "fieldtype": "Check",
                "insert_after": "supplier_name",
                "allow_on_submit": 1,
                "description": "Automatically set for eligible Nepal suppliers and copied to Purchase Invoice.",
            }
        ],
        "Purchase Receipt":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1}
        ],  
        "Purchase Invoice":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1},
            {"fieldname": "ird_party_country", "label": "IRD Party Country", "fieldtype": "Link", "options": "Country", "insert_after": "supplier_address", "hidden": 1, "read_only": 1},
            {"fieldname": "vat_number", "label": "Supplier VAT/PAN", "fieldtype": "Data", "insert_after": "supplier", "in_list_view": 1, "allow_on_submit": 1},
            {"fieldname": "customer_vat_number", "label": "Customer VAT/PAN", "fieldtype": "Data", "insert_after": "vat_number", "in_list_view": 1, "allow_on_submit": 1},
            {"fieldname": "qr_code", "label": "QR Code", "fieldtype": "Attach", "insert_after": "customer_vat_number", "hidden": 1, "allow_on_submit": 1},
            {"fieldname": "reason", "label": "Reason For Return", "fieldtype": "Data", "insert_after": "customer_vat_number", "depends_on": "eval:doc.is_return == 1", "mandatory_depends_on": "eval:doc.is_return == 1"},
            {"fieldname": "customs_declaration_number", "label": "Customs Declaration Number", "fieldtype": "Data", "insert_after": "bill_no", "no_copy": 1},
            {"fieldname": "exclude_from_ird_register", "label": "Exclude from IRD Register", "fieldtype": "Check", "default": "0", "insert_after": "customs_declaration_number", "allow_on_submit": 1, "no_copy": 0, "description": "Foreign supplier invoice (CI) whose import value is reported through the Pragyapan Patra"},
            {
                "fieldname": "is_pan_or_abbreviated_bill",
                "label": "Is PAN/Abbreviated Bill",
                "fieldtype": "Check",
                "insert_after": "bill_date",
                "description": "Enable this when the supplier issued a PAN or abbreviated bill on which input VAT must not be claimed. Example: an item of Rs 1,000 normally adds Rs 130 VAT; when checked, VAT is Rs 0. If TDS is enabled, it is calculated on the Bill Total.",
            },
            {"fieldname": "attach_purchase_invoice", "label": "Attach Purchase Invoice", "fieldtype": "Attach", "insert_after": "is_pan_or_abbreviated_bill", "allow_on_submit": 1, "no_copy": 1},
            {"fieldname": "taxable_summary_section", "label": "Taxable Summary", "fieldtype": "Section Break", "insert_after": "taxes"},
            {"fieldname": "taxable_amount", "label": "Taxable Amount", "fieldtype": "Currency", "options": "currency", "insert_after": "taxable_summary_section", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "excise_amount", "label": "Excise Duty", "fieldtype": "Currency", "options": "currency", "insert_after": "taxable_amount", "read_only": 1, "allow_on_submit": 1, "description": "Excise folded into the item rates because the company has no excise licence. Shown for reconciliation against the supplier's bill."},
            {"fieldname": "non_taxable_amount", "label": "Non-Taxable Amount", "fieldtype": "Currency", "options": "currency", "insert_after": "excise_amount", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "taxable_summary_col_break", "fieldtype": "Column Break", "insert_after": "non_taxable_amount"},
            {"fieldname": "vat_amount", "label": "VAT Amount", "fieldtype": "Currency", "options": "currency", "insert_after": "taxable_summary_col_break", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "summary_grand_total", "label": "Bill Total", "fieldtype": "Currency", "options": "currency", "insert_after": "vat_amount", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "item_vat_detail", "label": "Item VAT Detail", "fieldtype": "Long Text", "insert_after": "summary_grand_total", "hidden": 1, "read_only": 1, "allow_on_submit": 1, "no_copy": 1},
            {"fieldname": "bill_subtotal", "label": "Subtotal", "fieldtype": "Currency", "options": "currency", "insert_after": "item_vat_detail", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "taxable_discount", "label": "Discount", "fieldtype": "Currency", "options": "currency", "insert_after": "bill_subtotal", "read_only": 1, "allow_on_submit": 1, "description": "Discount on taxable items, as printed on the bill. A non-taxable item's discount stays in its own amount."}
        ],
        "Sales Order":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "transaction_date", "allow_on_submit": 1},
            {"fieldname": "taxable_summary_section", "label": "Taxable Summary", "fieldtype": "Section Break", "insert_after": "taxes"},
            {"fieldname": "taxable_amount", "label": "Taxable Amount", "fieldtype": "Currency", "options": "currency", "insert_after": "taxable_summary_section", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "non_taxable_amount", "label": "Non-Taxable Amount", "fieldtype": "Currency", "options": "currency", "insert_after": "taxable_amount", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "taxable_summary_col_break", "fieldtype": "Column Break", "insert_after": "non_taxable_amount"},
            {"fieldname": "vat_amount", "label": "VAT Amount", "fieldtype": "Currency", "options": "currency", "insert_after": "taxable_summary_col_break", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "summary_grand_total", "label": "Order Total", "fieldtype": "Currency", "options": "currency", "insert_after": "vat_amount", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "item_vat_detail", "label": "Item VAT Detail", "fieldtype": "Long Text", "insert_after": "summary_grand_total", "hidden": 1, "read_only": 1, "allow_on_submit": 1, "no_copy": 1},
            {"fieldname": "bill_subtotal", "label": "Subtotal", "fieldtype": "Currency", "options": "currency", "insert_after": "item_vat_detail", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "taxable_discount", "label": "Discount", "fieldtype": "Currency", "options": "currency", "insert_after": "bill_subtotal", "read_only": 1, "allow_on_submit": 1, "description": "Discount on taxable items, as printed on the bill. A non-taxable item's discount stays in its own amount."}
        ],
        "Sales Order Item": [
            {"fieldname": "is_nontaxable_item", "label": "Is Non-Taxable Item", "fieldtype": "Check", "insert_after": "is_free_item", "fetch_from": "item_code.is_nontaxable_item", "read_only": 1},
            {"fieldname": "hs_code", "label": "H.S. Code", "fieldtype": "Data", "insert_after": "uom", "fetch_from": "item_code.hs_code"}
        ],
        "Sales Invoice": [
            {"fieldname": "manual_invoice_no", "label": "Manual Invoice No", "fieldtype": "Data", "insert_after": "naming_series", "read_only_depends_on": "eval:!doc.__islocal", "no_copy": 1, "description": "Number printed on the hand bill. When set, it becomes the Sales Invoice number instead of the naming series. Requires 'Allow Manual Sales Invoice Number' in Nepal Compliance Settings."},
            {"fieldname": "attach_sales_invoice", "label": "Attach Sales Invoice", "fieldtype": "Attach", "insert_after": "manual_invoice_no", "allow_on_submit": 1, "no_copy": 1},
            {"fieldname": "signed_by", "label": "Signed By", "fieldtype": "Link", "options": "User", "insert_after": "attach_sales_invoice", "read_only": 1, "no_copy": 1, "print_hide": 1,
            "description": "The user who submitted this invoice. Their signature is printed on it."},
            {"fieldname": "tax_invoice_attachment", "label": "Tax Invoice", "fieldtype": "Attach", "insert_after": "signed_by", "depends_on": "eval:doc.docstatus > 0", "allow_on_submit": 1, "no_copy": 1, "print_hide": 1, "description": "Customer copy: give this to the customer."},
            {"fieldname": "invoice_attachment", "label": "Invoice", "fieldtype": "Attach", "insert_after": "tax_invoice_attachment", "depends_on": "eval:doc.docstatus > 0", "allow_on_submit": 1, "no_copy": 1, "print_hide": 1, "description": "Company copy: keep this with the company."},
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1},
            {"fieldname": "ird_party_country", "label": "IRD Party Country", "fieldtype": "Link", "options": "Country", "insert_after": "customer_address", "hidden": 1, "read_only": 1},
            {"fieldname": "vat_number", "label": "Customer VAT/PAN", "fieldtype": "Data", "insert_after": "customer", "in_list_view": 1, "allow_on_submit": 1},
            {"fieldname": "supplier_vat_number", "label": "Supplier VAT/PAN", "fieldtype": "Data", "insert_after": "vat_number", "in_list_view": 1, "allow_on_submit": 1},
            {"fieldname": "qr_code", "label": "QR Code", "fieldtype": "Attach", "insert_after": "supplier_vat_number", "hidden": 1, "allow_on_submit": 1},
            {"fieldname": "reason", "label": "Reason For Return", "fieldtype": "Data", "insert_after": "supplier_vat_number", "depends_on": "eval:doc.is_return == 1", "mandatory_depends_on": "eval:doc.is_return == 1"},
            {"fieldname": "cbms_status", "label": "CBMS Status", "fieldtype": "Select", "options": "\nSuccess\nPending\nFailed", "default": "", "insert_after": "supplier_vat_number", "in_list_view": 1, "allow_on_submit": 1, "no_copy": 1, "read_only": 1},
            {"fieldname": "cbms_response", "label": "CBMS Response", "fieldtype": "Small Text", "insert_after": "cbms_status", "in_list_view": 1, "allow_on_submit": 1, "no_copy": 1, "read_only": 1},
            {"fieldname": "customs_declaration_number", "label": "Customs Export Declaration Number", "fieldtype": "Data", "insert_after": "cost_center", "allow_on_submit": 1, "no_copy": 1},
            {"fieldname": "customs_declaration_date", "label": "Customs Export Declaration Date", "fieldtype": "Date", "insert_after": "project", "allow_on_submit": 1, "no_copy": 1},
            {"fieldname": "customs_declaration_date_bs", "label": "Customs Export Declaration Date BS", "fieldtype": "Data", "insert_after": "customs_declaration_date", "allow_on_submit": 1, "no_copy": 1},
            {"fieldname": "taxable_summary_section", "label": "Taxable Summary", "fieldtype": "Section Break", "insert_after": "taxes"},
            {"fieldname": "taxable_amount", "label": "Taxable Amount", "fieldtype": "Currency", "options": "currency", "insert_after": "taxable_summary_section", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "excise_amount", "label": "Excise Duty", "fieldtype": "Currency", "options": "currency", "insert_after": "taxable_amount", "read_only": 1, "allow_on_submit": 1, "description": "Excise folded into the item rates because the company has no excise licence. Shown for reconciliation against the supplier's bill."},
            {"fieldname": "non_taxable_amount", "label": "Non-Taxable Amount", "fieldtype": "Currency", "options": "currency", "insert_after": "excise_amount", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "taxable_summary_col_break", "fieldtype": "Column Break", "insert_after": "non_taxable_amount"},
            {"fieldname": "vat_amount", "label": "VAT Amount", "fieldtype": "Currency", "options": "currency", "insert_after": "taxable_summary_col_break", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "summary_grand_total", "label": "Bill Total", "fieldtype": "Currency", "options": "currency", "insert_after": "vat_amount", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "item_vat_detail", "label": "Item VAT Detail", "fieldtype": "Long Text", "insert_after": "summary_grand_total", "hidden": 1, "read_only": 1, "allow_on_submit": 1, "no_copy": 1},
            {"fieldname": "receive_without_tds", "label": "Receive Without TDS", "fieldtype": "Check", "insert_after": "item_vat_detail", "allow_on_submit": 1, "no_copy": 1, "description": "Tick when the customer pays this bill in full although 'Deduct TDS on Receipt' is enabled on the Customer."},
            {"fieldname": "bill_subtotal", "label": "Subtotal", "fieldtype": "Currency", "options": "currency", "insert_after": "receive_without_tds", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "taxable_discount", "label": "Discount", "fieldtype": "Currency", "options": "currency", "insert_after": "bill_subtotal", "read_only": 1, "allow_on_submit": 1, "description": "Discount on taxable items, as printed on the bill. A non-taxable item's discount stays in its own amount."}
        ],
        "Delivery Note":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1}
        ],
        "Material Request":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "transaction_date", "allow_on_submit": 1}
        ],
        "Payment Request":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "transaction_date", "allow_on_submit": 1}
        ],
        "Payment Entry":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1},
            {"fieldname": "write_off_short_payment", "label": "Write Off Short Payment", "fieldtype": "Check", "insert_after": "paid_amount", "depends_on": "eval:doc.payment_type == 'Receive' && doc.party_type == 'Customer'", "no_copy": 1, "description": "Allocates each Sales Invoice in full so it is marked Paid, and books the amount not received to the Short Payment Write Off Account, up to the maximum in Nepal Compliance Settings."},
            {"fieldname": "short_payment_write_off_account", "label": "Short Payment Write Off Account", "fieldtype": "Link", "options": "Account", "insert_after": "write_off_short_payment", "depends_on": "eval:doc.write_off_short_payment", "mandatory_depends_on": "eval:doc.write_off_short_payment"},
            {"fieldname": "customer_tds_section", "label": "Customer TDS", "fieldtype": "Section Break", "insert_after": "total_taxes_and_charges", "depends_on": "eval:doc.payment_type == 'Receive' && doc.party_type == 'Customer'"},
            {"fieldname": "apply_customer_tds", "label": "Apply Customer TDS", "fieldtype": "Check", "insert_after": "customer_tds_section", "description": "Books the TDS the customer withheld on the first receipt against each Sales Invoice. Enter the cash actually received as Paid Amount; the TDS is added to Deductions on save."},
            {"fieldname": "tds_receivable_account", "label": "TDS Receivable Account", "fieldtype": "Link", "options": "Account", "insert_after": "apply_customer_tds", "depends_on": "eval:doc.apply_customer_tds", "mandatory_depends_on": "eval:doc.apply_customer_tds"},
            {"fieldname": "customer_tds_amount", "label": "Customer TDS Amount", "fieldtype": "Currency", "options": "Company:company:default_currency", "insert_after": "tds_receivable_account", "depends_on": "eval:doc.apply_customer_tds", "read_only": 1, "no_copy": 1}
        ],
        "Payment Entry Reference":[
            {"fieldname": "customer_tds_amount", "label": "Customer TDS Amount", "fieldtype": "Currency", "options": "Company:company:default_currency", "insert_after": "allocated_amount", "read_only": 1, "no_copy": 1}
        ],
        "Payment Entry Deduction":[
            {"fieldname": "is_short_payment_write_off", "label": "Short Payment Write Off", "fieldtype": "Check", "insert_after": "is_exchange_gain_loss", "read_only": 1, "hidden": 1}
        ],
        "GL Entry":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1}
        ],
        "Stock Entry":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1} 
        ],
        "Journal Entry":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "naming_series", "allow_on_submit": 1} 
        ],
        "Request for Quotation":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "transaction_date", "allow_on_submit": 1} 
        ],
        "Supplier Quotation":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "supplier", "allow_on_submit": 1} 
        ],
        "Quotation":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "transaction_date", "allow_on_submit": 1} 
        ],
        "Blanket Order":[
            {"fieldname": "from_nepali_date", "label": "From Date BS", "fieldtype": "Data", "insert_after": "from_date", "allow_on_submit": 1},
            {"fieldname": "to_nepali_date", "label": "To Date BS", "fieldtype": "Data", "insert_after": "to_date", "allow_on_submit": 1}
        ],
        "Landed Cost Voucher": [
            {"fieldname": "nepali_date", "label": "NepalI Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1}
        ],
        "Asset": [
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1},
            {"fieldname": "posting_date", "label": "Posting Date", "fieldtype": "Date", "insert_after": "asset_quantity"}
        ],
        "Asset Repair": [
            {"fieldname": "posting_date", "label": "Posting Date", "fieldtype": "Datetime", "insert_after": "column_break_6"},
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1} 
        ],
        "Asset Movement":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "transaction_date", "allow_on_submit": 1}
        ],
        "Asset Value Adjustment":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "date", "allow_on_submit": 1},
        ],
        "Asset Capitalization":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1}
        ],
        "POS Opening Entry":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1} 
        ],
        "POS Closing Entry":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "period_end_date", "allow_on_submit": 1} 
        ],
        "Loyalty Program":[
            {"fieldname": "from_nepali_date", "label": "From Date BS", "fieldtype": "Data", "insert_after": "customer_territory", "allow_on_submit": 1},
            {"fieldname": "to_nepali_date", "label": "To Date BS", "fieldtype": "Data", "insert_after": "from_nepali_date", "allow_on_submit": 1}
        ],
        "Promotional Scheme":[
            {"fieldname": "valid_from_bs", "label": "Valid From BS", "fieldtype": "Data", "insert_after": "valid_from", "allow_on_submit": 1},
            {"fieldname": "valid_to_bs", "label": "Valid To BS", "fieldtype": "Data", "insert_after": "valid_upto", "allow_on_submit": 1}
        ],
        "Pricing Rule":[
            {"fieldname": "valid_from_bs", "label": "Valid From BS", "fieldtype": "Data", "insert_after": "valid_from", "allow_on_submit": 1},
            {"fieldname": "valid_to_bs", "label": "Valid To BS", "fieldtype": "Data", "insert_after": "valid_upto", "allow_on_submit": 1}
        ],
        "Coupon Code":[
            {"fieldname": "valid_from_bs", "label": "Valid From BS", "fieldtype": "Data", "insert_after": "valid_from", "allow_on_submit": 1},
            {"fieldname": "valid_to_bs", "label": "Valid To BS", "fieldtype": "Data", "insert_after": "valid_upto", "allow_on_submit": 1}
        ],
        "Serial No":[
            {"fieldname": "warranty_expiry_date_bs", "label": "Warranty Expiry Date BS", "fieldtype": "Data", "insert_after": "warranty_expiry_date", "allow_on_submit": 1},
            {"fieldname": "amc_expiry_date_bs", "label": "AMC Expiry Date BS", "fieldtype": "Data", "insert_after": "amc_expiry_date", "allow_on_submit": 1}
        ],
        "Batch":[
            {"fieldname": "expiry_date_bs", "label": "Expiry Date BS", "fieldtype": "Data", "insert_after": "expiry_date", "allow_on_submit": 1},
            {"fieldname": "manufacturing_date_bs", "label": "Manufacturing Date BS", "fieldtype": "Data", "insert_after": "manufacturing_date", "allow_on_submit": 1}
        ],
        "Installation Note":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "inst_date", "allow_on_submit": 1} 
        ],
        "Stock Reconciliation":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1}
        ],
        "Quality Inspection":[
            {"fieldname": "report_date_bs_quality_inspection", "label": "Report Date BS", "fieldtype": "Data", "insert_after": "report_date", "allow_on_submit": 1}
        ],
        "Quick Stock Balance":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "date", "allow_on_submit": 1}
        ],
        "Payroll Entry": [
            {"fieldname": "nepali_payroll_month", "label": "Payroll Month (BS)", "fieldtype": "Select", "options": "\nBaishakh (बैशाख)\nJestha (जेष्ठ)\nAshadh (आषाढ)\nShrawan (श्रावण)\nBhadra (भाद्र)\nAshwin (आश्विन)\nKartik (कार्तिक)\nMangsir (मंसिर)\nPoush (पौष)\nMagh (माघ)\nFalgun (फाल्गुन)\nChaitra (चैत्र)", "insert_after": "payroll_frequency", "depends_on": "eval:doc.payroll_frequency == 'Monthly'", "description": "Sets Start Date and End Date to the whole Nepali month."},
            {"fieldname": "nepali_start_date", "label": "Start Date BS", "fieldtype": "Data", "insert_after": "start_date", "allow_on_submit": 1},
            {"fieldname": "nepali_end_date", "label": "End Date BS", "fieldtype": "Data", "insert_after": "end_date", "allow_on_submit": 1}
        ],
        "Income Tax Slab":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "effective_from", "allow_on_submit": 1},
        ],
        "Payroll Period": [
            {"fieldname": "nepali_start_date", "label": "Start Date BS", "fieldtype": "Data", "insert_after": "start_date", "allow_on_submit": 1},
            {"fieldname": "nepali_end_date", "label": "End Date BS", "fieldtype": "Data", "insert_after": "end_date", "allow_on_submit": 1}
        ],
        "Salary Structure Assignment": [
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "from_date", "allow_on_submit": 1},
        ],
        "Bulk Salary Structure Assignment": [
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "payroll_payable_account", "allow_on_submit": 1}           
        ],
        "Salary Withholding":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1}
        ],
        "Additional Salary":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "payroll_date", "allow_on_submit": 1}
        ],
        "Employee Incentive":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "payroll_date", "allow_on_submit": 1}
        ],
        "Retention Bonus":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "bonus_payment_date", "allow_on_submit": 1}
        ],
        "Employee Tax Exemption Declaration":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "payroll_period", "allow_on_submit": 1}
        ],
        "Employee Tax Exemption Proof Submission":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "payroll_period", "allow_on_submit": 1}
        ],
        "Employee Benefit Application":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "payroll_period", "allow_on_submit": 1}
        ],
        "Employee Benefit Claim":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "payroll_period", "allow_on_submit": 1},
            {"fieldname": "claim_festival_allowance", "label": "Claim as Festival Allowance", "fieldtype": "Check", "insert_after": "company", "description": "Amount Eligible for and to Claim will be auto set as per Employee Revised/Gross Salary. It is claimed once a year"}

        ],
        "Compensatory Leave Request": [
            {"fieldname": "work_from_date_bs", "label": "Work From Date BS", "fieldtype": "Data", "insert_after": "work_from_date", "allow_on_submit": 1},
            {"fieldname": "work_end_date_bs", "label": "Work End Date BS", "fieldtype": "Data", "insert_after": "work_end_date", "allow_on_submit": 1}
        ],
        "Attendance Request": [
            {"fieldname": "from_date_bs", "label": "From Date BS", "fieldtype": "Data", "insert_after": "from_date", "allow_on_submit": 1},
            {"fieldname": "to_date_bs", "label": "To Date BS", "fieldtype": "Data", "insert_after": "to_date", "allow_on_submit": 1}
        ],
        "Employee Advance": [
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1}
        ],
        "Job Offer": [
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "offer_date", "allow_on_submit": 1}
        ],
        "Employee Referral": [
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "date", "allow_on_submit": 1}
        ],
        "Shift Assignment": [
            {"fieldname": "start_date_bs", "label": "Start Date BS", "fieldtype": "Data", "insert_after": "start_date", "allow_on_submit": 1},
            {"fieldname": "end_date_bs", "label": "End Date BS", "fieldtype": "Data", "insert_after": "end_date", "allow_on_submit": 1}
        ],
        "Shift Request": [
            {"fieldname": "from_date_bs", "label": "From Date BS", "fieldtype": "Data", "insert_after": "from_date", "allow_on_submit": 1},
            {"fieldname": "to_date_bs", "label": "To Date BS", "fieldtype": "Data", "insert_after": "to_date", "allow_on_submit": 1}
        ],
        "Shift Assignment Tool": [
            {"fieldname": "start_date_bs", "label": "Start Date BS", "fieldtype": "Data", "insert_after": "start_date", "allow_on_submit": 1},
            {"fieldname": "end_date_bs", "label": "End Date BS", "fieldtype": "Data", "insert_after": "end_date", "allow_on_submit": 1}
        ],
        "Employee Attendance Tool":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "date", "allow_on_submit": 1},
        ],
        "Upload Attendance":[
            {"fieldname": "att_fr_date_bs", "label": "Attendance From Date BS", "fieldtype": "Data", "insert_after": "att_fr_date", "allow_on_submit": 1},
            {"fieldname": "column_break", "label": "", "fieldtype": "Column Break", "insert_after": "att_fr_date_bs"},
            {"fieldname": "att_to_date_bs", "label": "Attendance To Date BS", "fieldtype": "Data", "insert_after": "att_to_date", "allow_on_submit": 1},
        ],
        "Leave Period": [
            {"fieldname": "from_date_bs", "label": "From Date BS", "fieldtype": "Data", "insert_after": "from_date", "allow_on_submit": 1},
            {"fieldname": "to_date_bs", "label": "To Date BS", "fieldtype": "Data", "insert_after": "to_date", "allow_on_submit": 1}
        ],
        "Leave Policy Assignment":[
            {"fieldname": "effective_from_bs", "label": "Effective From BS", "fieldtype": "Data", "insert_after": "effective_from", "allow_on_submit": 1},
            {"fieldname": "effective_to_bs", "label": "Effective To BS", "fieldtype": "Data", "insert_after": "effective_to", "allow_on_submit": 1}
        ],
        "Leave Control Panel":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "leave_policy", "allow_on_submit": 1}
        ],
        "Leave Encashment":[
            {"fieldname": "encashment_date_bs", "label": "Encashment Date BS", "fieldtype": "Data", "insert_after": "encashment_date", "allow_on_submit": 1},
        ],
        "Period Closing Voucher": [
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "transaction_date", "allow_on_submit": 1}
        ],
        "Invoice Discounting":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1}
        ],
        "Dunning":[
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1}
        ],
        "Process Deferred Accounting": [
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1}
        ],
        "POS Invoice": [
            {"fieldname": "nepali_date", "label": "Nepali Date", "fieldtype": "Data", "insert_after": "posting_date", "allow_on_submit": 1},
        ]
    }

    created_fields = [] 

    for doctype_name, fields in custom_fields.items():
        # Upstream apps remove DocTypes over time (e.g. hrms dropped "Upload Attendance"
        # in v16.16.0). A Custom Field on a missing DocType fails Link validation and
        # aborts the whole install, so skip those DocTypes instead.
        if not frappe.db.exists("DocType", doctype_name):
            frappe.logger("nepal_compliance").info(
                f"Skipping custom fields for missing DocType {doctype_name!r}"
            )
            continue
        for field in fields:
            existing_name = frappe.db.exists(
                "Custom Field", {"dt": doctype_name, "fieldname": field["fieldname"]}
            )
            if not existing_name:
                custom_field = frappe.get_doc({
                    "doctype": "Custom Field",
                    "dt": doctype_name,
                    "module": "Nepal Compliance",
                    **field
                })
                custom_field.save()
                if not quiet:
                    frappe.msgprint(
                        _("Custom field '{0}' added successfully to {1}!").format(
                            field.get("label") or field["fieldname"], doctype_name
                        )
                    )
                created_fields.append({"dt": doctype_name, "fieldname": field["fieldname"]})
            else:
                updates = {}
                new_label = field.get("label")
                if new_label and frappe.db.get_value("Custom Field", existing_name, "label") != new_label:
                    updates["label"] = new_label
                if "permlevel" in field:
                    current = cint(frappe.db.get_value("Custom Field", existing_name, "permlevel"))
                    if current != cint(field["permlevel"]):
                        updates["permlevel"] = cint(field["permlevel"])
                # an amount follows the document's currency once its field names it
                if field["fieldtype"] == "Currency" and field.get("options"):
                    if frappe.db.get_value("Custom Field", existing_name, "options") != field["options"]:
                        updates["options"] = field["options"]
                if updates:
                    frappe.db.set_value("Custom Field", existing_name, updates)
                    # set_value skips Custom Field's own cache clear, so a cached form could keep the old field
                    frappe.clear_cache(doctype=doctype_name)
                elif not quiet:
                    frappe.msgprint(
                        _("Field '{0}' already exists in {1}.").format(
                            field.get("label") or field["fieldname"], doctype_name
                        )
                    )
        add_missing_columns(doctype_name, fields)

    return created_fields