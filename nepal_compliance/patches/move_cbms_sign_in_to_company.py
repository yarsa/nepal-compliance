import re

import frappe
from frappe.utils.password import get_decrypted_password, remove_encrypted_password, set_encrypted_password

SETTINGS = "CBMS Settings"


def execute():
    """Move the single IRD sign-in to the company it belongs to; a blank company makes an admin choose."""
    old = frappe.db.get_singles_dict(SETTINGS)
    user_name, pan = (old.get("user_name") or "").strip(), (old.get("panvat_no") or "").strip()
    if (user_name or pan) and not frappe.db.exists("CBMS Company", {"parent": SETTINGS}):
        password = get_decrypted_password(SETTINGS, SETTINGS, "password", raise_exception=False)
        for idx, company in enumerate(owners(pan), 1):
            row = frappe.new_doc("CBMS Company")
            row.update({
                "parent": SETTINGS, "parenttype": SETTINGS, "parentfield": "companies", "idx": idx,
                "company": company, "user_name": user_name, "panvat_no": pan, "password": "*" * len(password or ""),
            })
            row.db_insert()
            if password:
                set_encrypted_password("CBMS Company", row.name, password, "password")

    frappe.db.delete("Singles", {"doctype": SETTINGS, "field": ["in", ["user_name", "password", "panvat_no"]]})
    remove_encrypted_password(SETTINGS, SETTINGS, "password")
    frappe.clear_document_cache(SETTINGS, SETTINGS)


def owners(pan):
    companies = frappe.get_all("Company", fields=["name", "tax_id"])
    # branches can share one PAN
    matching = [c.name for c in companies if pan and re.sub(r"\D", "", c.tax_id or "") == pan]
    if matching:
        return matching
    return [companies[0].name] if len(companies) == 1 else [None]
