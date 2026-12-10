import frappe


def execute():
    # sites that had Nepali dates switched off keep AD on screen
    if frappe.db.get_single_value("Nepal Compliance Settings", "enable_nepali_date") == 0:
        frappe.db.set_single_value("Nepal Compliance Settings", "default_date_display", "AD Only")
        frappe.cache.delete_key("bootinfo")
