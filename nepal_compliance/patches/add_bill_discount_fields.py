import frappe
from frappe.utils.background_jobs import enqueue

from nepal_compliance.custom_field import create_custom_fields
from nepal_compliance.utils import set_taxable_amounts


def execute():
    """Create the bill Subtotal and Discount fields, then fill them on existing bills in the background (idempotent)."""
    create_custom_fields(quiet=True)
    frappe.clear_cache()
    # loading every bill can take hours on a large site, so keep it out of migrate
    enqueue(
        method="nepal_compliance.patches.add_bill_discount_fields.backfill",
        queue="long",
        timeout=4 * 3600,
        job_id="nepal_compliance::bill_summary_backfill",
        deduplicate=True,
        enqueue_after_commit=True,
    )


def backfill():
    for doctype in ("Sales Invoice", "Purchase Invoice", "Sales Order"):
        # only bills with items have a Subtotal, so 0 means not filled yet
        names = frappe.get_all(doctype, filters={"docstatus": ["<", 2], "bill_subtotal": 0}, pluck="name")
        for count, name in enumerate(names, start=1):
            doc = frappe.get_doc(doctype, name)
            set_taxable_amounts(doc, None)
            frappe.db.set_value(
                doctype,
                name,
                {"bill_subtotal": doc.bill_subtotal, "taxable_discount": doc.taxable_discount},
                update_modified=False,
            )
            if count % 100 == 0:
                frappe.db.commit()
        frappe.db.commit()
