import unittest
from unittest.mock import patch

import frappe

from nepal_compliance.nepal_compliance.report.sales_register_ird import sales_register_ird


def register_row(legacy):
    """Run the Sales Register over one invoice: a van, a fixed asset, sold for Rs 500,000 + 13% VAT."""
    invoice = frappe._dict(
        invoice="SINV-1", company="ACME", posting_date="2026-12-20", stored_party_country="Nepal",
        total=500000, net_total=500000, grand_total=565000, rounded_total=565000, summary_grand_total=565000,
        total_tax=65000, stored_taxable_amount=500000, stored_item_vat_detail='{"VAN": [13.0, 65000.0]}',
    )
    item = frappe._dict(parent="SINV-1", item_code="VAN", net_amount=500000, item_tax_template="VAT")

    def get_all(doctype, **kwargs):
        return ["VAN"] if doctype == "Item" else [item]

    with patch.object(sales_register_ird, "report_permission_condition", return_value=""), patch.object(
        sales_register_ird, "use_legacy_ird_report_calculation", return_value=legacy
    ), patch.object(sales_register_ird, "get_vat_breakup", return_value={}), patch.object(
        sales_register_ird.frappe, "get_all", side_effect=get_all
    ), patch.object(sales_register_ird.frappe.db, "sql", return_value=[invoice]):
        return sales_register_ird.get_data({})[0]


class TestIrdSoldAssets(unittest.TestCase):
    def test_a_sold_fixed_asset_is_a_taxable_sale(self):
        row = register_row(legacy=False)
        self.assertEqual(row["total"], 565000)
        self.assertEqual(row["taxable_amount"], 500000)
        self.assertEqual(row["tax_amount"], 65000)

    def test_the_legacy_calculation_still_leaves_it_out(self):
        row = register_row(legacy=True)
        self.assertEqual(row["taxable_amount"], 0)
        self.assertEqual(row["tax_amount"], 0)
