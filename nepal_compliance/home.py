import frappe
from frappe import _
from frappe.utils import add_days, add_years, date_diff, getdate, nowdate

from nepal_compliance import __version__
from nepal_compliance.analytics import (
    BS_MONTHS, PAYROLL_ROLES, Period, analytics_allowed, card, cbms, chart, check_company, claimable, current_fiscal_year, in_base, monthly,
    payroll, readable, records, report, sales, total,
)
from nepal_compliance.cbms_api import sends_to_cbms
from nepal_compliance.nepali_date_utils.nepali_date import ad_to_bs, bs_to_ad, days_in_bs_month

BLOCK = "Nepal Compliance Home"
# IRD wants the VAT return within 25 days of the month's end
VAT_DUE_DAY = 25


def month_start(year, month):
    return bs_to_ad(year, month, 1)


def previous_month(year, month):
    return (year, month - 1) if month > 1 else (year - 1, 12)


@frappe.whitelist()
def get_home(company: str | None = None):
    company = company or frappe.defaults.get_user_default("Company")
    fiscal_year = current_fiscal_year()
    if not company or not fiscal_year:
        return {"company": company, "empty": True}
    check_company(company)
    start, end = frappe.db.get_value("Fiscal Year", fiscal_year, ["year_start_date", "year_end_date"])
    p = Period(company, start, end)
    today = getdate(nowdate())
    bs = ad_to_bs(today)
    this_start = month_start(bs["year"], bs["month"])
    last_year, last_month = previous_month(bs["year"], bs["month"])
    last_start = month_start(last_year, last_month)
    last_end = add_days(this_start, -1)
    # the same days of last month, so a month in progress isn't compared with a full one
    same_days = min(bs["day"], days_in_bs_month(last_year, last_month))
    current = p.month_of(today) or 0

    data = {
        "company": company,
        "currency": frappe.get_cached_value("Company", company, "default_currency"),
        "month": _(BS_MONTHS[bs["month"] - 1]),
        "last_month": _(BS_MONTHS[last_month - 1]),
        "compare": f"{_(BS_MONTHS[last_month - 1])} 1–{same_days}",
        "fiscal_year": "/".join(str(ad_to_bs(d)["year"])[-2:] for d in (p.start, p.end)),
        "labels": p.labels[: current + 1],
        "cards": [],
        "charts": [],
    }
    this_month = ["posting_date", "between", [this_start, today]]
    last_days = ["posting_date", "between", [last_start, add_days(last_start, same_days - 1)]]

    sales_ok, purchase_ok = readable("Sales Invoice"), readable("Purchase Invoice")
    base = [["company", "=", company], ["docstatus", "=", 1]]
    last_full = ["posting_date", "between", [last_start, last_end]]
    claim = claimable(company) if purchase_ok else []
    series = {}
    if sales_ok:
        series["sold"], series["output"] = monthly(p, "Sales Invoice", ["sum(base_net_total)", in_base("vat_amount")], base + [p.between()])
    if purchase_ok:
        series["bought"] = monthly(p, "Purchase Invoice", ["sum(base_net_total)"], base + [p.between()])[0]
        series["inputs"] = monthly(p, "Purchase Invoice", [in_base("vat_amount")], base + claim + [p.between()])[0]
    for label, doctype, expr, key, extra in (
        (_("Sales"), "Sales Invoice", "sum(base_net_total)", "sold", []),
        (_("Output VAT"), "Sales Invoice", in_base("vat_amount"), "output", []),
        (_("Input VAT"), "Purchase Invoice", in_base("vat_amount"), "inputs", claim),
    ):
        if key not in series:
            continue
        data["cards"].append({
            **card(label, total(doctype, expr, base + extra + [this_month]), previous=total(doctype, expr, base + extra + [last_days]),
                   trend=series[key][:current]),
            "period": data["month"],
            "link": records(doctype, base + (claimable(company, for_link=True) if extra else []) + [this_month]),
        })
    if sales_ok and purchase_ok:
        out_last = total("Sales Invoice", in_base("vat_amount"), base + [last_full])
        in_last = total("Purchase Invoice", in_base("vat_amount"), base + claim + [last_full])
        due = bs_to_ad(bs["year"], bs["month"], VAT_DUE_DAY)
        data["vat_return"] = {
            "month": data["last_month"],
            "due": f"{data['month']} {VAT_DUE_DAY}",
            "days_left": date_diff(due, today),
            "output": out_last,
            "input": in_last,
            "net": out_last - in_last,
            "link": report("Vat Return Report", {"company": company, "from_nepali_date": last_start, "to_nepali_date": last_end}),
        }
    datasets = [{"name": name, "values": series[key][: current + 1]} for name, key in ((_("Sales"), "sold"), (_("Purchases"), "bought")) if key in series]
    if datasets:
        data["charts"] = [chart(_("Sales and Purchases by Month"), "bar", data["labels"], datasets)]
    elif PAYROLL_ROLES & set(frappe.get_roles()):
        # salaries are run after the month ends, so in the year's first month the last full one is in the previous year
        pay, upto = (p, current) if current else (previous_year(p), None)
        if section := payroll(pay):
            data.update(payroll_home(section, upto or len(pay.labels), data["last_month"]))

    # the fiscal-year exceptions belong to the Analytics page, so they follow its access
    data["attention"] = attention(p) if analytics_allowed() else {"flags": [], "sync": None}
    return data


