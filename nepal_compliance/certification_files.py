import os
import shutil

import frappe

DOCTYPE = "IRD Certification"


def make_certification_files_private():
    """Move certification papers out of /files/, where anyone could open them. Runs on every migrate, to retry failures."""
    urls = frappe.get_all(
        "File", {"attached_to_doctype": DOCTYPE, "file_url": ["like", "/files/%"]}, pluck="file_url"
    )
    for url in set(urls):
        frappe.db.savepoint("certification_file")
        try:
            _make_private(url)
        except Exception:
            frappe.db.rollback(save_point="certification_file")
            frappe.log_error("IRD Certification file is still public", f"{url}\n\n{frappe.get_traceback()}")


def _make_private(url):
    public = os.path.abspath(frappe.get_site_path("public", "files"))
    source = os.path.abspath(os.path.join(public, url.removeprefix("/files/")))
    if not source.startswith(public + os.sep):
        raise ValueError("Not a path in public/files")
    if not os.path.isfile(source):
        return
    name = os.path.basename(source)
    if os.path.exists(frappe.get_site_path("private", "files", name)):
        name = f"{frappe.generate_hash(length=8)}_{name}"

    # the database ignores case and accents, so PAN.pdf would also match pan.pdf
    files = frappe.get_all("File", {"file_url": url}, ["name", "file_url", "attached_to_doctype"])
    files = [file for file in files if file.file_url == url]
    # another document, such as a logo, may still need the public file
    shared = any(file.attached_to_doctype not in (DOCTYPE, "", None) for file in files)
    rows = {"name": ["in", [file.name for file in files if not shared or file.attached_to_doctype == DOCTYPE]]}
    frappe.db.set_value("File", rows, {"file_url": f"/private/files/{name}", "is_private": 1}, update_modified=False)
    shutil.copy2(source, frappe.get_site_path("private", "files", name))
    if shared:
        frappe.log_error("IRD Certification file needs review", f"{url} is still public, as another document uses it")
    else:
        # only once the new address is saved, so a failed commit can't lose the file
        frappe.db.after_commit.add(lambda: _remove_public(source))


def _remove_public(source):
    try:
        os.remove(source)
    except OSError:
        frappe.log_error(
            "IRD Certification file is still public",
            f"{source} has a private copy now, but couldn't be deleted. Delete it by hand.",
            defer_insert=True,
        )
