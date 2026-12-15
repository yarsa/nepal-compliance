import re
from datetime import timedelta

import frappe
from frappe import _
from frappe.core.doctype.user_permission.user_permission import get_user_permissions
from frappe.utils import add_days, add_years, cint, date_diff, flt, fmt_money, get_datetime, getdate, nowdate

from nepal_compliance.nepali_date_utils.nepali_date import ad_to_bs

BS_MONTHS = [
    "Baishakh", "Jestha", "Ashadh", "Shrawan", "Bhadra", "Ashwin",
    "Kartik", "Mangsir", "Poush", "Magh", "Falgun", "Chaitra",
]
PAGE = "nc-analytics"
PAYROLL_ROLES = {"HR User", "HR Manager"}
INCOME_TAX = ["Income Tax Married", "Income Tax Unmarried", "TDS"]
SSF = ["Employee's Contribution SSF", "Employer's Contribution SSF"]


class Period:
    def __init__(self, company, start, end, previous=None):
        self.company, self.start, self.end, self.previous = company, getdate(start), getdate(end), previous
        self.labels, self._months, self._days = [], {}, {}
        day = self.start
        while day <= self.end:
            bs = ad_to_bs(day)
            key = (bs["year"], bs["month"])
            if key not in self._months:
                self._months[key] = len(self.labels)
                self.labels.append(f"{BS_MONTHS[bs['month'] - 1]} {bs['year']}")
            self._days[day] = self._months[key]
            day += timedelta(days=1)

    def so_far(self, series):
        # months up to today, so a year in progress doesn't trail off to zero
        today = getdate(nowdate())
        if today < self.start:
            return None
        return series[: self.month_of(min(today, self.end)) + 1]

    def month_of(self, day):
        return self._days.get(getdate(day))

    def between(self, field="posting_date"):
        return [field, "between", [self.start, self.end]]

    def month_ranges(self):
        """(first day, last day) of each BS month in labels order."""
        ranges = [None] * len(self.labels)
        for day in sorted(self._days):
            i = self._days[day]
            ranges[i] = (ranges[i][0] if ranges[i] else day, day)
        return ranges


def card(label, value, fmt="Currency", indicator=None, previous=None, better=None, note=None, trend=None):
    # value None means there's nothing to measure, not zero
    value = None if value is None else flt(value)
    previous = None if previous is None else flt(previous)
    return {"type": "card", "label": label, "value": value, "format": fmt, "indicator": indicator,
            "previous": previous, "better": better, "note": note if indicator else None, "trend": trend}


def chart(title, kind, labels, datasets, width=6, fmt="Currency", colors=None, below_zero=None):
    return {"type": "chart", "title": title, "kind": kind, "labels": labels, "datasets": datasets, "width": width,
            "format": fmt, "colors": colors, "below_zero": below_zero}


def heatmap(title, points, period, width=12):
    return {"type": "heatmap", "title": title, "points": points, "start": str(period.start), "end": str(period.end), "width": width}


def readable(*doctypes):
    return all(frappe.has_permission(dt, "read") for dt in doctypes)


def in_base(field):
    # VAT summary fields are stored in the invoice currency
    return f"sum({field} * conversion_rate)"


_IN_BASE = re.compile(r"sum\((\w+) \* conversion_rate\)", re.I)
_AGGREGATE = re.compile(r"(sum|count)\((`tab[\w ]+`\.\w+|\w+)\)", re.I)


