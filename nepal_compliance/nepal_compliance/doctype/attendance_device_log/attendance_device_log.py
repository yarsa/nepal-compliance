import frappe
from frappe.model.document import Document


class AttendanceDeviceLog(Document):
    pass


def on_doctype_update():
    frappe.db.add_unique(
        "Attendance Device Log",
        ["device", "device_user_id", "punch_time"],
        constraint_name="unique_device_punch",
    )
