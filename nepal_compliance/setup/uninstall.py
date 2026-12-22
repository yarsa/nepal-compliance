import frappe
from frappe import delete_doc, _
from typing import Optional

from nepal_compliance.setup import test_data_log

@frappe.whitelist(methods=["POST"])
def clear_test_data(docname: Optional[str] = None) -> bool:
    if not frappe.has_permission("IRD Certification", "write"):
        frappe.throw(_("You are not permitted to clear test data."), frappe.PermissionError)

    if not docname:
        frappe.throw(_("Missing IRD Certification document name."))

    if not frappe.db.exists("IRD Certification", docname):
        frappe.throw(_("IRD Certification document {0} not found.").format(docname))

    try:
        settings = frappe.get_doc("IRD Certification", docname)
        company_name = settings.company or "Test Pvt Ltd"

        cleanup_test_data(company_name, docname)
        frappe.db.commit()
        frappe.msgprint(_("Test data for {0} cleared. The Test Data Log lists every record deleted or skipped.").format(company_name))
        return True

    except Exception as e:
        frappe.db.rollback()
        frappe.log_error(frappe.get_traceback(), "Error in clear_test_data")
        frappe.throw(_("Failed to clear test data: {0}").format(str(e)))

def safe_delete(doctype, name):
    if not frappe.db.exists(doctype, name):
        return
    frappe.db.savepoint("nc_safe_delete")
    try:
        doc = frappe.get_doc(doctype, name)
        if doc.docstatus == 1:
            doc.cancel()
        delete_doc(doctype, name, force=True)
        test_data_log.add("Deleted", doctype, name)
    except Exception as e:
        frappe.db.rollback(save_point="nc_safe_delete")
        frappe.logger().info(f"Skipping delete for {doctype} {name}: {e}")
        test_data_log.add("Skipped", doctype, name, str(e))


def legacy_test_records(company_name):
    customer_name = "Test Customer One"
    supplier_name = "Test Supplier One"
    titles = [customer_name, supplier_name]
    records = [("Company", company_name)] if company_name == test_data_log.TEST_COMPANY else []
    if company_name == test_data_log.TEST_COMPANY:
        titles.append(company_name)
    records += [("Address", a) for a in frappe.get_all("Address", filters={"address_title": ["in", titles]}, pluck="name")]
    records += [("Item", "Test Item 1"), ("Customer", customer_name), ("Supplier", supplier_name)]
    for doctype, party_field, party in (
        ("Purchase Invoice", "supplier", supplier_name),
        ("Sales Invoice", "customer", customer_name),
    ):
        names = frappe.get_all(doctype, filters={party_field: party, "company": company_name}, pluck="name")
        records += [(doctype, n) for n in names]
    return records


def cleanup_test_data(company_name, docname=None):
    try:
        # Sites that generated test data before the log existed
        if not test_data_log.read():
            for doctype, name in legacy_test_records(company_name):
                test_data_log.add("Created", doctype, name, "Found by name")
        records = test_data_log.owned()
        returns_first = sorted(
            reversed(records),
            key=lambda r: not frappe.db.get_value(r[0], r[1], "is_return") if r[0].endswith(" Invoice") else True,
        )
        # test invoices went to IRD's test server, so they may be cancelled
        frappe.flags.nc_clearing_test_data = True
        try:
            for doctype, name in returns_first:
                safe_delete(doctype, name)
        finally:
            frappe.flags.nc_clearing_test_data = False

        frappe.db.set_single_value("IRD Certification", "test_data_created", 0)

    except Exception as e:
        frappe.db.rollback()
        frappe.logger().error(f"Cleanup failed for company {company_name}: {str(e)}")
        raise