def aggregate(doctype, exprs, filters, keys=(), **kwargs):
    """get_list rows with each expr as v0, v1, ..., grouped by keys [(field, alias)].

    Frappe 16 refuses SQL strings in fields, so each "sum(x)" / "count(x)" goes
    as a function dict. An in_base() sum is grouped by conversion_rate and
    converted here, and a child-table sum selects name, which Frappe needs.
    """
    fields = [f"{field} as {alias}" for field, alias in keys]
    group_by = [field for field, _alias in keys]
    scaled, child = [], False
    for i, expr in enumerate(exprs):
        alias = f"v{i}"
        if match := _IN_BASE.fullmatch(expr):
            fields.append({"SUM": match.group(1), "as": alias})
            scaled.append(alias)
        elif match := _AGGREGATE.fullmatch(expr):
            fields.append({match.group(1).upper(): match.group(2), "as": alias})
            child = child or match.group(2).startswith("`tab")
        else:
            raise ValueError(f"Unsupported analytics expression: {expr}")
    if scaled:
        fields.append("conversion_rate")
        group_by.append("conversion_rate")
    if child:
        fields.append("name")
    kwargs.setdefault("limit", 0)
    rows = frappe.get_list(doctype, filters=filters, fields=fields, group_by=", ".join(group_by) or None, **kwargs)
    for row in rows:
        for alias in scaled:
            row[alias] = flt(row.get(alias)) * (flt(row.get("conversion_rate")) or 1)
    return rows


def count(doctype, filters):
    return total(doctype, "count(name)", filters)


def total(doctype, expr, filters):
    return sum(flt(row.get("v0")) for row in aggregate(doctype, [expr], filters))


def earlier(p, doctype, expr, filters, field="posting_date"):
    if not p.previous:
        return None
    return total(doctype, expr, [[field, "between", list(p.previous)] if f[:2] == [field, "between"] else f for f in filters])


def monthly(period, doctype, exprs, filters, date_field="posting_date"):
    series = [[0.0] * len(period.labels) for _ in exprs]
    for row in aggregate(doctype, exprs, filters, keys=[(date_field, "day")]):
        month = period.month_of(row.day)
        if month is None:
            continue
        for i in range(len(exprs)):
            series[i][month] += flt(row.get(f"v{i}"))
    return series


def grouped(doctype, field, expr, filters, limit=10):
    rows = aggregate(doctype, [expr], filters, keys=[(field, "label")], order_by="v0 desc", limit=limit)
    return [r.label or _("Not Set") for r in rows], [flt(r.v0) for r in rows]


def daily(doctype, filters, date_field="posting_date"):
    rows = aggregate(doctype, ["count(name)"], filters, keys=[(date_field, "day")])
    return {str(r.day): cint(r.v0) for r in rows}


def monthly_count(period, doctype, filters, field="creation"):
    """Count per BS month of a datetime field, one query per month (no SQL date() in fields)."""
    series = []
    for first, last in period.month_ranges():
        month = [[field, ">=", get_datetime(first)], [field, "<", get_datetime(add_days(last, 1))]]
        series.append(total(doctype, "count(name)", filters + month))
    return series


def component_monthly(period, filters, components):
    """Salary Detail amounts per BS month for the given components.

    Summed from Salary Detail directly: Frappe 16's get_list joins only the
    earnings table, which would drop deductions such as income tax and SSF.
    """
    series = [0.0] * len(period.labels)
    slips = {r.name: r.start_date for r in frappe.get_list("Salary Slip", filters=filters, fields=["name", "start_date"], limit=0)}
    if not slips:
        return series
    for row in frappe.get_all(
        "Salary Detail",
        filters={"parenttype": "Salary Slip", "parent": ["in", list(slips)], "salary_component": ["in", components]},
        fields=["parent", {"SUM": "amount", "as": "amount"}],
        group_by="parent",
        limit=0,
    ):
        month = period.month_of(slips[row.parent])
        if month is not None:
            series[month] += flt(row.amount)
    return series


