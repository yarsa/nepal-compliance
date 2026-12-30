import erpnext
import frappe
from frappe import _
from frappe.utils import flt, fmt_money, getdate

from nepal_compliance.policy_documents import MINIMUM_WAGE

SETTINGS = "Nepal Compliance Settings"
# Nepal Gazette, Part 5, Volume 75, No. 20 (2082/04/05)
DEFAULTS = {
    "minimum_wage_from": "2025-07-17",
    "minimum_basic_salary": 12170,
    "minimum_dearness_allowance": 7380,
}


def set_default_minimum_wage():
    if frappe.db.get_singles_dict(SETTINGS).get("minimum_basic_salary") is None:
        frappe.db.set_single_value(SETTINGS, DEFAULTS)


def get_minimum_wage(employee, on_date=None, currency=None):
    """Return the legal monthly minimum (basic, total) for an employee, or (0, 0) when none applies."""
    settings = frappe.get_cached_doc(SETTINGS)
    basic = flt(settings.minimum_basic_salary)
    currency = currency or employee.salary_currency or erpnext.get_company_currency(employee.company)
    if (
        not basic
        or currency != "NPR"
        or employee.employment_type == "Part-time"
        or (settings.minimum_wage_from and getdate(on_date) < getdate(settings.minimum_wage_from))
    ):
        return 0, 0
    return basic, basic + flt(settings.minimum_dearness_allowance)


def get_minimum_basic(employee, on_date=None, currency=None):
    """Return the lowest basic salary allowed, or 0 when the whole salary is under the minimum wage."""
    basic, total = get_minimum_wage(employee, on_date, currency)
    return basic if get_salary(employee) >= total else 0


def get_salary(employee):
    return flt(employee.get("revised_salary")) or flt(employee.get("ctc"))


def is_below_minimum(employee, on_date=None):
    return 0 < get_salary(employee) < get_minimum_wage(employee, on_date)[1]


def inform_on_employee(doc, method=None):
    if doc.status != "Active" or not (
        doc.is_new() or any(doc.has_value_changed(f) for f in ("revised_salary", "ctc", "employment_type"))
    ):
        return
    if is_below_minimum(doc):
        show_message(_("The minimum wage is {0} a month."), get_minimum_wage(doc)[1])


def inform_on_payroll_entry(doc):
    names = [row.employee for row in doc.employees]
    if not names or not frappe.has_permission("Employee"):
        return
    employees = frappe.get_list(
        "Employee",
        filters={"name": ["in", names]},
        fields=["name", "employee_name", "company", "employment_type", "salary_currency", "revised_salary", "ctc"],
        limit_page_length=0,
    )
    employees_below = [e for e in employees if is_below_minimum(e, doc.end_date)]
    if employees_below:
        rows = "".join(
            f"<li>{frappe.utils.escape_html(e.employee_name)} ({e.name}): {money(get_salary(e))}</li>" for e in employees_below
        )
        show_message(
            _("The minimum wage is {0} a month. Please review:"),
            get_minimum_wage(employees_below[0], doc.end_date)[1],
            f"<ul>{rows}</ul>",
        )


def show_message(message, minimum, details=""):
    link = f'<p><a href="/policies" data-policy-notice="{MINIMUM_WAGE}">{_("View notice")}</a></p>'
    frappe.msgprint(message.format(frappe.bold(money(minimum))) + details + link, title=_("Minimum Wage"), indicator="blue")


def money(amount):
    return fmt_money(amount, currency="NPR")
