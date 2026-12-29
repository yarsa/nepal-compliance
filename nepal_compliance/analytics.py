from datetime import timedelta

import frappe
from frappe import _
from frappe.core.doctype.user_permission.user_permission import get_user_permissions
from frappe.utils import add_days, add_years, cint, date_diff, flt, fmt_money, get_datetime, getdate, nowdate

from nepal_compliance.cbms_api import sends_to_cbms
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
        self.labels, self._months, self._days, self.invoices = [], {}, {}, {}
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
        # full months only: a running month is partial, a closed year keeps every month
        today = getdate(nowdate())
        if today < self.start:
            return None
        return series if today > self.end else series[: self.month_of(today)]

    def month_of(self, day):
        return self._days.get(getdate(day))

    def between(self, field="posting_date"):
        return [field, "between", [self.start, self.end]]


def card(label, value, fmt="Currency", indicator=None, previous=None, better=None, note=None, trend=None, link=None):
    # value None means there's nothing to measure, not zero
    value = None if value is None else flt(value)
    previous = None if previous is None else flt(previous)
    return {"type": "card", "label": label, "value": value, "format": fmt, "indicator": indicator,
            "previous": previous, "better": better, "note": note if indicator else None, "trend": trend,
            "link": link if indicator else None}


def records(doctype, filters):
    # list view route options, so a flagged figure opens the records behind it
    return {"doctype": doctype, "filters": {f[0]: f[2] if f[1] == "=" else [f[1], f[2]] for f in filters}}


def report(name, filters):
    if not frappe.db.exists("Report", name) or not frappe.get_doc("Report", name).is_permitted():
        return None
    return {"report": name, "filters": filters}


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


def claimable(company, for_link=False):
    # bills ticked "Exclude from IRD Register", and their returns, claim no input VAT; the customs bill does
    if not frappe.db.has_column("Purchase Invoice", "exclude_from_ird_register"):
        return []
    # totals need every excluded bill; a link goes to the browser, so it names only bills the user can read
    excluded = (frappe.get_list if for_link else frappe.get_all)(
        "Purchase Invoice", filters={"company": company, "exclude_from_ird_register": 1}, pluck="name", limit=0
    )
    return [["exclude_from_ird_register", "=", 0]] + ([["return_against", "not in", excluded]] if excluded else [])


def count(doctype, filters):
    return total(doctype, "count(name)", filters)


def total(doctype, expr, filters):
    rows = frappe.get_list(doctype, filters=filters, fields=[f"{expr} as value"], limit=1)
    return flt(rows[0].value) if rows else 0


def earlier(p, doctype, expr, filters, field="posting_date"):
    if not p.previous:
        return None
    return total(doctype, expr, [[field, "between", list(p.previous)] if f[:2] == [field, "between"] else f for f in filters])


def monthly(period, doctype, exprs, filters, date_field="posting_date"):
    fields = [f"{date_field} as day"] + [f"{expr} as v{i}" for i, expr in enumerate(exprs)]
    series = [[0.0] * len(period.labels) for _ in exprs]
    for row in frappe.get_list(doctype, filters=filters, fields=fields, group_by=date_field, limit=0):
        month = period.month_of(row.day)
        if month is None:
            continue
        for i in range(len(exprs)):
            series[i][month] += flt(row.get(f"v{i}"))
    return series


def grouped(doctype, field, expr, filters, limit=10):
    rows = frappe.get_list(
        doctype, filters=filters, fields=[f"{field} as label", f"{expr} as value"],
        group_by=field, order_by="value desc", limit=limit,
    )
    return [r.label or _("Not Set") for r in rows], [flt(r.value) for r in rows]


def daily(doctype, filters, date_field="posting_date"):
    rows = frappe.get_list(doctype, filters=filters, fields=[f"{date_field} as day", "count(name) as value"], group_by=date_field, limit=0)
    return {str(r.day): cint(r.value) for r in rows}


def invoices(p, previous=False):
    # one pass over the period's sales invoices, shared by every sales and VAT figure
    if previous and not p.previous:
        return None
    start, end = p.previous if previous else (p.start, p.end)
    if previous not in p.invoices:
        p.invoices[previous] = frappe.get_list(
            "Sales Invoice",
            filters=[["company", "=", p.company], ["docstatus", "in", [1, 2]], ["posting_date", "between", [start, end]]],
            fields=["posting_date as day", "docstatus", "is_return", "ird_party_country as country",
                    "ifnull(tax_id, '') = '' as no_pan", "count(name) as count", "sum(base_net_total) as net",
                    *(f"{in_base(f)} as {f}" for f in ("vat_amount", "taxable_amount", "non_taxable_amount", "excise_amount"))],
            group_by="posting_date, docstatus, is_return, country, no_pan", limit=0,
        )
    return p.invoices[previous]


