import frappe
from frappe.utils.background_jobs import enqueue

from nepal_compliance.custom_field import create_custom_fields
from nepal_compliance.utils import set_taxable_amounts

DOCTYPES = ("Sales Invoice", "Purchase Invoice", "Sales Order")
BATCH_SIZE = 500


def execute():
    """Create the bill Subtotal and Discount fields, then fill them on existing bills in the background (idempotent)."""
    create_custom_fields(quiet=True)
    frappe.clear_cache()
    # loading every bill can take hours on a large site, so keep it out of migrate
    queue_backfill()


def queue_backfill(step=0, after=""):
    enqueue(
        method="nepal_compliance.patches.add_bill_discount_fields.backfill",
        queue="long",
        timeout=3600,
        job_id=f"nepal_compliance::bill_summary_backfill::{step}::{after}",
        deduplicate=True,
        enqueue_after_commit=True,
        step=step,
        after=after,
    )


def backfill(step=0, after=""):
    """Fill one batch, then queue the next, so no single job can time out."""
    step = int(step)
    if step >= len(DOCTYPES):
        return
    doctype = DOCTYPES[step]
    # only bills with items have a Subtotal, so 0 means not filled yet
    names = frappe.get_all(
        doctype,
        filters={"docstatus": ["<", 2], "bill_subtotal": 0, "name": [">", after]},
        pluck="name",
        order_by="name asc",
        limit=BATCH_SIZE,
    )
    table = frappe.qb.DocType(doctype)
    for name in names:
        doc = frappe.get_doc(doctype, name)
        set_taxable_amounts(doc, None)
        # a save meanwhile changes modified and sets its own subtotal, so leave that bill alone
        (
            frappe.qb.update(table)
            .set(table.bill_subtotal, doc.bill_subtotal)
            .set(table.taxable_discount, doc.taxable_discount)
            .where(
                (table.name == name)
                & (table.modified == doc.modified)
                & (table.bill_subtotal == 0)
                & (table.docstatus < 2)
            )
        ).run()
        frappe.clear_document_cache(doctype, name)
    frappe.db.commit()

    if len(names) == BATCH_SIZE:
        queue_backfill(step, names[-1])
    elif step + 1 < len(DOCTYPES):
        queue_backfill(step + 1)
