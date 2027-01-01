# Copyright (c) 2026, Yarsa Labs Pvt. Ltd. and contributors
# For license information, please see LICENSE at the root of this repository

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, nowdate, validate_url

from nepal_compliance.policy_documents import GOVERNMENT_NOTICE, notify_staff, take_file_ownership
from nepal_compliance.print_seal import _check_file_access, _make_private


class PolicyDocument(Document):
    def validate(self):
        old = self.get_doc_before_save()
        if self.document_type == GOVERNMENT_NOTICE:
            self.company = None
        if self.is_standard or (old and old.is_standard):
            self.block_standard_change()
            return
        self.title = self.title.strip()
        if self.document_type != GOVERNMENT_NOTICE:
            self.source_url = None
            if not self.company:
                frappe.throw(_("Please choose a company."))
        if not self.file:
            frappe.throw(_("Please attach the PDF."))
        if self.source_url:
            validate_url(self.source_url, throw=True, valid_schemes=("http", "https"))
        if self.has_value_changed("file"):
            self.check_file()
        if getdate(self.applies_from) > getdate(nowdate()):
            self.staff_notified = 0
        elif old:
            # the daily job sets this without changing modified, so an open form can hold an old value
            self.staff_notified = old.staff_notified

    def on_update(self):
        notify_staff(self)

    def on_change(self):
        take_file_ownership({"attached_to_doctype": self.doctype, "attached_to_name": self.name})
        if self.file:
            # the same PDF uploaded twice leaves a second File with this URL
            take_file_ownership(
                {"file_url": self.file, "owner": frappe.session.user, "attached_to_doctype": ["in", ["", self.doctype]]}
            )

    def on_trash(self):
        if self.is_standard:
            self.block_standard_change()

    def block_standard_change(self):
        if not self.flags.from_app:
            frappe.throw(_("Locked. Add a newer version instead."))

    def check_file(self):
        _check_file_access(self.file)
        self.file = _make_private(self.file, self, "file")
        if not self.file.startswith("/private/files/"):
            frappe.throw(_("Please upload the PDF here, so it stays private."))
        if not self.file.lower().endswith(".pdf"):
            frappe.throw(_("Please upload a PDF file."))