def posted(rows, **match):
    return [r for r in rows if r.docstatus == 1 and all(r[k] == v for k, v in match.items())]


def add(rows, field):
    return sum(flt(r[field]) for r in rows)


def add_before(rows, field, **match):
    return None if rows is None else add(posted(rows, **match), field)


def by_month(p, rows, field):
    series = [0.0] * len(p.labels)
    for r in rows:
        month = p.month_of(r.day)
        if month is not None:
            series[month] += flt(r[field])
    return series


def sales(p):
    if not readable("Sales Invoice"):
        return None
    base = [["company", "=", p.company], ["docstatus", "=", 1], p.between()]
    sales_only = base + [["is_return", "=", 0]]
    rows, before = invoices(p), invoices(p, previous=True)
    sold = posted(rows, is_return=0)
    net = add(posted(rows), "net")
    count = add(sold, "count")
    returns = add(posted(rows, is_return=1), "net")
    no_pan_filters = sales_only + [["tax_id", "is", "not set"]]
    no_pan = add(posted(rows, is_return=0, no_pan=1), "count")
    cancelled_filters = [["company", "=", p.company], ["docstatus", "=", 2], p.between()]
    cancelled = add([r for r in rows if r.docstatus == 2], "count")
    net_series, vat_series = by_month(p, posted(rows), "net"), by_month(p, posted(rows), "vat_amount")
    split = [add(posted(rows), f) for f in ("taxable_amount", "non_taxable_amount", "excise_amount")]
    customers = grouped("Sales Invoice", "customer_name", "sum(base_net_total)", base)
    by_country = {}
    for r in sold:
        by_country[r.country or _("Not Set")] = by_country.get(r.country or _("Not Set"), 0) + flt(r.net)
    countries = sorted(by_country.items(), key=lambda c: c[1], reverse=True)[:10]
    days = {}
    for r in sold:
        days[str(r.day)] = days.get(str(r.day), 0) + cint(r.count)
    return {
        "title": _("Sales"),
        "widgets": [
            card(_("Net Sales"), net, better="up", previous=add_before(before, "net"),
                 trend=p.so_far(net_series)),
            card(_("Output VAT"), sum(vat_series),
                 previous=add_before(before, "vat_amount"), trend=p.so_far(vat_series)),
            card(_("Invoices"), count, "Int", better="up", previous=add_before(before, "count", is_return=0)),
            card(_("Average Invoice"), net / count if count else None),
            card(_("Returns"), abs(returns), indicator="orange" if returns else None, note=_("Review"),
                 link=records("Sales Invoice", base + [["is_return", "=", 1]])),
            card(_("Cancelled Invoices"), cancelled, "Int", indicator="red" if cancelled else None, note=_("Review"),
                 link=records("Sales Invoice", cancelled_filters)),
            card(_("Invoices Without Buyer PAN"), no_pan, "Int", indicator="orange" if no_pan else None, note=_("Review"),
                 link=records("Sales Invoice", no_pan_filters)),
            chart(_("Sales and Output VAT by Month"), "bar", p.labels,
                  [{"name": _("Net Sales"), "values": net_series}, {"name": _("Output VAT"), "values": vat_series}], 12),
            chart(_("Top Customers"), "ranking", customers[0], [{"name": _("Net Sales"), "values": customers[1]}]),
            chart(_("Taxable vs Non-Taxable"), "donut", [_("Taxable"), _("Non-Taxable"), _("Excise")],
                  [{"name": _("Amount"), "values": split}]),
            chart(_("Sales by Country"), "percentage", [c[0] for c in countries],
                  [{"name": _("Net Sales"), "values": [c[1] for c in countries]}], 12),
            heatmap(_("Invoices per Day"), days, p),
        ],
    }


