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
    """Delete the register exports older versions left in /files/, where anyone could open them."""
    for name in FILES:
        path = frappe.get_site_path("public", "files", name)
        # a File record means someone uploaded it themselves
        if os.path.exists(path) and not frappe.db.exists("File", {"file_url": f"/files/{name}"}):
            os.remove(path)
