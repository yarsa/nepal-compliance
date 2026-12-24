"""Attach the PDF of each submitted Sales Invoice.

Runs on on_change, which Frappe calls on submit only after every app's
on_submit has finished. Rendered through Frappe's printview like any print, so
the Access Log records it. A VAT-registered company gets the TAX INVOICE copy in Tax Invoice and the
INVOICE copy in Invoice; any other company gets the whole PDF in Attach Sales
Invoice. When that fails, nothing is attached and the invoice is tagged.
"""

import re
from io import BytesIO

import frappe
from frappe import _
from frappe.desk.doctype.tag.tag import DocTags
from frappe.utils import cint, strip_html
from pypdf import PdfReader, PdfWriter

SETTINGS = "Nepal Compliance Settings"
NOT_ATTACHED_TAG = "Invoice PDF Not Attached"
VAT_FIELDS = (("tax_invoice_attachment", "tax-invoice"), ("invoice_attachment", "invoice"))
PAN_FIELDS = (("attach_sales_invoice", None),)
# VAT Invoice - Standard prints a return as one CREDIT NOTE copy, which is not split.
CREDIT_NOTE_FIELDS = (("tax_invoice_attachment", "credit-note"),)


def attach_invoice_pdf(doc, method=None):
    """Sales Invoice on_change, on submit only: attach the PDF in the company's print format.

    Uses the company's row in Print Format by Company. Skipped for a manual (hand
    bill) invoice, whose hand bill is the original, and when the target fields
    already hold a file. Never blocks the submission.
    """
    if getattr(doc, "_action", None) != "submit" or (doc.get("manual_invoice_no") or "").strip():
        return
    row = frappe.db.get_value(
        "Nepal Compliance Company Print Format",
        {"parent": SETTINGS, "parenttype": SETTINGS, "company": doc.company},
        ["print_format", "attach_invoice_pdf_on_submit", "vat_registered"],
        as_dict=True,
    ) or {}
    if not cint(row.get("attach_invoice_pdf_on_submit")):
        return
    vat_registered = cint(row.get("vat_registered"))
    if not vat_registered:
        fields = PAN_FIELDS
    else:
        fields = CREDIT_NOTE_FIELDS if cint(doc.get("is_return")) else VAT_FIELDS
    if any(doc.get(field) for field, _suffix in fields):
        return

    print_format = row.print_format
    try:
        pdf = frappe.get_print(doc.doctype, doc.name, print_format, as_pdf=True)
        parts = split_tax_invoice(pdf) if fields is VAT_FIELDS else [pdf]
    except Exception:
        _not_attached(doc, _("Its PDF could not be made in print format {0}.").format(frappe.bold(print_format)))
        return
    if not parts:
        _not_attached(
            doc,
            _(
                "Its PDF in print format {0} has no TAX INVOICE page followed by an INVOICE page. This happens when "
                "the invoice was printed before it was submitted, so only a copy was printed, or when the format "
                "prints a single copy. Attach the copies by hand."
            ).format(frappe.bold(print_format)),
            with_traceback=False,
        )
        return

    frappe.db.savepoint("attach_invoice_pdf")
    try:
        urls = {field: _save_file(doc, field, suffix, part) for (field, suffix), part in zip(fields, parts)}
    except Exception:
        frappe.db.rollback(save_point="attach_invoice_pdf")
        _not_attached(doc, _("Its PDF could not be saved."))
        return
    doc.db_set(urls, update_modified=False)


def clear_not_attached_tag(doc, method=None):
    """Sales Invoice on_update_after_submit: drop the tag once a file is attached."""
    if any(doc.get(field) and doc.has_value_changed(field) for field, _suffix in VAT_FIELDS + PAN_FIELDS):
        tags = DocTags(doc.doctype)
        if NOT_ATTACHED_TAG in tags.get_tags(doc.name).split(","):
            tags.remove(doc.name, NOT_ATTACHED_TAG)


