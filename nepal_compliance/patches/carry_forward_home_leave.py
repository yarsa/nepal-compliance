import frappe
from frappe.utils import cint, flt

from nepal_compliance.custom_code.leave_type.leave_type import (
    HOME_LEAVE,
    HOME_LEAVE_DAYS,
    HOME_LEAVE_SETTINGS,
    LEAVE_ENCASHMENT,
    set_up_leave_encashment,
)

NOTE = "Nepal Compliance update: unused home leave carries forward up to 90 days and can be paid out."


def execute():
    """Let unused home leave carry forward and be paid out, on leave types the user hasn't changed."""
    set_up_leave_encashment()
    # as Basic Salary, the payout would also lower the PF, gratuity and SSF contributions
    frappe.db.set_value(
        "Leave Type", {"name": "Annual Sick Leave", "earning_component": "Basic Salary"}, "earning_component", LEAVE_ENCASHMENT
    )

    home = frappe.db.get_value(
        "Leave Type",
        HOME_LEAVE,
        ["max_leaves_allowed", "is_carry_forward", "maximum_carry_forwarded_leaves", "allow_encashment"],
        as_dict=True,
    )
    if not home:
        return
    unchanged = flt(home.max_leaves_allowed) == HOME_LEAVE_DAYS and not (
        cint(home.is_carry_forward) or flt(home.maximum_carry_forwarded_leaves) or cint(home.allow_encashment)
    )
    if unchanged:
        frappe.db.set_value("Leave Type", HOME_LEAVE, dict(HOME_LEAVE_SETTINGS))
        frappe.get_doc("Leave Type", HOME_LEAVE).add_comment("Info", NOTE)
    else:
        frappe.log_error(
            title="Annual Home Leave: check the carry-forward settings",
            message="This leave type was changed, so it was left as it is. By law, unused home leave carries forward "
            "up to 90 days and is paid out on leaving. Maximum Leave Allocation also counts carried-forward days, "
            "so set it to 0.",
        )
