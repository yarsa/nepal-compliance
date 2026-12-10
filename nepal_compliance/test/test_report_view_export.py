import csv
import hashlib
import inspect
import io
import unittest
from unittest.mock import patch

import frappe
import frappe.desk.reportview as core

from nepal_compliance.overrides import report_view_export as export

# sha256 (first 16) of Frappe's functions this override copies
COPIED_FROM_FRAPPE = {
    "export_query": "b2a142c61545eb91",
    "run_report_view_export_job": "f528aaa6a7db5aa3",
    "_export_query": "bf47673aa68dcfa9",
}


class TestReportViewExport(unittest.TestCase):
    def test_frappe_export_unchanged(self):
        for name, expected in COPIED_FROM_FRAPPE.items():
            source = inspect.getsource(getattr(core, name))
            actual = hashlib.sha256(source.encode()).hexdigest()[:16]
            self.assertEqual(
                actual, expected,
                f"frappe.desk.reportview.{name} changed: update overrides/report_view_export.py, then this hash",
            )

    def test_hook_points_at_override(self):
        overrides = frappe.get_hooks("override_whitelisted_methods")
        self.assertEqual(
            overrides["frappe.desk.reportview.export_query"],
            ["nepal_compliance.overrides.report_view_export.export_query"],
        )

    def _export_csv(self, fields):
        todo = frappe.get_doc(doctype="ToDo", description="BS export test", date="2026-12-10").insert()
        self.addCleanup(frappe.db.rollback)
        previous = frappe.local.form_dict
        self.addCleanup(setattr, frappe.local, "form_dict", previous)
        frappe.local.form_dict = frappe._dict(
            doctype="ToDo", fields=fields, filters={"name": todo.name}, file_format_type="CSV"
        )
        frappe.local.response = frappe._dict()
        export.export_query()
        return list(csv.reader(io.StringIO(frappe.response["filecontent"].decode())))

    @patch.object(export, "get_date_display", return_value="BS Primary")
    @patch.object(export, "nepal_compliance_enabled", return_value=True)
    def test_bs_column_after_each_date_column(self, _enabled, _display):
        header, row = self._export_csv(["name", "`tabToDo`.`date`", "creation"])
        date_at = header.index("Due Date")
        self.assertEqual(header[date_at + 1], "Due Date (BS)")
        self.assertEqual(row[date_at], "2026-12-10")
        self.assertEqual(row[date_at + 1], export.bs_date_text("2026-12-10"))
        self.assertTrue(header[header.index("creation") + 1].endswith("(BS)"))
        self.assertEqual(len(header), len(row))

    @patch.object(export, "get_date_display", return_value="AD Only")
    @patch.object(export, "nepal_compliance_enabled", return_value=True)
    def test_no_bs_columns_for_ad_only(self, _enabled, _display):
        header, _row = self._export_csv(["name", "`tabToDo`.`date`"])
        self.assertFalse(any(label.endswith("(BS)") for label in header))

    @patch.object(export, "get_date_display", return_value="BS Primary")
    @patch.object(export, "nepal_compliance_enabled", return_value=True)
    def test_export_survives_a_bs_failure(self, _enabled, _display):
        data = [["Sr", "Due Date"], [1, "2026-12-10"]]
        with patch.object(export, "bs_date_text", side_effect=RuntimeError), \
                patch.object(export.frappe, "log_error"):
            self.assertEqual(export.add_bs_columns("ToDo", data, ["`tabToDo`.`date`"]), data)

    @patch.object(export, "get_date_display", return_value="BS Primary")
    @patch.object(export, "nepal_compliance_enabled", return_value=True)
    def test_totals_row_gets_blank_bs_cell(self, _enabled, _display):
        data = [["Sr", "Due Date", "Amount"], [1, "2026-12-10", 5], ["", "", 5]]
        result = export.add_bs_columns("ToDo", data, ["`tabToDo`.`date`", "count(*) as amount"])
        self.assertEqual(result[0], ["Sr", "Due Date", "Due Date (BS)", "Amount"])
        self.assertEqual(result[2], ["", "", "", 5])


if __name__ == "__main__":
    unittest.main()
