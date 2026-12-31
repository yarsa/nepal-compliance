import frappe
from frappe.utils import now

NO_CLEAR_ANSWER = (
    "%Read timed out%",
    "%Connection aborted%",
    "%Connection broken%",
    "%Response ended prematurely%",
    "%failed to decode it%",
    "%background job stopped%",
    "HTTP Error 5%",
    "HTTP Error 408%",
    "IRD did not answer%",
    "Invalid CBMS response%",
    "%Unknown CBMS response%",
    "%Lock wait timeout%",
    "%Deadlock found%",
    "%exceeded maximum timeout%",
)


def execute():
    """Mark failed invoices IRD may already have, so they aren't cancelled or sent twice unchecked."""
    names = frappe.get_all(
        "Sales Invoice",
        filters={"docstatus": 1, "cbms_status": "Failed"},
        or_filters=[["cbms_response", "like", text] for text in NO_CLEAR_ANSWER],
        pluck="name",
    )
    if not names:
        return
    marked = frappe.get_all("CBMS Retry", pluck="name")
    frappe.db.set_value("CBMS Retry", {"name": ["in", names]}, "may_be_saved", 1)
    # in one go, as saving thousands one by one held up migrate
    time, user = now(), frappe.session.user
    frappe.db.bulk_insert(
        "CBMS Retry",
        ["name", "sales_invoice", "may_be_saved", "creation", "modified", "owner", "modified_by"],
        [(name, name, 1, time, time, user, user) for name in set(names) - set(marked)],
    )
