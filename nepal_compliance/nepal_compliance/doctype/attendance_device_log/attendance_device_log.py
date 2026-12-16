import frappe
from frappe.model.document import Document

from nepal_compliance.biometric_attendance import is_enabled, update_shift_checkpoints


class AttendanceDeviceLog(Document):
    def after_delete(self):
        # a deleted Failed punch no longer holds its shifts back
        if self.status == "Failed" and self.employee and is_enabled():
            update_shift_checkpoints(self.device)


def on_doctype_update():
    frappe.db.add_unique(
        "Attendance Device Log",
        ["device", "device_user_id", "punch_time"],
        constraint_name="unique_device_punch",
    )
