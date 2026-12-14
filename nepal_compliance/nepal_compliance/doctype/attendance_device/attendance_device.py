import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


class AttendanceDevice(Document):
    def validate(self):
        self.host = (self.host or "").strip()
        if not self.host or any(c in self.host for c in " /:"):
            frappe.throw(_("IP Address must be the device's address only, e.g. 192.168.1.201."))
        if not 0 < cint(self.port) < 65536:
            frappe.throw(_("Port must be between 1 and 65535."))
        if self.comm_password and not str(self.get_password("comm_password", raise_exception=False) or "").isdigit():
            frappe.throw(_("Communication Password must be a number."))
        if not str(self.device_id or "").isdigit():
            frappe.throw(_("Device ID must be the number set on the device, e.g. 1."))
        seen = set()
        for row in self.shift_types:
            if row.shift_type in seen:
                frappe.throw(_("Row {0}: Shift Type {1} is listed twice.").format(row.idx, row.shift_type))
            seen.add(row.shift_type)

    def before_rename(self, old, new, merge=False):
        if merge:
            frappe.throw(_("Attendance Devices can't be merged."))
        if not str(new).isdigit():
            frappe.throw(_("Device ID must be the number set on the device, e.g. 1."))

    def after_rename(self, old, new, merge=False):
        self.db_set("device_id", new, update_modified=False)