def sales(p):
    if not readable("Sales Invoice"):
        return None
    base = [["company", "=", p.company], ["docstatus", "=", 1], p.between()]
    sales_only = base + [["is_return", "=", 0]]
    net = total("Sales Invoice", "sum(base_net_total)", base)
    count = total("Sales Invoice", "count(name)", sales_only)
    returns = total("Sales Invoice", "sum(base_net_total)", base + [["is_return", "=", 1]])
    no_pan = total("Sales Invoice", "count(name)", sales_only + [["tax_id", "is", "not set"]])
    cancelled = total("Sales Invoice", "count(name)", [["company", "=", p.company], ["docstatus", "=", 2], p.between()])
    net_series, vat_series = monthly(p, "Sales Invoice", ["sum(base_net_total)", in_base("vat_amount")], base)
    split = [total("Sales Invoice", in_base(f), base) for f in ("taxable_amount", "non_taxable_amount", "excise_amount")]
    customers = grouped("Sales Invoice", "customer_name", "sum(base_net_total)", base)
    countries = grouped("Sales Invoice", "ird_party_country", "sum(base_net_total)", sales_only)
    return {
        "title": _("Sales"),
        "widgets": [
            card(_("Net Sales"), net, better="up", previous=earlier(p, "Sales Invoice", "sum(base_net_total)", base),
                 trend=p.so_far(net_series)),
            card(_("Output VAT"), total("Sales Invoice", in_base("vat_amount"), base),
                 previous=earlier(p, "Sales Invoice", in_base("vat_amount"), base), trend=p.so_far(vat_series)),
            card(_("Invoices"), count, "Int", better="up", previous=earlier(p, "Sales Invoice", "count(name)", sales_only)),
            card(_("Average Invoice"), net / count if count else None),
            card(_("Returns"), abs(returns), indicator="orange" if returns else None, note=_("Review")),
            card(_("Cancelled Invoices"), cancelled, "Int", indicator="red" if cancelled else None, note=_("Review")),
            card(_("Invoices Without Buyer PAN"), no_pan, "Int", indicator="orange" if no_pan else None, note=_("Review")),
            chart(_("Sales and Output VAT by Month"), "bar", p.labels,
                  [{"name": _("Net Sales"), "values": net_series}, {"name": _("Output VAT"), "values": vat_series}], 12),
            chart(_("Top Customers"), "ranking", customers[0], [{"name": _("Net Sales"), "values": customers[1]}]),
            chart(_("Taxable vs Non-Taxable"), "donut", [_("Taxable"), _("Non-Taxable"), _("Excise")],
                  [{"name": _("Amount"), "values": split}]),
            chart(_("Sales by Country"), "percentage", countries[0], [{"name": _("Net Sales"), "values": countries[1]}], 12),
            heatmap(_("Invoices per Day"), daily("Sales Invoice", sales_only), p),
        ],
    }


def cbms(p):
    if not readable("Sales Invoice") or not frappe.db.get_single_value("CBMS Settings", "configure_cbms"):
        return None
    base = [["company", "=", p.company], ["docstatus", "=", 1], p.between()]
    synced = total("Sales Invoice", "count(name)", base + [["cbms_status", "=", "Success"]])
    failed = total("Sales Invoice", "count(name)", base + [["cbms_status", "=", "Failed"]])
    pending = total("Sales Invoice", "count(name)", base) - synced - failed
    sent = synced + failed
    failures = monthly(p, "Sales Invoice", ["count(name)"], base + [["cbms_status", "=", "Failed"]])[0]
    return {
        "title": _("IRD CBMS"),
        "widgets": [
            card(_("Synced"), synced, "Int", indicator="green" if synced and not (failed or pending) else None, note=_("All sent")),
            card(_("Failed"), failed, "Int", indicator="red" if failed else None, note=_("Resend")),
            card(_("Not Sent"), pending, "Int", indicator="orange" if pending else None, note=_("Pending")),
            card(_("Success Rate"), synced * 100 / sent if sent else None, "Percent"),
            chart(_("Sync Status"), "donut", [_("Synced"), _("Failed"), _("Not Sent")],
                  [{"name": _("Invoices"), "values": [synced, failed, pending]}], fmt="Int", colors=["green", "red", "orange"]),
            chart(_("Failures by Month"), "bar", p.labels, [{"name": _("Failed"), "values": failures}], fmt="Int", colors=["red"]),
        ],
    }


