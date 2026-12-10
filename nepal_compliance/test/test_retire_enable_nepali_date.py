import unittest

import frappe

from nepal_compliance.patches import retire_enable_nepali_date

SETTINGS = "Nepal Compliance Settings"


class TestRetireEnableNepaliDate(unittest.TestCase):
    def tearDown(self):
        frappe.db.rollback()

    def test_stored_value_is_removed_and_default_kept(self):
        frappe.db.set_single_value(SETTINGS, "default_date_display", "BS Primary")
        frappe.db.sql("insert into `tabSingles` (doctype, field, value) values (%s, 'enable_nepali_date', '0')", SETTINGS)

        retire_enable_nepali_date.execute()

        left = frappe.db.sql("select value from `tabSingles` where doctype = %s and field = 'enable_nepali_date'", SETTINGS)
        self.assertEqual(left, ())
        self.assertEqual(frappe.db.get_single_value(SETTINGS, "default_date_display"), "BS Primary")


if __name__ == "__main__":
    unittest.main()
