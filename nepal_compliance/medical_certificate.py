import frappe
from frappe import _
from frappe.utils import cint

DOCTYPE = "Leave Application"


def check_medical_certificate(doc, method=None):
    """Leave Application validate: ask for the certificate on saving, require it on approval."""
    days = get_certificate_days(doc.leave_type)
    if days and not doc.is_new():
        make_files_private(doc.name)
    leave = doc.get_consecutive_leave_details() if days else None
    doc.medical_certificate_required = cint(bool(leave) and leave.total_consecutive_leaves > days)
    if not doc.medical_certificate_required or doc.status not in ("Open", "Approved"):
        return
    if has_certificate(doc, leave.leave_applications):
        return

    message = _("Leave of more than {0} days needs a medical certificate. Please attach it, or tick {1}.").format(
        days, frappe.bold(_("Medical Certificate Handed In on Paper"))
    )
    # a new application can't have attachments yet, so it may be saved as Approved
    approving = doc.docstatus == 1 or (not doc.is_new() and doc.has_value_changed("status"))
    if doc.status == "Approved" and approving:
        frappe.throw(message, title=_("Medical Certificate"))
    frappe.msgprint(message, title=_("Medical Certificate"), indicator="blue")


def make_files_private(name):
    """Files attached before the leave type was changed to this one may still be public."""
    for file_name in frappe.get_all(
        "File", {"attached_to_doctype": DOCTYPE, "attached_to_name": name, "is_private": 0}, pluck="name"
    ):
        file = frappe.get_doc("File", file_name)
        used_elsewhere = frappe.db.exists(
            "File", {"file_url": file.file_url, "attached_to_doctype": ["not in", ["", DOCTYPE]]}
        )
        if file.is_private or file.is_remote_file or used_elsewhere or not file.exists_on_disk():
            continue
        file.is_private = 1
        file.save(ignore_permissions=True)


def get_certificate_days(leave_type):
    return cint(frappe.get_cached_doc("Leave Type", leave_type).get("medical_certificate_required_after"))


def has_certificate(doc, joined_applications):
    """Applications that follow each other are one leave, so one certificate covers them."""
    if cint(doc.get("medical_certificate_on_paper")):
        return True
    joined = list(joined_applications)
    if joined and frappe.db.exists(DOCTYPE, {"name": ["in", joined], "medical_certificate_on_paper": 1}):
        return True
    return bool(
        frappe.db.exists("File", {"attached_to_doctype": DOCTYPE, "attached_to_name": ["in", [doc.name, *joined]]})
    )


def record_paper_certificate(doc, method=None):
    """Leave Application on_update: keep who ticked the box, and when, in the timeline."""
    before = doc.get_doc_before_save()
    ticked = cint(doc.get("medical_certificate_on_paper"))
    if ticked == cint(before and before.get("medical_certificate_on_paper")):
        return
    if ticked:
        doc.add_comment("Info", _("confirmed that the medical certificate was handed in on paper"))
    else:
        doc.add_comment("Info", _("removed the tick for a medical certificate on paper"))


def require_private_certificate(doc, method=None):
    """File before_validate: medical certificates must never be public."""
    if cint(doc.is_private) or (doc.file_url or "").startswith(("http://", "https://")):
        return
    names = [doc.attached_to_name] if doc.attached_to_doctype == DOCTYPE else []
    # Frappe makes every File with the same content public along with this one
    if not doc.is_new() and doc.content_hash and doc.has_value_changed("is_private"):
        names += frappe.get_all(
            "File", {"content_hash": doc.content_hash, "attached_to_doctype": DOCTYPE}, pluck="attached_to_name"
        )
    if not names:
        return
    leave_types = frappe.get_all(DOCTYPE, {"name": ["in", names]}, pluck="leave_type", distinct=True)
    if any(get_certificate_days(leave_type) for leave_type in leave_types):
        frappe.throw(_("Please keep files for this leave private, as they may hold health information."))
