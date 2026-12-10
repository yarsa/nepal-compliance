import json
import unittest

import frappe

from nepal_compliance import print_bs_dates as pbd
from nepal_compliance.nepali_date_utils.utils import bs_date_text

CLASSIC_LAYOUT = [
    {"fieldtype": "Section Break"},
    {"fieldtype": "Column Break"},
    {"fieldname": "customer", "print_hide": 0},
    {"fieldname": "posting_date", "print_hide": 0},
    {"fieldtype": "Column Break"},
    {"fieldname": "due_date", "print_hide": 0, "label": "Pay By"},
    {"fieldtype": "Section Break"},
    {"fieldtype": "Column Break"},
    {"fieldname": "items", "print_hide": 0},
]


class TestClassicBuilder(unittest.TestCase):
    def setUp(self):
        self.meta = frappe.get_meta("Sales Invoice")

    def test_bs_line_after_each_date(self):
        result, added = pbd.with_bs_dates(CLASSIC_LAYOUT, self.meta)
        self.assertEqual(added, 2)
        names = [e.get("fieldname") or e["fieldtype"] for e in result]
        self.assertEqual(names[names.index("posting_date") + 1], "_custom_html")
        self.assertEqual(names[names.index("due_date") + 1], "_custom_html")
        self.assertEqual(names.count("_custom_html"), 2)
        due_block = result[names.index("due_date") + 1]["options"]
        self.assertIn("bs_date_text(doc.due_date)", due_block)
        self.assertIn('"Pay By"', due_block)

    def test_adding_twice_does_not_duplicate(self):
        once, _ = pbd.with_bs_dates(CLASSIC_LAYOUT, self.meta)
        twice, _ = pbd.with_bs_dates(once, self.meta)
        self.assertEqual(once, twice)

    def test_remove_restores_layout_and_keeps_other_html(self):
        own_html = {"fieldname": "_custom_html", "fieldtype": "HTML", "options": "<p>Thanks</p>"}
        added, _ = pbd.with_bs_dates(CLASSIC_LAYOUT + [own_html], self.meta)
        self.assertEqual(pbd.without_bs_dates(added), CLASSIC_LAYOUT + [own_html])

    def test_three_column_sections_stack_label_and_value(self):
        layout = [{"fieldtype": "Section Break"}] + [{"fieldtype": "Column Break"}, {"fieldname": "posting_date"}] * 3
        result, _ = pbd.with_bs_dates(layout, self.meta)
        self.assertIn("col-xs-12", result[3]["options"])

    def test_block_renders_bs_and_hides_when_empty(self):
        html = pbd.classic_block("posting_date", 'Bill "Date"')
        with_date = frappe.render_template(html, {"doc": frappe._dict(posting_date="2026-12-10")})
        self.assertIn(bs_date_text("2026-12-10"), with_date)
        self.assertIn("Bill &#34;Date&#34;", with_date)
        self.assertEqual(frappe.render_template(html, {"doc": frappe._dict(posting_date=None)}).strip(), "")


class TestPrintFormatActions(unittest.TestCase):
    def tearDown(self):
        frappe.db.rollback()

    def _format(self, **values):
        return frappe.get_doc(
            {
                "doctype": "Print Format",
                "name": f"NC BS Test {frappe.generate_hash(length=6)}",
                "doc_type": "Sales Invoice",
                "module": "Nepal Compliance",
                "standard": "No",
                "print_format_builder": 1,
                "format_data": json.dumps(CLASSIC_LAYOUT),
                **values,
            }
        ).insert()

    def test_add_then_remove(self):
        pf = self._format()
        self.assertEqual(pbd.add_bs_dates(pf.name), 2)
        self.assertEqual(pbd.add_bs_dates(pf.name), 2)
        saved = json.loads(frappe.db.get_value("Print Format", pf.name, "format_data"))
        self.assertEqual(sum(1 for e in saved if e.get("fieldname") == "_custom_html"), 2)
        self.assertEqual(pbd.remove_bs_dates(pf.name), 2)
        self.assertEqual(json.loads(frappe.db.get_value("Print Format", pf.name, "format_data")), CLASSIC_LAYOUT)

    def test_beta_formats_are_refused(self):
        pf = self._format(print_format_builder_beta=1, print_format_builder=0)
        self.assertRaises(frappe.ValidationError, pbd.add_bs_dates, pf.name)

    def test_formats_shipped_with_an_app_are_refused(self):
        pf = self._format()
        frappe.db.set_value("Print Format", pf.name, "standard", "Yes")
        developer_mode = frappe.conf.developer_mode
        frappe.conf.developer_mode = 0
        try:
            self.assertRaises(frappe.ValidationError, pbd.add_bs_dates, pf.name)
        finally:
            frappe.conf.developer_mode = developer_mode

    def test_needs_write_permission(self):
        pf = self._format()
        frappe.set_user("Guest")
        try:
            self.assertRaises(frappe.PermissionError, pbd.add_bs_dates, pf.name)
        finally:
            frappe.set_user("Administrator")


class TestBetaFieldTemplates(unittest.TestCase):
    def tearDown(self):
        frappe.db.rollback()

    def test_templates_for_each_date_field(self):
        pbd.sync_field_templates()
        name = "Posting Date (BS) - Sales Invoice"
        template = frappe.db.get_value("Print Format Field Template", name, ["document_type", "field", "template"], as_dict=True)
        self.assertEqual(template.document_type, "Sales Invoice")
        self.assertFalse(template.field)
        self.assertIn("bs_date_text(doc.posting_date)", template.template)

    def test_sync_is_repeatable_and_keeps_hand_edits(self):
        pbd.sync_field_templates()
        name = "Posting Date (BS) - Sales Invoice"
        frappe.db.set_value("Print Format Field Template", name, "template", "<b>mine</b>")
        before = frappe.db.count("Print Format Field Template")
        pbd.sync_field_templates()
        self.assertEqual(frappe.db.count("Print Format Field Template"), before)
        self.assertEqual(frappe.db.get_value("Print Format Field Template", name, "template"), "<b>mine</b>")

    def test_template_renders(self):
        html = pbd.field_template_html("posting_date", "Posting Date")
        out = frappe.render_template(html, {"doc": frappe._dict(posting_date="2026-12-10")})
        self.assertIn("Posting Date (BS)", out)
        self.assertNotIn("nepal_compliance", out)


if __name__ == "__main__":
    unittest.main()
