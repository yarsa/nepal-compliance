# Copyright (c) 2025, Yarsa Labs Pvt. Ltd. and Contributors
# See LICENSE at the root of this repository

from unittest.mock import patch

from frappe.tests.utils import FrappeTestCase

from nepal_compliance.setup import test_data_log, uninstall


def entry(action, doctype, name):
    return {"time": "2026-12-07 10:00:00", "action": action, "doctype": doctype, "name": name, "note": ""}


class TestIRDCertificationTestData(FrappeTestCase):
    def test_owned_keeps_created_records_until_deleted(self):
        log = [
            entry("Created", "Customer", "Test Customer One"),
            entry("Created", "Item", "Test Item 1"),
            entry("Updated", "Sales Taxes and Charges Template", "Nepal Tax - TPL"),
            entry("Deleted", "Item", "Test Item 1"),
            entry("Skipped", "Customer", "Test Customer One"),
        ]
        with patch.object(test_data_log, "read", return_value=log):
            self.assertEqual(test_data_log.owned(), [("Customer", "Test Customer One")])

    def test_legacy_cleanup_spares_a_real_company_and_its_address(self):
        with patch.object(uninstall.frappe, "get_all", return_value=[]) as get_all:
            records = uninstall.legacy_test_records("Real Traders Pvt Ltd")
        address_titles = get_all.call_args_list[0].kwargs["filters"]["address_title"][1]
        self.assertNotIn("Real Traders Pvt Ltd", address_titles)
        self.assertNotIn(("Company", "Real Traders Pvt Ltd"), records)

    def test_legacy_cleanup_removes_the_test_company(self):
        with patch.object(uninstall.frappe, "get_all", return_value=[]) as get_all:
            records = uninstall.legacy_test_records("Test Pvt Ltd")
        self.assertIn("Test Pvt Ltd", get_all.call_args_list[0].kwargs["filters"]["address_title"][1])
        self.assertIn(("Company", "Test Pvt Ltd"), records)

    def test_cleanup_deletes_only_logged_records_returns_first(self):
        owned = [
            ("Customer", "Test Customer One"),
            ("Sales Invoice", "SI-1"),
            ("Sales Invoice", "SI-1-RET"),
        ]
        is_return = {"SI-1": 0, "SI-1-RET": 1}
        deleted = []
        with (
            patch.object(test_data_log, "owned", return_value=owned),
            patch.object(uninstall.frappe.db, "get_value", side_effect=lambda dt, name, field: is_return[name]),
            patch.object(uninstall.frappe.db, "set_single_value"),
            patch.object(uninstall, "safe_delete", side_effect=lambda dt, name: deleted.append(name)),
        ):
            uninstall.cleanup_test_data("Test Pvt Ltd")
        self.assertEqual(deleted, ["SI-1-RET", "SI-1", "Test Customer One"])
