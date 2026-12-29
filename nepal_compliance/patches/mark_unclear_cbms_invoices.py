import frappe

from nepal_compliance.cbms_api import save_retry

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
    for name in names:
        save_retry(name, may_be_saved=1)
