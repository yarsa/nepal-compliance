# Copyright (c) 2024, Yarsa Labs Pvt. Ltd. and contributors
# For license information, please see LICENSE at the root of this repository

import frappe
from frappe import _

from nepal_compliance.ird_checks import only_readable, report_permission_condition
from nepal_compliance.ird_filters import ird_purchase_exclusion_condition
from nepal_compliance.utils import get_configured_vat_accounts


def vat_expr(alias, doctype, tax_table, account):
    # the stored summary is right only once it was worked out with a VAT account (item_vat_detail set);
    # older invoices fall back to their tax rows on the VAT account
    return f"""CASE WHEN IFNULL({alias}.item_vat_detail, '') != '' THEN {alias}.vat_amount * {alias}.conversion_rate
        ELSE (SELECT IFNULL(SUM(IFNULL(t.base_tax_amount_after_discount_amount, t.base_tax_amount)), 0)
              FROM `{tax_table}` t
              WHERE t.parent = {alias}.name AND t.parenttype = '{doctype}' AND t.account_head = %({account})s)
        END"""

def execute(filters=None):
    columns = [
        _("Invoice No") + ":Text:200",
        _("Date") + ":Date:150",
        _("Customer/Supplier") + ":Data:200",
        _("VAT/PAN Number") + ":Data:150",
        _("Sales Amount") + ":Currency/currency:150",
        _("VAT Collected (Sales)") + ":Currency/currency:150",
        _("Purchase Amount") + ":Currency/currency:150",
        _("VAT Paid (Purchase)") + ":Currency/currency:150",
        _("Net VAT Payable/Receivable") + ":Currency/currency:250",
        # amounts are in the company currency
        {"label": _("Currency"), "fieldname": "currency", "fieldtype": "Link", "options": "Currency", "hidden": 1},
    ]
    data = []
    
    total_sales_vat = 0
    total_purchase_vat = 0
    total_net_vat = 0
    total_sales_amount = 0
    total_purchase_amount = 0

    conditions = "si.docstatus = 1"
    purchase_conditions = "pi.docstatus = 1"
    if exclusion := ird_purchase_exclusion_condition("pi"):
        purchase_conditions += f" AND {exclusion}"

    # one company, so every amount is in one base currency
    if not filters.get("company"):
        frappe.throw(_("Select a company."))
    accounts = get_configured_vat_accounts().get(filters.get("company")) or {}
    # only the side the report shows needs its account
    sides = {"Customer": ("sales",), "Supplier": ("purchase",)}.get(filters.get("party_type"), ("sales", "purchase"))
    if missing := tuple(side for side in sides if not accounts.get(side)):
        message = {
            ("sales",): _("Set the sales VAT account for {0} in Nepal Compliance Settings."),
            ("purchase",): _("Set the purchase VAT account for {0} in Nepal Compliance Settings."),
        }.get(missing, _("Set the sales and purchase VAT accounts for {0} in Nepal Compliance Settings."))
        frappe.throw(message.format(filters.get("company")))
    conditions += " AND si.company = %(company)s"
    purchase_conditions += " AND pi.company = %(company)s"

    from_nepali_date = filters.get("from_nepali_date")
    to_nepali_date = filters.get("to_nepali_date")

    if filters.get("from_nepali_date") and filters.get("to_nepali_date"):
        conditions += " AND si.posting_date BETWEEN %(from_nepali_date)s AND %(to_nepali_date)s"
        purchase_conditions += " AND pi.posting_date BETWEEN %(from_nepali_date)s AND %(to_nepali_date)s"
    elif from_nepali_date:
        conditions += " AND si.posting_date >= %(from_nepali_date)s"
        purchase_conditions += " AND pi.posting_date >= %(from_nepali_date)s"
    elif to_nepali_date:
        conditions += " AND si.posting_date <= %(to_nepali_date)s"
        purchase_conditions += " AND pi.posting_date <= %(to_nepali_date)s"
        
    if filters.get("party_type") == "Customer" and filters.get("customer"):
        conditions += " AND si.customer = %(customer)s"

    if filters.get("party_type") == "Supplier" and filters.get("supplier"):
        purchase_conditions += " AND pi.supplier = %(supplier)s"

    if "sales" in sides:
        conditions += report_permission_condition("Sales Invoice", "si")
    if "purchase" in sides:
        purchase_conditions += report_permission_condition("Purchase Invoice", "pi")

    party_type = filters.get("party_type", "All")
    sales_invoices = []
    purchase_invoices = []

    # company currency, and the same VAT figure the invoice summary and the dashboards use
    sales_invoices_query = """
        SELECT si.name AS invoice_no, si.posting_date, si.customer AS customer, COALESCE(si.vat_number, si.tax_id) AS vat_number,
               -- rounded total is 0 when rounding is off, on the invoice or in Global Defaults
               COALESCE(NULLIF(si.base_rounded_total, 0), si.base_grand_total) AS sales_amount,
               {vat} AS sales_vat
        FROM `tabSales Invoice` si
        WHERE {conditions}
        ORDER BY si.posting_date ASC
    """
    
    sales_invoices_query = sales_invoices_query.replace("{conditions}", conditions).replace(
        "{vat}", vat_expr("si", "Sales Invoice", "tabSales Taxes and Charges", "sales_vat_account")
    )

    purchase_invoices_query = """
        SELECT pi.name AS invoice_no, pi.posting_date, pi.supplier AS supplier, COALESCE(pi.vat_number, pi.tax_id) AS vat_number, pi.base_grand_total AS purchase_amount,
               {vat} AS purchase_vat
        FROM `tabPurchase Invoice` pi
        WHERE {purchase_conditions}
        ORDER BY pi.posting_date ASC
    """
    purchase_invoices_query = purchase_invoices_query.replace("{purchase_conditions}", purchase_conditions).replace(
        "{vat}", vat_expr("pi", "Purchase Invoice", "tabPurchase Taxes and Charges", "purchase_vat_account")
    )
    
    params = {
        'from_nepali_date': from_nepali_date,
        'to_nepali_date': to_nepali_date
    }
    params["company"] = filters.get("company")
    currency = frappe.get_cached_value("Company", params["company"], "default_currency")
    params["sales_vat_account"], params["purchase_vat_account"] = accounts.get("sales"), accounts.get("purchase")
    if filters.get("customer"):
        params["customer"] = filters.get("customer")
    if filters.get("supplier"):
        params["supplier"] = filters.get("supplier")

    if party_type in ["Customer", "All"]:
        sales_invoices = only_readable(
            "Sales Invoice", frappe.db.sql(sales_invoices_query, values=params, as_dict=True), "invoice_no"
        )
    if party_type in ["Supplier", "All"]:
        purchase_invoices = only_readable(
            "Purchase Invoice", frappe.db.sql(purchase_invoices_query, values=params, as_dict=True), "invoice_no"
        )

    for sale in sales_invoices:
        purchase = next((p for p in purchase_invoices if p['invoice_no'] == sale['invoice_no']), None)

        if purchase:
            purchase_vat = purchase['purchase_vat'] if purchase['purchase_vat'] is not None else 0
            net_vat = sale['sales_vat'] - purchase_vat
            invoice_link = f'<a href="/app/sales-invoice/{sale["invoice_no"]}" target="_blank">{sale["invoice_no"]}</a>'
            data.append([
                invoice_link,
                sale['posting_date'],
                sale['customer'],
                sale['vat_number'] or purchase['vat_number'],
                sale['sales_amount'],
                sale['sales_vat'],
                purchase['purchase_amount'],
                purchase_vat,
                net_vat,
                currency,
            ])
            total_sales_amount += sale['sales_amount'] or 0
            total_sales_vat += sale['sales_vat'] or 0
            total_purchase_amount += purchase['purchase_amount'] or 0
            total_purchase_vat += purchase_vat
            total_net_vat += net_vat or 0
        else:
            net_vat = sale['sales_vat']
            invoice_link = f'<a href="/app/sales-invoice/{sale["invoice_no"]}" target="_blank">{sale["invoice_no"]}</a>'
            data.append([
                invoice_link,
                sale['posting_date'],
                sale['customer'],
                sale['vat_number'],
                sale['sales_amount'],
                sale['sales_vat'],
                0,
                0,
                net_vat,
                currency,
            ])
            total_sales_amount += sale['sales_amount'] or 0
            total_sales_vat += sale['sales_vat'] or 0
            total_net_vat += net_vat or 0
        
    for purchase in purchase_invoices:
        if not any(sale['invoice_no'] == purchase['invoice_no'] for sale in sales_invoices):
            purchase_vat = purchase['purchase_vat'] if purchase['purchase_vat'] is not None else 0
            invoice_link = f'<a href="/app/purchase-invoice/{purchase["invoice_no"]}" target="_blank">{purchase["invoice_no"]}</a>'
            data.append([
                invoice_link,
                purchase['posting_date'],
                purchase['supplier'],
                purchase['vat_number'],
                0,
                0,
                purchase['purchase_amount'],
                purchase_vat,
                -purchase_vat,
                currency,
            ])
            total_purchase_amount += purchase['purchase_amount'] or 0
            total_purchase_vat += purchase_vat
            total_net_vat -= purchase_vat
    data.append([
        _("Total"),
        "", "", "",
        total_sales_amount,
        total_sales_vat,
        total_purchase_amount,
        total_purchase_vat,
        total_net_vat,
        currency,
    ])
    return columns, data