def purchases(p):
    if not readable("Purchase Invoice"):
        return None
    base = [["company", "=", p.company], ["docstatus", "=", 1], p.between()]
    bills = base + [["is_return", "=", 0]]
    non_vat = frappe.get_all("Supplier", filters={"is_not_vat_registered": 1}, pluck="name")
    net_series, vat_series = monthly(p, "Purchase Invoice", ["sum(base_net_total)", in_base("vat_amount")], base)
    split = [total("Purchase Invoice", in_base(f), base) for f in ("taxable_amount", "non_taxable_amount", "excise_amount")]
    suppliers = grouped("Purchase Invoice", "supplier_name", "sum(base_net_total)", base)
    return {
        "title": _("Purchases"),
        "widgets": [
            card(_("Net Purchases"), total("Purchase Invoice", "sum(base_net_total)", base),
                 previous=earlier(p, "Purchase Invoice", "sum(base_net_total)", base), trend=p.so_far(net_series)),
            card(_("Input VAT"), total("Purchase Invoice", in_base("vat_amount"), base),
                 previous=earlier(p, "Purchase Invoice", in_base("vat_amount"), base), trend=p.so_far(vat_series)),
            card(_("Imports"), total("Purchase Invoice", "count(name)", bills + [["customs_declaration_number", "is", "set"]]), "Int"),
            card(_("From Non-VAT Suppliers"),
                 total("Purchase Invoice", "sum(base_net_total)", base + [["supplier", "in", non_vat]]) if non_vat else 0),
            card(_("PAN / Abbreviated Bills"), total("Purchase Invoice", "count(name)", bills + [["is_pan_or_abbreviated_bill", "=", 1]]), "Int"),
            card(_("Excluded from IRD Register"), total("Purchase Invoice", "count(name)", base + [["exclude_from_ird_register", "=", 1]]), "Int"),
            card(_("Returns"), abs(total("Purchase Invoice", "sum(base_net_total)", base + [["is_return", "=", 1]]))),
            chart(_("Purchases and Input VAT by Month"), "bar", p.labels,
                  [{"name": _("Net Purchases"), "values": net_series}, {"name": _("Input VAT"), "values": vat_series}], 12),
            chart(_("Taxable vs Non-Taxable"), "donut", [_("Taxable"), _("Non-Taxable"), _("Excise")],
                  [{"name": _("Amount"), "values": split}]),
            chart(_("Top Suppliers"), "ranking", suppliers[0], [{"name": _("Net Purchases"), "values": suppliers[1]}]),
        ],
    }


def vat_tds(p):
    if not readable("Sales Invoice", "Purchase Invoice"):
        return None
    base = [["company", "=", p.company], ["docstatus", "=", 1], p.between()]
    output = monthly(p, "Sales Invoice", [in_base("vat_amount")], base)[0]
    inputs = monthly(p, "Purchase Invoice", [in_base("vat_amount")], base)[0]
    net = [o - i for o, i in zip(output, inputs)]
    tds = total(
        "Purchase Invoice", "sum(`tabPurchase Taxes and Charges`.base_tax_amount)",
        base + [["Purchase Taxes and Charges", "is_tax_withholding_account", "=", 1]],
    )
    output_before = earlier(p, "Sales Invoice", in_base("vat_amount"), base)
    input_before = earlier(p, "Purchase Invoice", in_base("vat_amount"), base)
    net_before = None if output_before is None else output_before - input_before
    widgets = [
        card(_("Output VAT"), sum(output), previous=output_before, trend=p.so_far(output)),
        card(_("Input VAT"), sum(inputs), previous=input_before, trend=p.so_far(inputs)),
        card(_("Net VAT Payable"), sum(net), indicator="red" if sum(net) > 0 else "green" if sum(net) < 0 else None,
             note=_("Due") if sum(net) > 0 else _("Credit"), previous=net_before, better="down", trend=p.so_far(net)),
        card(_("TDS Withheld on Purchases"), tds),
    ]
    if readable("Payment Entry"):
        widgets.append(card(_("Customer TDS Receivable"), total("Payment Entry", "sum(customer_tds_amount)", base)))
    widgets.append(chart(_("VAT by Month"), "bar", p.labels, [
        {"name": _("Output VAT"), "values": output},
        {"name": _("Input VAT"), "values": inputs},
        {"name": _("Net Payable"), "values": net, "chartType": "line"},
    ], 12, below_zero=_("VAT credit")))
    return {"title": _("VAT and TDS"), "widgets": widgets}


