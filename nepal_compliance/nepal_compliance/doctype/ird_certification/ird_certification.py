# Copyright (c) 2025, Yarsa Labs Pvt. Ltd. and contributors
# For license information, please see LICENSE at the root of this repository

import frappe
from frappe.model.document import Document
from frappe.utils import cint, now_datetime
from PyPDF2 import PdfMerger
from PIL import Image
import io, os, zipfile
from frappe import _
from typing import Optional

class IRDCertification(Document):
    pass

def require_private_file(doc, method=None):
    """File before_validate: certification papers must never be public."""
    if cint(doc.is_private):
        return
    if doc.attached_to_doctype == "IRD Certification":
        frappe.throw(_("IRD Certification files must be private. Upload the file itself, not a public file or a link."))
    # Frappe makes every File with the same content public along with this one
    if not doc.is_new() and doc.content_hash and doc.has_value_changed("is_private") and frappe.db.exists(
        "File", {"content_hash": doc.content_hash, "attached_to_doctype": "IRD Certification"}
    ):
        frappe.throw(_("This file is also an IRD Certification document, so it must stay private."))

def _throw_unreadable(files):
    names = "<br>".join(frappe.utils.escape_html(f.file_name) for f in files)
    frappe.throw(_("These documents can't be read. They may be missing, damaged or password-protected. Upload them again:") + "<br>" + names)

def _get_sorted_ird_files(docname):
    frappe.get_doc("IRD Certification", docname).check_permission("read")
    
    files = frappe.get_all(
        "File",
        filters={
            "attached_to_doctype": "IRD Certification",
            "attached_to_name": docname
        },
        fields=["name", "file_name", "file_url", "attached_to_field"],
        limit_page_length=0
    )
    if not files:
        frappe.throw(_("No attached files found for this record."))
    
    def get_index(f):
        try:
            if f.attached_to_field and f.attached_to_field.startswith("checklist_"):
                return int(f.attached_to_field.split("_")[1])
        except (ValueError, IndexError, AttributeError):
            pass
        return 9999
    
    files.sort(key=get_index)
    for f in files:
        f.path = frappe.get_doc("File", f.name).get_full_path()
    if missing := [f for f in files if not os.path.isfile(f.path)]:
        _throw_unreadable(missing)
    return files

@frappe.whitelist(allow_guest=False)
def download_all_ird_files_stream(docname: str) -> io.BytesIO:
    files = _get_sorted_ird_files(docname)

    zip_buffer = io.BytesIO()

    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            zf.write(f.path, f.file_name)

    zip_buffer.seek(0)
    filename = f"IRD_All_{now_datetime().strftime('%Y%m%d_%H%M%S')}.zip"

    frappe.local.response.filename = filename
    frappe.local.response.filecontent = zip_buffer.read()
    frappe.local.response.type = "download"
    frappe.local.response.content_type = "application/zip"

@frappe.whitelist(allow_guest=False)
def generate_combined_ird_pdf_stream(docname: str) -> Optional[bytes]:
    files = _get_sorted_ird_files(docname)

    merger = PdfMerger()
    files_merged = 0
    merged_bytes = None
    unreadable = []

    try:
        for f in files:
            pages = len(merger.pages)
            ext = os.path.splitext(f.file_name)[1].lower()

            try:
                if ext == ".pdf":
                    merger.append(f.path)
                    if len(merger.pages) == pages:
                        raise ValueError("no pages")
                    files_merged += 1
                elif ext in [".jpg", ".jpeg", ".png"]:
                    img = Image.open(f.path).convert("RGB")
                    img_bytes = io.BytesIO()
                    img.save(img_bytes, format="PDF")
                    img_bytes.seek(0)
                    merger.append(img_bytes)
                    files_merged += 1
            except Exception as e:  # a damaged PDF can raise almost anything
                frappe.logger().error(f"Error processing {f.file_name}: {e}")
                unreadable.append(f)

        if unreadable:
            _throw_unreadable(unreadable)

        if files_merged == 0:
            frappe.throw(_("No valid PDF or image files found to merge."))

        merged_bytes = io.BytesIO()
        merger.write(merged_bytes)
        merged_bytes.seek(0)

    finally:
        merger.close()
        
    filename = f"IRD_Combined_{now_datetime().strftime('%Y%m%d_%H%M%S')}.pdf"

    if not merged_bytes:
        frappe.throw(_("Failed to generate combined PDF"))

    frappe.local.response.filename = filename
    frappe.local.response.filecontent = merged_bytes.read()
    frappe.local.response.type = "download"
    frappe.local.response.content_type = "application/pdf"
