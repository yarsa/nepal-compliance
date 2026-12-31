import frappe
from frappe import _
from frappe.utils import flt, fmt_money
from hrms.hr.doctype.leave_encashment.leave_encashment import LeaveEncashment
from hrms.payroll.doctype.salary_structure.salary_structure import _make_salary_slip

DAYS_IN_MONTH = 30


class CustomLeaveEncashment(LeaveEncashment):
    def set_encashment_amount(self):
        super().set_encashment_amount()
        if self.encashment_amount or not self.encashment_days:
            return
        # no daily rate is set on the salary structure or its assignment
        basic = get_monthly_basic(self.employee, self._salary_structure, self.encashment_date)
        self.encashment_amount = flt(basic / DAYS_IN_MONTH * self.encashment_days, self.precision("encashment_amount"))
        if basic:
            frappe.msgprint(
                _("Daily rate: basic salary {0} ÷ {1}.").format(fmt_money(basic, currency=self.currency), DAYS_IN_MONTH),
                alert=True,
                indicator="blue",
            )


def get_monthly_basic(employee, salary_structure, on_date):
    """Return the full monthly basic salary, without unpaid days, or 0 when it can't be told."""
    if frappe.get_cached_value("Salary Structure", salary_structure, "payroll_frequency") != "Monthly":
        return 0

    muted = frappe.flags.mute_messages
    frappe.flags.mute_messages = True
    try:
        slip = frappe.new_doc("Salary Slip")
        slip.flags.assignment_date = on_date
        slip = _make_salary_slip(
            salary_structure, slip, employee=employee, posting_date=on_date, for_preview=1, ignore_permissions=True
        )
    finally:
        frappe.flags.mute_messages = muted
    for row in slip.earnings:
        if row.salary_component == "Basic Salary" and not row.additional_salary:
            return flt(row.default_amount)
    return 0
