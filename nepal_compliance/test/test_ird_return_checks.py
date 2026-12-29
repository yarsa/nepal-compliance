import unittest
from unittest.mock import patch

import frappe

from nepal_compliance import ird_return_checks


class TestIrdReturnChecks(unittest.TestCase):
    def setUp(self):
        self.source = frappe._dict(
            name="SINV-1",
            customer="CUST-1",
            company="ACME",
            currency="NPR",
            conversion_rate=1,
        )
        self.note = frappe._dict(
            name="CN-1",
            customer="CUST-1",
            company="ACME",
            currency="NPR",
            conversion_rate=1,
            taxable_amount=-400,
            non_taxable_amount=0,
            vat_amount=-52,
            summary_grand_total=-452,
        )
        self.source_item = frappe._dict(
            name="SOURCE-ROW",
            parent="SINV-1",
            item_code="Item",
            uom="Nos",
            qty=10,
            rate=100,
            net_rate=100,
            net_amount=1000,
            item_tax_template="Nepal Tax",
        )
        self.note_item = frappe._dict(
            name="RETURN-ROW",
            parent="CN-1",
            item_code="Item",
            uom="Nos",
            qty=-4,
            rate=100,
            net_rate=100,
            net_amount=-400,
            item_tax_template="Nepal Tax",
            sales_invoice_item="SOURCE-ROW",
        )

    def test_valid_partial_credit_note_matches(self):
        differences = ird_return_checks._compare_pair(
            "Sales Invoice",
            self.note,
            self.source,
            {"SINV-1": [self.source_item], "CN-1": [self.note_item]},
            "sales_invoice_item",
            {("SINV-1", "SOURCE-ROW"): 130, ("CN-1", "RETURN-ROW"): -52},
        )

        self.assertEqual(differences, [])

    def test_renamed_tax_template_with_same_vat_matches(self):
        # a credit note made after the legacy template was renamed to the side-specific one
        self.note_item.item_tax_template = "Nepal Tax (Sales - 13%)"

        differences = ird_return_checks._compare_pair(
            "Sales Invoice",
            self.note,
            self.source,
            {"SINV-1": [self.source_item], "CN-1": [self.note_item]},
            "sales_invoice_item",
            {("SINV-1", "SOURCE-ROW"): 130, ("CN-1", "RETURN-ROW"): -52},
        )

        self.assertEqual(differences, [])

    def test_renamed_tax_template_with_different_vat_is_reported(self):
        self.note_item.item_tax_template = "Nepal Tax (Sales - 13%)"

        differences = ird_return_checks._compare_pair(
            "Sales Invoice",
            self.note,
            self.source,
            {"SINV-1": [self.source_item], "CN-1": [self.note_item]},
            "sales_invoice_item",
            {("SINV-1", "SOURCE-ROW"): 130, ("CN-1", "RETURN-ROW"): 0},
        )

        self.assertTrue(any("VAT treatment differs" in text for text in differences))
        self.assertFalse(any("Item Tax Template" in text for text in differences))

    def test_rate_and_proportional_total_mismatch_are_reported(self):
        self.note_item.rate = 110
        self.note.summary_grand_total = -500

        differences = ird_return_checks._compare_pair(
            "Sales Invoice",
            self.note,
            self.source,
            {"SINV-1": [self.source_item], "CN-1": [self.note_item]},
            "sales_invoice_item",
            {("SINV-1", "SOURCE-ROW"): 130, ("CN-1", "RETURN-ROW"): -52},
        )

        self.assertTrue(any("Rate differs" in text for text in differences))
        self.assertTrue(any("Summary Grand Total" in text for text in differences))

    def test_rounded_bill_total_is_proportional_within_its_rounding(self):
        compare = lambda: ird_return_checks._compare_pair(
            "Sales Invoice",
            self.note,
            self.source,
            {"SINV-1": [self.source_item], "CN-1": [self.note_item]},
            "sales_invoice_item",
            {("SINV-1", "SOURCE-ROW"): 130, ("CN-1", "RETURN-ROW"): -52},
        )
        # the exact sum is 452; a Bill Total 0.40 off it is allowed when the note rounded by 0.40...
        self.note.summary_grand_total, self.note.rounding_adjustment = -452.4, 0.4
        self.assertEqual(compare(), [])
        # ...but not a gap larger than the note's own rounding
        self.note.summary_grand_total = -453
        self.assertTrue(any("Summary Grand Total" in text for text in compare()))

    def test_unlinked_item_is_reported(self):
        self.note_item.sales_invoice_item = None

        differences = ird_return_checks._compare_pair(
            "Sales Invoice",
            self.note,
            self.source,
            {"SINV-1": [self.source_item], "CN-1": [self.note_item]},
            "sales_invoice_item",
            {},
        )

        self.assertTrue(any("not linked" in text for text in differences))

    def test_unconfigured_vat_skips_treatment_and_totals(self):
        differences = ird_return_checks._compare_pair(
            "Sales Invoice",
            self.note,
            self.source,
            {"SINV-1": [self.source_item], "CN-1": [self.note_item]},
            "sales_invoice_item",
            {},
            {"SINV-1": False, "CN-1": False},
        )

        self.assertEqual(differences, [])

    def test_configured_empty_vat_still_checks_totals(self):
        differences = ird_return_checks._compare_pair(
            "Sales Invoice",
            self.note,
            self.source,
            {"SINV-1": [self.source_item], "CN-1": [self.note_item]},
            "sales_invoice_item",
            {},
            {"SINV-1": True, "CN-1": True},
        )

        self.assertTrue(any("not proportional" in text for text in differences))

    def test_item_vat_preserves_configuration_state(self):
        docs = {
            "SINV-1": frappe._dict(name="SINV-1", company="ACME"),
            "CN-1": frappe._dict(name="CN-1", company="ACME"),
        }
        items = {"SINV-1": [self.source_item], "CN-1": [self.note_item]}
        breakup = {
            "SINV-1": {"item_vat": {"Item": 130}, "total_vat": 130, "configured": False},
            "CN-1": {"item_vat": {}, "total_vat": 0.0, "configured": False},
        }

        with patch(
            "nepal_compliance.ird_return_checks.get_vat_breakup",
            return_value=breakup,
        ):
            item_vat, configured = ird_return_checks._item_vat(
                "Sales Invoice", docs, items
            )

        self.assertFalse(configured["SINV-1"])
        self.assertFalse(configured["CN-1"])
        self.assertIn(("SINV-1", "SOURCE-ROW"), item_vat)

    def test_foreign_currency_credit_note_matches(self):
        for doc in (self.source, self.note):
            doc.update(currency="USD", conversion_rate=143.5)
        docs = {"SINV-1": self.source, "CN-1": self.note}
        items = {"SINV-1": [self.source_item], "CN-1": [self.note_item]}
        # get_vat_breakup returns the company currency
        breakup = {
            "SINV-1": {"item_vat": {"Item": 130 * 143.5}, "configured": True},
            "CN-1": {"item_vat": {"Item": -52 * 143.5}, "configured": True},
        }

        with patch("nepal_compliance.ird_return_checks.get_vat_breakup", return_value=breakup):
            item_vat, configured = ird_return_checks._item_vat("Sales Invoice", docs, items)

        self.assertEqual(
            ird_return_checks._compare_pair(
                "Sales Invoice", self.note, self.source, items, "sales_invoice_item", item_vat, configured
            ),
            [],
        )

    @patch("nepal_compliance.ird_return_checks.frappe.get_all", return_value=[])
    def test_manual_items_load_item_name_for_vat_allocation(self, get_all):
        ird_return_checks._items("Sales Invoice", ["SINV-1"])

        self.assertIn("item_name", get_all.call_args.kwargs["fields"])


if __name__ == "__main__":
    unittest.main()