def previous_year(p):
    dates = frappe.db.get_value("Fiscal Year", {"year_end_date": add_days(p.start, -1)}, ["year_start_date", "year_end_date"])
    return Period(p.company, *(dates or (add_years(p.start, -1), add_days(p.start, -1))))


def payroll_home(section, current, last_month):
    # salaries are run after the month ends, so the last full month is the one to show
    cards, charts = [], []
    for w in section["widgets"]:
        if w["type"] == "card" and w.get("trend") and current:
            cards.append({**w, "value": w["trend"][current - 1], "previous": None, "trend": w["trend"][:current],
                          "period": last_month})
        elif w["type"] == "chart" and w["kind"] in ("bar", "line") and len(w["labels"]) >= current >= 1 and w["labels"][0][-4:].isdigit():
            charts.append({**w, "labels": w["labels"][:current],
                           "datasets": [{**d, "values": d["values"][:current]} for d in w["datasets"]]})
    return {"cards": cards[:4], "charts": charts[:2]}


def attention(p):
    flags, sync = [], None
    for section in (sales(p), cbms(p)):
        if not section:
            continue
        for w in section["widgets"]:
            if w["type"] == "card" and w.get("indicator") in ("red", "orange") and w.get("value"):
                flags.append({**w, "section": section["title"]})
    configured = readable("Sales Invoice") and sends_to_cbms(p.company)
    if configured:
        base = [["company", "=", p.company], ["docstatus", "=", 1], p.between()]
        counts = {s: total("Sales Invoice", "count(name)", base + [["cbms_status", "=", s]]) for s in ("Success", "Failed")}
        sync = {
            "synced": counts["Success"],
            "failed": counts["Failed"],
            "not_sent": total("Sales Invoice", "count(name)", base) - counts["Success"] - counts["Failed"],
        }
    return {"flags": flags, "sync": sync}


def ensure_home_block():
    # the block only loads the page script, so code changes ship with the app, not this record
    values = {
        "html": '<div class="nc-home"></div>',
        "script": (
            "const mount = () => nepal_compliance.home.mount(root_element);\n"
            "if (window.nepal_compliance?.home?.mount) mount();\n"
            "else document.head.appendChild(Object.assign(document.createElement('script'), "
            f"{{ src: '/assets/nepal_compliance/js/nc_home.js?v={__version__}', onload: mount }}));"
        ),
        "style": "",
        "private": 0,
    }
    if not frappe.db.exists("Custom HTML Block", BLOCK):
        frappe.get_doc({"doctype": "Custom HTML Block", **values}).insert(set_name=BLOCK, ignore_permissions=True)
        return
    doc = frappe.get_doc("Custom HTML Block", BLOCK)
    if any(doc.get(k) != v for k, v in values.items()):
        doc.update(values)
        doc.save(ignore_permissions=True)
