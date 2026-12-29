import frappe

from nepal_compliance.cbms_api import site_key


def execute():
    """Remember the site CBMS is already on for, so a copy made later doesn't send to IRD."""
    if frappe.db.get_single_value("CBMS Settings", "configure_cbms"):
        frappe.db.set_single_value("CBMS Settings", "sending_site", site_key(create=True), update_modified=False)
