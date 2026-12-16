import frappe
from frappe import _
from frappe.model.document import Document

from nepal_compliance.biometric_attendance import SYNC_ROLE, can_sync


class BiometricSettings(Document):
    def validate(self):
        if self.has_value_changed("api_user"):
            if "System Manager" not in frappe.get_roles():
                frappe.throw(_("Only a System Manager can change the API User."), frappe.PermissionError)
            if self.api_user:
                validate_api_user(self.api_user)

    def on_update(self):
        before = self.get_doc_before_save()
        former = before and before.api_user
        if former and former != self.api_user and frappe.db.exists("User", former):
            # the former account keeps its API keys, so take back what lets it sync
            user = frappe.get_doc("User", former)
            user.flags.ignore_permissions = True
            user.remove_roles(SYNC_ROLE)


def validate_api_user(user):
    if user in ("Administrator", "Guest"):
        frappe.throw(_("Use a separate user for the sync tool, not {0}.").format(user))
    enabled, email = frappe.db.get_value("User", user, ["enabled", "email"])
    if not enabled:
        frappe.throw(_("User {0} is disabled.").format(user))
    if other := frappe.db.exists("User", {"email": email, "name": ["!=", user]}):
        frappe.throw(
            _("User {0} has the same email as {1}. Use a user with its own email.").format(user, other),
            title=_("Email Already Used"),
        )
    if not can_sync(user):
        frappe.throw(
            _("User {0} can't send punches. Give it the Biometric Sync Tool role.").format(user),
            title=_("Missing Permission"),
        )
