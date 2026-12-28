import os

import frappe

FILES = (
    "IRD_Sales_Register.xlsx",
    "IRD_Sales_Return_Register.xlsx",
    "IRD_Purchase_Register.xlsx",
    "IRD_Prior_FY_Purchase_Register.xlsx",
    "IRD_Purchase_Return_Register.xlsx",
)


def execute():
    """Clear the register exports older versions left in /files/, where anyone could open them."""
    for name in FILES:
        path = frappe.get_site_path("public", "files", name)
        if not os.path.exists(path):
            continue
        uploads = frappe.get_all("File", {"file_url": f"/files/{name}"}, pluck="name")
        if not uploads:
            os.remove(path)
            continue
        # an export may have overwritten this upload, so keep the file but make it private
        try:
            file = frappe.get_doc("File", uploads[0])
            file.is_private = 1
            file.save(ignore_permissions=True)
        except Exception:
            # never left public, even if the File record can't follow it
            moved = f"{frappe.generate_hash(length=8)}_{name}"
            if os.path.exists(path):
                os.replace(path, frappe.get_site_path("private", "files", moved))
            frappe.log_error("IRD register file needs review", f"/files/{name} was moved to private/files/{moved}")
