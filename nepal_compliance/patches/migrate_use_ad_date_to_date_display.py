import frappe

from nepal_compliance.custom_field import create_custom_fields


def execute():
    create_custom_fields(quiet=True)

    if not frappe.db.get_single_value("Nepal Compliance Settings", "default_date_display"):
        frappe.db.set_single_value("Nepal Compliance Settings", "default_date_display", "BS Primary")

    if not frappe.db.has_column("User", "use_ad_date") or not frappe.db.has_column("User", "date_display"):
        return

    frappe.db.sql(
        """update `tabUser` set date_display = 'AD Only'
        where use_ad_date = 1 and ifnull(date_display, '') = ''"""
    )
    frappe.db.set_value("Custom Field", {"dt": "User", "fieldname": "use_ad_date"}, "hidden", 1)
    frappe.clear_cache(doctype="User")
