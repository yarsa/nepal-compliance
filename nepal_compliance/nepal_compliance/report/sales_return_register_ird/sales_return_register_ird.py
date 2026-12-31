# Copyright (c) 2025, Yarsa Labs Pvt. Ltd. and contributors
# For license information, please see LICENSE at the root of this repository

import frappe
from frappe import _
from frappe.utils import flt

from nepal_compliance.ird_checks import (
    check_columns,
    check_summary,
    decorate_rows,
    filter_summary_rows,
    only_readable,
    report_permission_condition,
)
from nepal_compliance.ird_filters import (
    apply_ird_posting_date_filters,
    invoice_link_fields,
)
from nepal_compliance.ird_sequence import append_sequence_gaps
from nepal_compliance.utils import (
    distribute_item_vat,
    get_vat_breakup,
    invoice_ird_total,
    is_exempt_report_item,
    item_taxable_amount,
    legacy_ird_item_is_exempt,
    resolve_report_vat_source,
    use_legacy_ird_report_calculation,
)

ITEM_QUERY_BATCH_SIZE = 500


def execute(filters=None):
    """Run the IRD Sales Return Register and return columns plus rows."""
    columns = check_columns(get_columns())
    data = decorate_rows(get_data(filters or {}), "Sales Invoice", filters)
    data = append_sequence_gaps(data, filters, is_return=True)
    summary = [check_summary(data)]
    return columns, filter_summary_rows(data, filters), None, None, summary

def get_columns():
    """Column definitions for the IRD Sales Return Register."""
    return [
        {"label": _("मिति"), "fieldname": "posting_date", "fieldtype": "Date", "width": 150},
        {"label": _("बीजक नं."), "fieldname": "invoice", "fieldtype": "Data", "width": 200},
        {"label": _("खरिदकर्ताको नाम"), "fieldname": "customer_name", "fieldtype": "Data", "width": 160},
        {"label": _("खरिदकर्ताको स्थायी लेखा नम्बर"), "fieldname": "pan", "fieldtype": "Data", "width": 120},
        {"label": _("वस्तु वा सेवाको नाम"), "fieldname": "name", "fieldtype": "Data", "width": 200},
        {"label": _("वस्तु वा सेवाको परिमाण"), "fieldname": "qty", "fieldtype": "Float", "width": 120},
        {"label": _("वस्तु वा सेवाको एकाइ"), "fieldname": "uom", "fieldtype": "Data", "width": 100},
        {"label": _("जम्मा फिर्ता मूल्य (रु)"), "fieldname": "total", "fieldtype": "Float", "width": 120},
        {"label": _("स्थानीय कर छुटको फिर्ता  मूल्य (रु)"), "fieldname": "tax_exempt", "fieldtype": "Float", "width": 100},
        {"label": _("करयोग्य फिर्ता मूल्य (रु)"), "fieldname": "taxable_amount", "fieldtype": "Float", "width": 120},
        {"label": _("करयोग्य फिर्ता कर (रु)"), "fieldname": "tax_amount", "fieldtype": "Float", "width": 120}
    ]

