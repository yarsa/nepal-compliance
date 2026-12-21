import json

import frappe
from frappe.utils.background_jobs import enqueue, is_job_enqueued

from nepal_compliance.custom_field import create_custom_fields
from nepal_compliance.utils import set_taxable_amounts

DOCTYPES = ("Sales Invoice", "Purchase Invoice", "Sales Order")
BATCH_SIZE = 500
# where the backfill has reached; it survives a lost handoff, and resume() picks it up
PROGRESS_KEY = "nepal_compliance_bill_summary_backfill"


def execute():
    """Create the bill Subtotal and Discount fields, then fill them on existing bills in the background (idempotent)."""
    create_custom_fields(quiet=True)
    frappe.clear_cache()
    # loading every bill can take hours on a large site, so keep it out of migrate
    save_progress(0, "")
    queue_backfill()


def job_id(step, after):
    return f"nepal_compliance::bill_summary_backfill::{step}::{after}"


def save_progress(step, after):
    frappe.db.set_global(PROGRESS_KEY, json.dumps([step, after]) if step < len(DOCTYPES) else None)


def queue_backfill(step=0, after=""):
    enqueue(
        method="nepal_compliance.patches.add_bill_discount_fields.backfill",
        queue="long",
        timeout=3600,
        job_id=job_id(step, after),
        deduplicate=True,
        enqueue_after_commit=True,
        step=step,
        after=after,
    )


def resume():
    """Hourly: queue the next batch again if its handoff was lost, for example to a full queue."""
    progress = frappe.db.get_global(PROGRESS_KEY)
    if not progress:
        return
    step, after = json.loads(progress)
    if not is_job_enqueued(job_id(step, after)):
        queue_backfill(step, after)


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
        try:
            set_taxable_amounts(doc, None)
        except Exception:
            # a bill that can't be worked out mustn't stall every bill after it on each hourly retry
            frappe.log_error(f"Bill summary backfill skipped {doctype} {name}")
            continue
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

    step, after = (step, names[-1]) if len(names) == BATCH_SIZE else (step + 1, "")
    save_progress(step, after)
    frappe.db.commit()
    if step < len(DOCTYPES):
        queue_backfill(step, after)
