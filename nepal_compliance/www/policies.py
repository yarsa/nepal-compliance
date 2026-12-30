import frappe
from frappe import _

from nepal_compliance.policy_documents import get_documents

no_cache = 1


def get_context(context):
    if frappe.session.user == "Guest":
        frappe.local.flags.redirect_location = "/login?redirect-to=/policies"
        raise frappe.Redirect
    context.title = _("Policies & Notices")
    context.sections = {}
    for doc in get_documents()["documents"]:
        context.sections.setdefault(doc.company or _("Government"), []).append(doc)
