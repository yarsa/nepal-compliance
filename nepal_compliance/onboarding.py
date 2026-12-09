import frappe
from frappe import _
from frappe.desk.desktop import update_onboarding_step as frappe_update_onboarding_step
from frappe.utils import getdate, nowdate

from nepal_compliance.nepali_date_utils.nepali_date import ad_to_bs

ONBOARDING = "Nepal Compliance"


def _fiscal_year():
    today = getdate(nowdate())
    for start in frappe.get_all(
        "Fiscal Year",
        filters={"disabled": 0, "year_start_date": ["<=", today], "year_end_date": [">=", today]},
        pluck="year_start_date",
    ):
        bs = ad_to_bs(start)
        if bs["month"] == 4 and bs["day"] == 1:
            return True
    return False


def _companies():
    return frappe.get_all("Company", pluck="name")


def _company_pan():
    companies = frappe.get_all("Company", fields=["tax_id"])
    return bool(companies) and all((c.tax_id or "").strip() for c in companies)


def _vat_accounts():
    rows = frappe.get_all(
        "Nepal Compliance VAT Account",
        filters={"parent": "Nepal Compliance Settings", "sales_vat_account": ["is", "set"], "purchase_vat_account": ["is", "set"]},
        pluck="company",
    )
    companies = _companies()
    return bool(companies) and set(companies) <= set(rows)


def get_checks():
    return {
        "NC Fiscal Year": (_fiscal_year, _("Create a fiscal year that starts on Shrawan 1 and covers today.")),
        "NC Company PAN": (_company_pan, _("Add a PAN in the Tax ID of every company.")),
        "NC VAT Accounts": (_vat_accounts, _("Set the sales and purchase VAT account for every company in VAT Accounts.")),
        "NC First Sales Invoice": (
            lambda: bool(frappe.db.exists("Sales Invoice", {"docstatus": 1})),
            _("Submit a Sales Invoice."),
        ),
        "NC Salary Structure": (
            lambda: bool(frappe.db.exists("Salary Structure", {"docstatus": 1})),
            _("Submit a Salary Structure."),
        ),
    }


WATCHED = {
    "Fiscal Year": ("NC Fiscal Year",),
    "Company": ("NC Company PAN", "NC VAT Accounts"),
    "Nepal Compliance Settings": ("NC VAT Accounts",),
    "Sales Invoice": ("NC First Sales Invoice",),
    "Salary Structure": ("NC Salary Structure",),
}


def _is_done(step):
    check = get_checks().get(step)
    return bool(check and check[0]())


def sync(steps=None):
    if not frappe.db.exists("Module Onboarding", ONBOARDING):
        return
    pending = frappe.get_all(
        "Onboarding Step",
        filters={"name": ["in", list(steps or get_checks())], "is_complete": 0},
        pluck="name",
    )
    for step in pending:
        if _is_done(step):
            frappe.db.set_value("Onboarding Step", step, "is_complete", 1)


RETIRED = (
    "NC Customer PAN",
    "NC Print Format",
    "NC CBMS",
    "NC Sales Register IRD",
    "NC Holiday List",
    "NC Employee",
    "NC Payroll Entry",
)


def remove_retired_steps():
    frappe.db.delete("Onboarding Step Map", {"parent": ONBOARDING, "step": ["in", RETIRED]})
    in_use = set(frappe.get_all("Onboarding Step Map", filters={"step": ["in", RETIRED]}, pluck="step"))
    for step in frappe.get_all("Onboarding Step", filters={"name": ["in", RETIRED]}, pluck="name"):
        if step not in in_use:
            frappe.delete_doc("Onboarding Step", step, ignore_permissions=True, force=True)


def sync_all():
    try:
        remove_retired_steps()
        sync()
    except Exception:
        frappe.log_error(title="Nepal Compliance onboarding sync failed")


def on_change(doc, method=None):
    steps = WATCHED.get(doc.doctype)
    if not steps or frappe.flags.in_install or frappe.flags.in_migrate:
        return
    if frappe.db.get_value("Module Onboarding", ONBOARDING, "is_complete", cache=True):
        return
    try:
        sync(steps)
    except Exception:
        frappe.log_error(title="Nepal Compliance onboarding sync failed")


def _steps():
    return frappe.get_all(
        "Onboarding Step",
        filters={"name": ["in", frappe.get_all("Onboarding Step Map", filters={"parent": ONBOARDING}, pluck="step")]},
        fields=["name", "is_complete", "is_skipped"],
    )


@frappe.whitelist()
def get_step_status():
    try:
        sync()
    except Exception:
        frappe.log_error(title="Nepal Compliance onboarding sync failed")
    return {s.name: {"is_complete": s.is_complete, "is_skipped": s.is_skipped} for s in _steps()}


def _refusal(name, field):
    checks = get_checks()
    if field == "is_complete" and name in checks and not _is_done(name):
        return checks[name][1]
    return None


@frappe.whitelist()
def update_onboarding_step(name: str | int, field: str, value: int | str):
    message = _refusal(name, field) if int(value or 0) else None
    if message:
        # Go to Page marks the step on click, before the user has done anything
        if field == "is_complete" and frappe.db.get_value("Onboarding Step", name, "action") == "Go to Page":
            frappe.msgprint(message, alert=True)
            return {"accepted": False}
        frappe.throw(message, title=_("Not done yet"))
    frappe_update_onboarding_step(name, field, value)
    return {"accepted": True}
