import os
import shutil

import frappe

DOCTYPE = "IRD Certification"


def execute():
    """Move certification papers out of /files/, where anyone could open them."""
    urls = frappe.get_all(
        "File", {"attached_to_doctype": DOCTYPE, "file_url": ["like", "/files/%"]}, pluck="file_url", distinct=True
    )
    for url in urls:
        frappe.db.savepoint("certification_file")
        try:
            _make_private(url)
        except Exception:
            frappe.db.rollback(save_point="certification_file")
            frappe.log_error("IRD Certification file is still public", f"{url}\n\n{frappe.get_traceback()}")


def _make_private(url):
    name = os.path.basename(url)
    source = frappe.get_site_path("public", "files", name)
    if not os.path.exists(source):
        return
    if os.path.exists(frappe.get_site_path("private", "files", name)):
        name = f"{frappe.generate_hash(length=8)}_{name}"
    target = frappe.get_site_path("private", "files", name)

    # another document, such as a logo, may still need the public file
    shared = frappe.db.exists("File", {"file_url": url, "attached_to_doctype": ["not in", [DOCTYPE, ""]]})
    rows = {"file_url": url, "attached_to_doctype": DOCTYPE} if shared else {"file_url": url}
    frappe.db.set_value("File", rows, {"file_url": f"/private/files/{name}", "is_private": 1}, update_modified=False)
    if shared:
        shutil.copy2(source, target)
        frappe.log_error("IRD Certification file needs review", f"{url} is still public, as another document uses it")
    else:
        os.replace(source, target)
