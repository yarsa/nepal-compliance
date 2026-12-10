import unittest

import frappe

from nepal_compliance.patches import drop_bs_copy_fields


class TestDropBSCopyFields(unittest.TestCase):
    def tearDown(self):
        frappe.db.rollback()
        frappe.clear_cache(doctype="ToDo")

    def _field(self, fieldname, insert_after, module="Nepal Compliance", fieldtype="Data"):
        return frappe.get_doc({
            "doctype": "Custom Field", "dt": "ToDo", "fieldname": fieldname, "label": fieldname,
            "fieldtype": fieldtype, "insert_after": insert_after, "module": module,
        }).db_insert()  # no table change, so the rollback removes it

    def _exists(self, fieldname):
        return bool(frappe.db.exists("Custom Field", {"dt": "ToDo", "fieldname": fieldname}))

    def test_copy_fields_are_deleted_and_neighbours_keep_their_place(self):
        self._field("valid_from_bs", "date")
        self._field("valid_to_bs", "valid_from_bs")
        self._field("nc_after_copy", "valid_to_bs", fieldtype="Check")

        drop_bs_copy_fields.execute()

        self.assertFalse(self._exists("valid_from_bs"))
        self.assertFalse(self._exists("valid_to_bs"))
        self.assertEqual(frappe.db.get_value("Custom Field", {"dt": "ToDo", "fieldname": "nc_after_copy"}, "insert_after"), "date")

    def test_fields_from_other_apps_are_kept(self):
        self._field("expiry_date_bs", "date", module="Custom")
        drop_bs_copy_fields.execute()
        self.assertTrue(self._exists("expiry_date_bs"))


if __name__ == "__main__":
    unittest.main()
