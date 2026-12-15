import frappe


def execute():
    if not frappe.db.get_single_value("Nepal Compliance Settings", "amount_in_words_language"):
        frappe.db.set_single_value("Nepal Compliance Settings", "amount_in_words_language", "English")
