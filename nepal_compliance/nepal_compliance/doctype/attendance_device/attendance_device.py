import ipaddress

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from nepal_compliance.biometric_attendance import is_enabled, update_checkpoints


class AttendanceDevice(Document):
    def validate(self):
        self.ip = (self.ip or "").strip()
        if not is_office_address(self.ip):
            frappe.throw(_("IP must be the device's private address on the office network, e.g. 192.168.1.201."))
        if not 0 < cint(self.port) < 65536:
            frappe.throw(_("Port must be between 1 and 65535."))
        if self.comm_key and not str(self.get_password("comm_key", raise_exception=False) or "").isdigit():
            frappe.throw(_("Comm Key must be a number."))
        if not str(self.device_id or "").isdigit():
            frappe.throw(_("Device ID must be the number set on the device, e.g. 1."))
        seen = set()
        for row in self.shift_types:
            if row.shift_type in seen:
                frappe.throw(_("Row {0}: Shift Type {1} is listed twice.").format(row.idx, row.shift_type))
            seen.add(row.shift_type)
        if not self.is_new() and self.has_value_changed("serial_number") and not self.serial_number:
            # a replacement device may hold older punches, so the sync tool reads it from the start date again
            self.last_punch = None
            # pauses the device's shifts until the replacement is read, so nobody is marked Absent early
            self.last_sync = None

    def on_update(self):
        if not is_enabled():
            return
        shift_types = {row.shift_type for row in self.shift_types}
        before = self.get_doc_before_save()
        if before:
            shift_types |= {row.shift_type for row in before.shift_types}
        update_checkpoints(shift_types)

    def after_delete(self):
        if is_enabled():
            update_checkpoints({row.shift_type for row in self.shift_types})

    def before_rename(self, old, new, merge=False):
        if merge:
            frappe.throw(_("Attendance Devices can't be merged."))
        if not str(new).isdigit():
            frappe.throw(_("Device ID must be the number set on the device, e.g. 1."))

    def after_rename(self, old, new, merge=False):
        self.db_set("device_id", new, update_modified=False)


def is_office_address(ip):
    # the sync tool connects from inside the office, so only private device addresses are allowed
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    # pyzk only connects over IPv4
    return address.version == 4 and address.is_private and not (
        address.is_loopback or address.is_link_local or address.is_unspecified or address.is_multicast or address.is_reserved
    )