def payroll(p):
    # Employee role can read own slips; aggregates are for HR only
    if not PAYROLL_ROLES & set(frappe.get_roles()) or not readable("Salary Slip"):
        return None
    base = [["company", "=", p.company], ["docstatus", "=", 1], p.between("start_date")]

    gross, net_pay = monthly(p, "Salary Slip", ["sum(base_gross_pay)", "sum(base_net_pay)"], base, "start_date")
    tax = component_monthly(p, base, INCOME_TAX)
    ssf = component_monthly(p, base, SSF)
    departments = grouped("Salary Slip", "department", "sum(base_gross_pay)", base)
    widgets = [
        card(_("Gross Pay"), sum(gross), previous=earlier(p, "Salary Slip", "sum(base_gross_pay)", base, "start_date"),
             trend=p.so_far(gross)),
        card(_("Net Pay"), sum(net_pay), previous=earlier(p, "Salary Slip", "sum(base_net_pay)", base, "start_date"),
             trend=p.so_far(net_pay)),
        card(_("Taxable Salary"), total("Salary Slip", "sum(taxable_salary)", base)),
        card(_("Income Tax Deducted"), sum(tax), trend=p.so_far(tax)),
        card(_("SSF Contributions"), sum(ssf), trend=p.so_far(ssf)),
    ]
    if readable("Employee"):
        widgets.append(card(_("Active Employees"), count("Employee", [["company", "=", p.company], ["status", "=", "Active"]]), "Int"))
    widgets += [
        chart(_("Gross and Net Pay by Month"), "bar", p.labels,
              [{"name": _("Gross Pay"), "values": gross}, {"name": _("Net Pay"), "values": net_pay}]),
        chart(_("Income Tax and SSF by Month"), "line", p.labels,
              [{"name": _("Income Tax"), "values": tax}, {"name": _("SSF"), "values": ssf}]),
        chart(_("Salary Cost by Department"), "donut", departments[0], [{"name": _("Gross Pay"), "values": departments[1]}]),
    ]
    if readable("Leave Application"):
        leaves = grouped(
            "Leave Application", "leave_type", "sum(total_leave_days)",
            [["company", "=", p.company], ["docstatus", "=", 1], ["status", "=", "Approved"], p.between("from_date")],
        )
        widgets.append(chart(_("Leave Taken by Type"), "bar", leaves[0], [{"name": _("Days"), "values": leaves[1]}], fmt="Float"))
    if readable("Attendance"):
        present = [["company", "=", p.company], ["docstatus", "=", 1], ["status", "=", "Present"], p.between("attendance_date")]
        widgets.append(heatmap(_("Attendance per Day"), daily("Attendance", present, "attendance_date"), p))
    return {"title": _("Payroll"), "widgets": widgets}


def compliance(p):
    widgets = []
    if readable("Customer"):
        widgets.append(card(_("Customers Without PAN"), count("Customer", [["disabled", "=", 0], ["tax_id", "is", "not set"]]), "Int"))
    if readable("Supplier"):
        widgets.append(card(_("Suppliers Without PAN"), count("Supplier", [["disabled", "=", 0], ["tax_id", "is", "not set"]]), "Int"))
    elapsed = min(max(date_diff(nowdate(), p.start) + 1, 0), date_diff(p.end, p.start) + 1)
    widgets.append(card(_("Fiscal Year Elapsed"), elapsed * 100 / (date_diff(p.end, p.start) + 1), "Percent"))
    if readable("Version"):
        series = monthly_count(p, "Version", [])
        widgets.append(chart(_("Audit Log Changes by Month"), "bar", p.labels, [{"name": _("Changes"), "values": series}], 12, "Int"))
    return {"title": _("Compliance"), "widgets": widgets}


