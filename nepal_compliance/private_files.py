"""Keep files attached to invoices and IRD certifications out of the public folder."""

import os

import frappe
from frappe import _
from frappe.core.doctype.file.utils import generate_file_name

PRIVATE_ATTACHMENT_DOCTYPES = (
    "Sales Invoice",
    "Purchase Invoice",
    "IRD Certification",
)


def make_upload_private(file, method=None):
    """File after_insert: move a public upload on these documents to the private folder."""
    old_url = file.file_url or ""
    if (
        file.attached_to_doctype not in PRIVATE_ATTACHMENT_DOCTYPES
        or file.is_private
        or not old_url.startswith("/files/")
        # Another record already shows this file publicly, so its link has to keep working
        or frappe.db.exists("File", {"file_url": old_url, "name": ["!=", file.name]})
        or _is_linked_from_field(file)
    ):
        return

    file_name = old_url.split("/")[-1]
    source = frappe.get_site_path("public", "files", file_name)
    if not os.path.exists(source):
        return
    if os.path.exists(frappe.get_site_path("private", "files", file_name)):
        file_name = generate_file_name(file_name, suffix=frappe.generate_hash(length=6), is_private=True)

    os.rename(source, frappe.get_site_path("private", "files", file_name))
    file.db_set({"file_url": f"/private/files/{file_name}", "is_private": 1}, update_modified=False)


def _is_linked_from_field(file):
    # A saved Attach field already holds this link: moving the file would break it
    field = file.attached_to_field
    return (
        field
        and frappe.get_meta(file.attached_to_doctype).has_field(field)
        and frappe.db.get_value(file.attached_to_doctype, file.attached_to_name, field) == file.file_url
    )


def prevent_making_public(file, method=None):
    """File before_validate: refuse to turn a private attachment of these documents public."""
    if (
        not file.is_new()
        and not file.is_private
        and file.attached_to_doctype in PRIVATE_ATTACHMENT_DOCTYPES
        and frappe.db.get_value("File", file.name, "is_private")
    ):
        frappe.throw(_("Files attached to {0} must stay private.").format(_(file.attached_to_doctype)))
