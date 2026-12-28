import frappe
import frappe.defaults
from frappe import _

@frappe.whitelist()
def get_audit_trail_doctypes():
    return set(frappe.get_hooks("doctype_lists"))


def readable_doctypes(allowed, selected=None):
    """The selected doctype, or all the allowed ones, that the user can read."""
    if not selected:
        return [doctype for doctype in allowed if frappe.has_permission(doctype, "read")]
    if selected not in allowed:
        frappe.throw(_("This report does not cover the selected DocType."))
    frappe.has_permission(selected, "read", throw=True)
    return [selected]
