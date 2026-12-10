import frappe
from frappe import _

DATE_DISPLAY_OPTIONS = ("BS Primary", "AD Primary", "AD Only")
DEFAULT_DATE_DISPLAY = "BS Primary"


def get_date_display(user=None):
    user = user or frappe.session.user
    value = frappe.db.get_value("User", user, "date_display")
    if value in DATE_DISPLAY_OPTIONS:
        return value

    default = frappe.db.get_single_value("Nepal Compliance Settings", "default_date_display")
    return default if default in DATE_DISPLAY_OPTIONS else DEFAULT_DATE_DISPLAY


@frappe.whitelist(methods=["POST"])
def set_date_display(value: str):
    if value not in DATE_DISPLAY_OPTIONS:
        frappe.throw(_("Date Display must be one of {0}.").format(", ".join(DATE_DISPLAY_OPTIONS)))

    # only the current user's own preference
    frappe.db.set_value("User", frappe.session.user, "date_display", value)
    frappe.cache.hdel("bootinfo", frappe.session.user)
    return value


def format_date_for_user(value):
    """A Date in the current user's Date Display, for server-side messages."""
    from frappe.utils import formatdate

    from nepal_compliance.nepali_date_utils.utils import bs_date

    if value and get_date_display() == "BS Primary":
        converted = bs_date(value)
        if converted != value:
            return converted
    return formatdate(value)
