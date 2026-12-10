import frappe


def execute():
    frappe.db.delete("Singles", {"doctype": "Nepal Compliance Settings", "field": "enable_nepali_date"})