def tax_this_month(doctype, filters=None):
    filters = frappe.parse_json(filters or {})
    company = (filters.get("company") if isinstance(filters, dict) else None) or frappe.defaults.get_user_default("Company")
    today = getdate(nowdate())
    value = total(doctype, in_base("vat_amount"), [
        ["company", "=", company], ["docstatus", "=", 1],
        ["posting_date", "between", [today.replace(day=1), today]],
    ]) if frappe.has_permission(doctype, "read") else 0
    currency = frappe.get_cached_value("Company", company, "default_currency") if company else None
    return fmt_money(value, precision=0, currency=currency)


@frappe.whitelist()
def output_vat_this_month(filters: str | dict | None = None):
    return tax_this_month("Sales Invoice", filters)


@frappe.whitelist()
def input_vat_this_month(filters: str | dict | None = None):
    return tax_this_month("Purchase Invoice", filters)


def previous_period(start, end):
    # Same stretch of the previous fiscal year, so a year in progress isn't compared with a full one
    today = getdate(nowdate())
    if today < start:
        return None
    dates = frappe.db.get_value("Fiscal Year", {"year_end_date": add_days(start, -1)}, ["year_start_date", "year_end_date"])
    prev_start, prev_end = (getdate(d) for d in dates) if dates else (add_years(start, -1), add_days(start, -1))
    if today < end:
        prev_end = min(prev_end, add_days(prev_start, date_diff(today, start)))
    return prev_start, prev_end


def current_fiscal_year():
    today = nowdate()
    return frappe.db.get_value(
        "Fiscal Year", {"disabled": 0, "year_start_date": ["<=", today], "year_end_date": [">=", today]}, "name"
    )


DASHBOARD_DOCTYPES = {
    "Sales Invoice", "Purchase Invoice", "Payment Entry", "Salary Slip",
    "Employee", "Leave Application", "Attendance", "Customer", "Supplier",
}


def check_company(company):
    # Only global restrictions gate the page; scoped ones are applied by get_list in each section
    perms = get_user_permissions().get("Company", [])
    if not any(not p.get("applicable_for") for p in perms):
        return
    allowed = {p.get("doc") for p in perms if p.get("applicable_for") in (None, "", *DASHBOARD_DOCTYPES)}
    if company not in allowed:
        frappe.throw(_("You are not permitted to view analytics for {0}.").format(company), frappe.PermissionError)


@frappe.whitelist()
def get_dashboard(company: str | None = None, fiscal_year: str | None = None):
    if not frappe.get_doc("Page", PAGE).is_permitted():
        frappe.throw(_("You are not permitted to view analytics."), frappe.PermissionError)
    company = company or frappe.defaults.get_user_default("Company")
    fiscal_year = fiscal_year or current_fiscal_year()
    if not company or not fiscal_year:
        return {"company": company, "fiscal_year": fiscal_year, "sections": []}
    check_company(company)
    dates = frappe.db.get_value("Fiscal Year", fiscal_year, ["year_start_date", "year_end_date"])
    if not dates:
        frappe.throw(_("Fiscal Year {0} not found.").format(fiscal_year))
    start, end = dates
    previous = previous_period(getdate(start), getdate(end))
    period = Period(company, start, end, previous)
    sections = [build(period) for build in (sales, cbms, purchases, vat_tds, payroll, compliance)]
    return {
        "company": company,
        "fiscal_year": fiscal_year,
        "currency": frappe.get_cached_value("Company", company, "default_currency"),
        "comparison": {"start": str(previous[0]), "end": str(previous[1])} if previous else None,
        "sections": [s for s in sections if s and s["widgets"]],
    }
