import frappe
from frappe.utils import cint

from nepal_compliance.custom_field import create_custom_fields


def execute():
    """Ask for a medical certificate after 3 sick days in a row instead of blocking the leave."""
    create_custom_fields(quiet=True)
    leave_type = frappe.db.get_value(
        "Leave Type", "Annual Sick Leave", ["name", "max_continuous_days_allowed", "applicable_after"], as_dict=True
    )
    if not leave_type:
        return
    values = {"medical_certificate_required_after": 3}
    # only the values this app set, not ones the user chose
    if cint(leave_type.max_continuous_days_allowed) == 3:
        values["max_continuous_days_allowed"] = 0
    if cint(leave_type.applicable_after) == 20:
        values["applicable_after"] = 0
    frappe.db.set_value("Leave Type", leave_type.name, values)