def _not_attached(doc, reason, with_traceback=True):
    """Tag the invoice, log why, and tell the user its PDF was not attached."""
    _add_not_attached_tag(doc)
    # Without a message, log_error records the current traceback.
    frappe.log_error(
        f"Invoice PDF not attached to {doc.name}", None if with_traceback else strip_html(reason),
        reference_doctype=doc.doctype, reference_name=doc.name,
    )
    frappe.msgprint(
        _("Sales Invoice {0} was submitted without its PDF attached. {1} It is tagged {2}.").format(
            frappe.bold(doc.name), reason, frappe.bold(NOT_ATTACHED_TAG)
        ),
        title=_("Invoice PDF Not Attached"),
        indicator="orange",
    )


def _add_not_attached_tag(doc):
    """Tag the invoice even when the user may not write Sales Invoice.

    DocTags.add checks write permission, and a user who can only submit through a
    tool that ignores permissions (bulk invoicing) would otherwise fail the whole
    submission here, against "never blocks the submission".
    """
    tags = [tag for tag in DocTags(doc.doctype).get_tags(doc.name).split(",") if tag]
    if NOT_ATTACHED_TAG in tags:
        return
    if not frappe.db.exists("Tag", NOT_ATTACHED_TAG):
        frappe.get_doc({"doctype": "Tag", "name": NOT_ATTACHED_TAG}).insert(ignore_permissions=True)
    frappe.db.set_value(
        doc.doctype, doc.name, "_user_tags", ",".join([*tags, NOT_ATTACHED_TAG]), update_modified=False
    )
    # Same row DocTags.add would make, without its write-permission check.
    frappe.get_doc({
        "doctype": "Tag Link",
        "document_type": doc.doctype,
        "document_name": doc.name,
        "tag": NOT_ATTACHED_TAG,
        "title": doc.get_title() or doc.name,
    }).insert(ignore_permissions=True)


def get_print_count(doc) -> int:
    """Number of PDF prints of this invoice, for the print formats and reports.

    Counts only prints made since the invoice was created. A submission that
    failed and rolled back keeps its Access Log rows (they are written outside
    the transaction), and the next invoice reuses its name; counting those rows
    printed the new invoice's first copy as "COPY OF ORIGINAL".
    """
    if not doc.get("name") or not doc.get("creation"):
        return 0
    return frappe.db.count(
        "Access Log",
        {
            "export_from": doc.doctype,
            "reference_document": doc.name,
            "file_type": "PDF",
            "method": "Print",
            "creation": (">=", doc.creation),
        },
    )


def _save_file(doc, field, suffix, pdf):
    name = doc.name.replace(" ", "-").replace("/", "-")
    file = frappe.get_doc({
        "doctype": "File",
        "file_name": f"{name}-{suffix}.pdf" if suffix else f"{name}.pdf",
        "attached_to_doctype": doc.doctype,
        "attached_to_name": doc.name,
        "attached_to_field": field,
        "is_private": 1,
        "content": pdf,
    })
    file.insert(ignore_permissions=True)
    return file.file_url


def split_tax_invoice(pdf):
    """Return [tax invoice PDF, invoice PDF], or None unless pdf holds both copies.

    Page titles are whole lines, matched ignoring case and spacing ("Invoice No" never matches).
    """
    reader = PdfReader(BytesIO(pdf))
    titles = [
        {re.sub(r"\s+", "", line).upper() for line in (page.extract_text() or "").splitlines()}
        for page in reader.pages
    ]
    if not titles or "TAXINVOICE" not in titles[0]:
        return None
    start = next((i for i, lines in enumerate(titles) if "INVOICE" in lines and "TAXINVOICE" not in lines), None)
    if start is None:
        return None
    return [_pages(reader.pages[:start]), _pages(reader.pages[start:])]


def _pages(pages):
    writer = PdfWriter()
    for page in pages:
        writer.add_page(page)
    with BytesIO() as output:
        writer.write(output)
        return output.getvalue()