def get_data(filters):
    """Build sales return register rows from submitted returns in the filter range."""
    filters = filters or {}
    legacy = use_legacy_ird_report_calculation()
    conditions = ["si.docstatus = 1", "si.is_return = 1"]
    values = {}

    if filters.get("company"):
        conditions.append("si.company = %(company)s")
        values["company"] = filters.get("company")

    if filters.get("customer"):
        conditions.append("si.customer = %(customer)s")
        values["customer"] = filters.get("customer")

    if filters.get("return_invoice"):
        conditions.append("si.name = %(return_invoice)s")
        values["return_invoice"] = filters.get("return_invoice")

    apply_ird_posting_date_filters(filters, conditions, values, "si.posting_date")

    conditions_sql = " AND ".join(conditions) + report_permission_condition(
        "Sales Invoice", "si"
    )

    # every amount is in the company currency, as IRD wants the registers in rupees;
    # item_vat_detail and item_wise_tax_detail already are. The legacy calculation keeps the invoice currency
    base = "" if legacy else "base_"
    query = """
        SELECT
            si.name as invoice,
            si.{base}rounded_total as rounded_total,
            si.{base}grand_total as grand_total,
            ROUND(si.summary_grand_total * si.conversion_rate, 2) as summary_grand_total,
            si.posting_date,
            si.customer_name,
            si.tax_id as pan,
            si.customer,
            si.company,
            si.{base}total as total,
            si.{base}total_taxes_and_charges as total_tax,
            si.taxable_amount as stored_taxable_amount,
            si.vat_amount as stored_vat_amount,
            si.item_vat_detail as stored_item_vat_detail,
            c.tax_id as customer_tax_id
        FROM `tabSales Invoice` si
        LEFT JOIN `tabCustomer` c ON si.customer = c.name
        WHERE {conditions}
        ORDER BY si.posting_date
    """

    query = query.replace("{base}", base).replace("{conditions}", conditions_sql)

    invoices = only_readable("Sales Invoice", frappe.db.sql(query, values, as_dict=True), "invoice")
    data = []

    vat_breakup = (
        {}
        if legacy
        else get_vat_breakup("Sales Invoice", {inv.invoice: inv.company for inv in invoices})
    )

    invoice_names = [inv.invoice for inv in invoices]
    items_by_invoice = {}
    for start in range(0, len(invoice_names), ITEM_QUERY_BATCH_SIZE):
        batch_names = invoice_names[start:start + ITEM_QUERY_BATCH_SIZE]
        batch_items = frappe.get_all(
            "Sales Invoice Item",
            filters={"parent": ["in", batch_names]},
            fields=["parent", "is_nontaxable_item", f"{base}net_amount as net_amount", "amount", "item_code", "qty", "uom", "item_name", "item_tax_template"],
            limit_page_length=0,
        )
        for item in batch_items:
            items_by_invoice.setdefault(item.parent, []).append(item)

    item_codes = list(
        {
            item.get("item_code")
            for items in items_by_invoice.values()
            for item in items
            if item.get("item_code")
        }
    )
    asset_items = set()
    if legacy:
        for start in range(0, len(item_codes), ITEM_QUERY_BATCH_SIZE):
            asset_items.update(
                frappe.get_all(
                    "Item",
                    filters={
                        "item_code": [
                            "in",
                            item_codes[start : start + ITEM_QUERY_BATCH_SIZE],
                        ],
                        "is_fixed_asset": 1,
                    },
                    pluck="item_code",
                )
            )

    grand_qty = grand_total = grand_tax_exempt = grand_taxable = grand_tax = 0.0

    for inv in invoices:
        items = items_by_invoice.get(inv.invoice, [])

        item_vat_map, stored, breakup = (
            ({}, False, {})
            if legacy
            else resolve_report_vat_source(inv, vat_breakup)
        )

        tax_exempt_total = taxable_total = total_qty = tax_total = 0.0

        row_vat = [0.0] * len(items) if legacy else distribute_item_vat(items, item_vat_map)
        legacy_taxable_total = sum(
            flt(item.get("net_amount"))
            for item in items
            if not legacy_ird_item_is_exempt(item, inv.total_tax)
            and item.get("item_code") not in asset_items
        ) if legacy else 0.0

        for item, item_vat in zip(items, row_vat, strict=True):
            net = flt(item.get("net_amount"))
            qty = flt(item.get("qty") or 0)
            is_nontaxable = (
                legacy_ird_item_is_exempt(item, inv.total_tax)
                if legacy
                else is_exempt_report_item(item, item_vat, item_vat_map, stored, breakup)
            )

            total_qty += abs(qty)

            tax_exempt_item = taxable_amount_item = tax_amount_item = 0.0
            if is_nontaxable or (legacy and item.get("item_code") in asset_items):
                tax_exempt_item = net
                tax_exempt_total += net
            else:
                taxable_amount_item = (
                    net
                    if legacy
                    else item_taxable_amount(item, item_vat, item_vat_map, 4)
                )
                tax_amount_item = (
                    net / legacy_taxable_total * flt(inv.total_tax)
                    if legacy and legacy_taxable_total
                    else item_vat
                )
                taxable_total += taxable_amount_item
                tax_total += tax_amount_item

            data.append({
                "posting_date": inv.posting_date or "",
                "invoice": inv.invoice,
                **invoice_link_fields("Sales Invoice", inv.invoice),
                "customer_name": inv.customer_name,
                "pan": inv.pan or inv.customer_tax_id,
                "name": item.get("item_name") or item.get("item_code"),
                "qty": abs(qty),
                "uom": item.get("uom") or "",
                "total": abs(flt(net)),
                "tax_exempt": abs(flt(tax_exempt_item)),
                "taxable_amount": abs(flt(taxable_amount_item)),
                "tax_amount": abs(flt(tax_amount_item)),
            })

        data.append({
            "posting_date": "",
            "invoice": "",
            **invoice_link_fields("", ""),
            "customer_name": "जम्मा",
            "pan": "",
            "name": "",
            "qty": abs(total_qty),
            "uom": "",
            "total": abs(
                (flt(inv.rounded_total) or flt(inv.grand_total))
                if legacy
                else flt(invoice_ird_total(inv))
            ),
            "tax_exempt": abs(flt(tax_exempt_total)),
            "taxable_amount": abs(flt(taxable_total)),
            "tax_amount": abs(flt(tax_total)),
        })

        grand_qty += abs(total_qty)
        grand_total += abs(
            (flt(inv.rounded_total) or flt(inv.grand_total))
            if legacy
            else flt(invoice_ird_total(inv))
        )
        grand_tax_exempt += abs(flt(tax_exempt_total))
        grand_taxable += abs(flt(taxable_total))
        grand_tax += abs(flt(tax_total))

    data.append({
        "posting_date": "",
        "invoice": "",
        **invoice_link_fields("", ""),
        "customer_name": "कुल जम्मा",
        "pan": "",
        "name": "",
        "qty": grand_qty,
        "uom": "",
        "total": grand_total,
        "tax_exempt": grand_tax_exempt,
        "taxable_amount": grand_taxable,
        "tax_amount": grand_tax
    })

    return data
