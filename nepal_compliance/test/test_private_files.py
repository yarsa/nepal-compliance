import os
import unittest
from unittest.mock import patch

import frappe

from nepal_compliance import private_files


class TestPrivateFiles(unittest.TestCase):
    def upload(self, doctype):
        # A document that isn't saved yet, as when a file is attached to a new form
        file = frappe.get_doc({
            "doctype": "File", "file_name": f"nc-test-{frappe.generate_hash(length=8)}.txt",
            "content": frappe.generate_hash(), "attached_to_doctype": doctype,
            "attached_to_name": "new-nc-test", "is_private": 0,
        })
        with patch("nepal_compliance.onboarding.on_change"):
            file.insert(ignore_permissions=True)
        self.addCleanup(self.remove, file)
        return file

    def remove(self, file):
        for folder in ("public", "private"):
            path = frappe.get_site_path(folder, "files", file.file_url.split("/")[-1])
            if os.path.exists(path):
                os.remove(path)
        frappe.db.delete("File", file.name)

    def test_public_upload_on_invoice_is_made_private(self):
        for doctype in private_files.PRIVATE_ATTACHMENT_DOCTYPES:
            with self.subTest(doctype=doctype):
                file = self.upload(doctype)
                private_files.make_upload_private(file)
                name = file.file_url.split("/")[-1]
                self.assertTrue(file.file_url.startswith("/private/files/"))
                self.assertEqual(frappe.db.get_value("File", file.name, "is_private"), 1)
                self.assertTrue(os.path.exists(frappe.get_site_path("private", "files", name)))
                self.assertFalse(os.path.exists(frappe.get_site_path("public", "files", name)))

    def test_other_uploads_stay_public(self):
        file = self.upload("Item")
        private_files.make_upload_private(file)
        self.assertTrue(file.file_url.startswith("/files/"))

    def test_private_attachment_cannot_be_made_public(self):
        file = self.upload("Sales Invoice")
        private_files.make_upload_private(file)
        file.is_private = 0
        self.assertRaises(frappe.ValidationError, private_files.prevent_making_public, file)
