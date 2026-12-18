# Copyright (c) 2024, Yarsa Labs Pvt. Ltd. and contributors
# For license information, please see LICENSE at the root of this repository

import frappe
from frappe import _

from nepal_compliance.ird_filters import ird_purchase_exclusion_condition

def execute(filters=None):
    columns = [
        _("Invoice No") + ":Text:200",
        _("Date") + ":Date:150",
        _("Customer/Supplier") + ":Data:200",
        _("VAT/PAN Number") + ":Data:150",
        _("Sales Amount") + ":Currency:150",
        _("VAT Collected (Sales)") + ":Currency:150",
        _("Purchase Amount") + ":Currency:150",
        _("VAT Paid (Purchase)") + ":Currency:150",
        _("Net VAT Payable/Receivable") + ":Currency:250"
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

    party_type = filters.get("party_type", "All")
    sales_invoices = []
    purchase_invoices = []

    # company currency, and the same VAT figure the invoice summary and the dashboards use
    sales_invoices_query = """
        SELECT si.name AS invoice_no, si.posting_date, si.customer AS customer, COALESCE(si.vat_number, si.tax_id) AS vat_number, si.base_rounded_total AS sales_amount,
               si.vat_amount * si.conversion_rate AS sales_vat
        FROM `tabSales Invoice` si
        WHERE {conditions}
        ORDER BY si.posting_date ASC
    """
    
    sales_invoices_query = sales_invoices_query.replace("{conditions}", conditions)

    purchase_invoices_query = """
        SELECT pi.name AS invoice_no, pi.posting_date, pi.supplier AS supplier, COALESCE(pi.vat_number, pi.tax_id) AS vat_number, pi.base_grand_total AS purchase_amount,
               pi.vat_amount * pi.conversion_rate AS purchase_vat
        FROM `tabPurchase Invoice` pi
        WHERE {purchase_conditions}
        ORDER BY pi.posting_date ASC
    """
    purchase_invoices_query = purchase_invoices_query.replace("{purchase_conditions}", purchase_conditions)
    
    params = {
        'from_nepali_date': from_nepali_date,
        'to_nepali_date': to_nepali_date
    }
    params["company"] = filters.get("company")
    if filters.get("customer"):
        params["customer"] = filters.get("customer")
    if filters.get("supplier"):
        params["supplier"] = filters.get("supplier")

    if party_type in ["Customer", "All"]:
        sales_invoices = frappe.db.sql(sales_invoices_query, values=params, as_dict=True)
    if party_type in ["Supplier", "All"]:
        purchase_invoices = frappe.db.sql(purchase_invoices_query, values=params, as_dict=True)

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
                net_vat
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
                net_vat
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
                -purchase_vat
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
        total_net_vat
    ])
    return columns, data