def cbms(p):
    if not readable("Sales Invoice") or not sends_to_cbms(p.company):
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
            card(_("Failed"), failed, "Int", indicator="red" if failed else None, note=_("Resend"),
                 link=records("Sales Invoice", base + [["cbms_status", "=", "Failed"]])),
            card(_("Not Sent"), pending, "Int", indicator="orange" if pending else None, note=_("Pending"),
                 link=records("Sales Invoice", base + [["cbms_status", "not in", ["Success", "Failed"]]])),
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
    net_series = monthly(p, "Purchase Invoice", ["sum(base_net_total)"], base)[0]
    claimed = base + claimable(p.company)
    vat_series = monthly(p, "Purchase Invoice", [in_base("vat_amount")], claimed)[0]
    split = [total("Purchase Invoice", in_base(f), base) for f in ("taxable_amount", "non_taxable_amount", "excise_amount")]
    suppliers = grouped("Purchase Invoice", "supplier_name", "sum(base_net_total)", base)
    return {
        "title": _("Purchases"),
        "widgets": [
            card(_("Net Purchases"), total("Purchase Invoice", "sum(base_net_total)", base),
                 previous=earlier(p, "Purchase Invoice", "sum(base_net_total)", base), trend=p.so_far(net_series)),
            card(_("Input VAT"), total("Purchase Invoice", in_base("vat_amount"), claimed),
                 previous=earlier(p, "Purchase Invoice", in_base("vat_amount"), claimed), trend=p.so_far(vat_series)),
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
    output = by_month(p, posted(invoices(p)), "vat_amount")
    inputs = monthly(p, "Purchase Invoice", [in_base("vat_amount")], base + claimable(p.company))[0]
    net = [o - i for o, i in zip(output, inputs)]
    tds = total(
        "Purchase Invoice", "sum(`tabPurchase Taxes and Charges`.base_tax_amount)",
        base + [["Purchase Taxes and Charges", "is_tax_withholding_account", "=", 1]],
    )
    output_before = add_before(invoices(p, previous=True), "vat_amount")
    input_before = earlier(p, "Purchase Invoice", in_base("vat_amount"), base + claimable(p.company))
    net_before = None if output_before is None else output_before - input_before
    widgets = [
        card(_("Output VAT"), sum(output), previous=output_before, trend=p.so_far(output)),
        card(_("Input VAT"), sum(inputs), previous=input_before, trend=p.so_far(inputs)),
        card(_("Net VAT Payable"), sum(net), indicator="red" if sum(net) > 0 else "green" if sum(net) < 0 else None,
             note=_("Due") if sum(net) > 0 else _("Credit"), previous=net_before, better="down", trend=p.so_far(net),
             link=report("Vat Return Report", {"company": p.company, "from_nepali_date": p.start, "to_nepali_date": p.end})),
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

    def components(names):
        return [["Salary Detail", "salary_component", "in", names]]

    detail = "sum(`tabSalary Detail`.amount)"
    gross, net_pay = monthly(p, "Salary Slip", ["sum(base_gross_pay)", "sum(base_net_pay)"], base, "start_date")
    tax = monthly(p, "Salary Slip", [detail], base + components(INCOME_TAX), "start_date")[0]
    ssf = monthly(p, "Salary Slip", [detail], base + components(SSF), "start_date")[0]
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
        # versions are never edited, so modified is the creation time and, unlike creation, it is indexed
        changes = [["modified", "between", [get_datetime(p.start), get_datetime(add_days(p.end, 1))]]]
        series = monthly(p, "Version", ["count(name)"], changes, "date(modified)")[0]
        widgets.append(chart(_("Audit Log Changes by Month"), "bar", p.labels, [{"name": _("Changes"), "values": series}], 12, "Int"))
    return {"title": _("Compliance"), "widgets": widgets}


def tax_this_month(doctype, filters=None):
    filters = frappe.parse_json(filters or {})
    company = (filters.get("company") if isinstance(filters, dict) else None) or frappe.defaults.get_user_default("Company")
    today = getdate(nowdate())
    value = total(doctype, in_base("vat_amount"), [
        ["company", "=", company], ["docstatus", "=", 1],
        ["posting_date", "between", [add_days(today, 1 - ad_to_bs(today)["day"]), today]],
    ] + (claimable(company) if doctype == "Purchase Invoice" else [])) if frappe.has_permission(doctype, "read") else 0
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
    prev_end = min(prev_end, add_days(prev_start, date_diff(min(today, getdate(end)), start)))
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


def analytics_allowed():
    return frappe.get_doc("Page", PAGE).is_permitted()


@frappe.whitelist()
def get_dashboard(company: str | None = None, fiscal_year: str | None = None):
    if not analytics_allowed():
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
    running = period.month_of(nowdate())
    return {
        "company": company,
        "fiscal_year": fiscal_year,
        "currency": frappe.get_cached_value("Company", company, "default_currency"),
        "comparison": {"start": str(previous[0]), "end": str(previous[1])} if previous else None,
        "sections": [s for s in sections if s and s["widgets"]],
        # monthly charts run up to the current month; a closed or future year shows every month
        "plot_months": None if running is None else running + 1,
    }
