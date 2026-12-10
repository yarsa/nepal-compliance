import unittest

import frappe

from nepal_compliance.patches import retire_enable_nepali_date


class TestRetireEnableNepaliDate(unittest.TestCase):
    def tearDown(self):
        frappe.db.rollback()

    def _run(self, enabled, default="BS Primary"):
        frappe.db.set_single_value("Nepal Compliance Settings", {"enable_nepali_date": enabled, "default_date_display": default})
        retire_enable_nepali_date.execute()
        return frappe.db.get_single_value("Nepal Compliance Settings", "default_date_display")

    def test_sites_with_nepali_dates_off_keep_ad_on_screen(self):
        self.assertEqual(self._run(0), "AD Only")

    def test_sites_with_nepali_dates_on_are_unchanged(self):
        self.assertEqual(self._run(1, "AD Primary"), "AD Primary")


if __name__ == "__main__":
    unittest.main()
