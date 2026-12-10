import unittest
from unittest.mock import patch

import frappe

from nepal_compliance.nepali_date_utils import date_display


@patch("frappe.session", frappe._dict(user="accounts@example.com"))
class TestDateDisplay(unittest.TestCase):
    @patch("nepal_compliance.nepali_date_utils.date_display.frappe.db.get_single_value")
    @patch("nepal_compliance.nepali_date_utils.date_display.frappe.db.get_value", return_value="AD Primary")
    def test_user_choice_wins_over_site_default(self, _get_value, get_single_value):
        get_single_value.return_value = "BS Primary"
        self.assertEqual(date_display.get_date_display(), "AD Primary")

    @patch("nepal_compliance.nepali_date_utils.date_display.frappe.db.get_single_value", return_value="AD Only")
    @patch("nepal_compliance.nepali_date_utils.date_display.frappe.db.get_value", return_value=None)
    def test_blank_user_choice_uses_site_default(self, _get_value, _get_single_value):
        self.assertEqual(date_display.get_date_display(), "AD Only")

    @patch("nepal_compliance.nepali_date_utils.date_display.frappe.db.get_single_value", return_value=None)
    @patch("nepal_compliance.nepali_date_utils.date_display.frappe.db.get_value", return_value="")
    def test_nothing_set_means_bs_primary(self, _get_value, _get_single_value):
        self.assertEqual(date_display.get_date_display(), "BS Primary")

    @patch("nepal_compliance.nepali_date_utils.date_display.frappe.cache")
    @patch("nepal_compliance.nepali_date_utils.date_display.frappe.db.set_value")
    def test_set_only_changes_the_current_user(self, set_value, cache):
        date_display.set_date_display("AD Primary")
        set_value.assert_called_once_with("User", "accounts@example.com", "date_display", "AD Primary")
        cache.hdel.assert_called_once_with("bootinfo", "accounts@example.com")

    @patch("nepal_compliance.nepali_date_utils.date_display.frappe.db.set_value")
    def test_set_rejects_unknown_values(self, set_value):
        with self.assertRaises(frappe.ValidationError):
            date_display.set_date_display("Lunar")
        set_value.assert_not_called()


if __name__ == "__main__":
    unittest.main()
