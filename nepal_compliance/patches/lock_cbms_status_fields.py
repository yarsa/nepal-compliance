import frappe


def execute():
    """Make CBMS Status and Response read-only on existing sites; only the CBMS job sets them."""
    for fieldname in ("cbms_status", "cbms_response"):
        name = frappe.db.get_value("Custom Field", {"dt": "Sales Invoice", "fieldname": fieldname})
        if name:
            frappe.db.set_value("Custom Field", name, "read_only", 1)
    frappe.clear_cache(doctype="Sales Invoice")
