import frappe
from frappe import _
from frappe.model.document import Document


class BiometricSettings(Document):
    def validate(self):
        if self.agent_user and self.has_value_changed("agent_user"):
            validate_agent_user(self.agent_user)


def validate_agent_user(user):
    if user in ("Administrator", "Guest"):
        frappe.throw(_("Use a separate user for the agent, not {0}.").format(user))
    enabled, email = frappe.db.get_value("User", user, ["enabled", "email"])
    if not enabled:
        frappe.throw(_("User {0} is disabled.").format(user))
    if other := frappe.db.exists("User", {"email": email, "name": ["!=", user]}):
        frappe.throw(
            _("User {0} has the same email as {1}. Use a user with its own email.").format(user, other),
            title=_("Email Already Used"),
        )
    if not frappe.has_permission("Attendance Device Log", "create", user=user):
        frappe.throw(
            _("User {0} can't send punches. Give it the Attendance Device Agent role.").format(user),
            title=_("Missing Permission"),
        )
