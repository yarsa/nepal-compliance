import json

import frappe

CHART = "Asset Value Analytics"
FROM_DATE = "frappe.boot.current_fiscal_year?.[1] || frappe.datetime.add_months(frappe.datetime.nowdate(), -12)"
TO_DATE = "frappe.boot.current_fiscal_year?.[2] || frappe.datetime.nowdate()"


def use_date_range():
    """ERPNext's Fiscal Year chart crashes when the year starts mid-month (frappe/erpnext#72371), so plot the same year as a date range."""
    chart = frappe.db.get_value(
        "Dashboard Chart", CHART, ["filters_json", "dynamic_filters_json"], as_dict=True
    )
    if not chart:
        return
    filters = json.loads(chart.filters_json or "{}")
    # a chart someone set to another period is theirs to keep
    if filters.get("filter_based_on") != "Fiscal Year":
        return
    dynamic = json.loads(chart.dynamic_filters_json or "{}")
    filters["filter_based_on"] = "Date Range"
    dynamic.update(from_date=FROM_DATE, to_date=TO_DATE)
    frappe.db.set_value(
        "Dashboard Chart",
        CHART,
        {"filters_json": json.dumps(filters), "dynamic_filters_json": json.dumps(dynamic)},
    )
