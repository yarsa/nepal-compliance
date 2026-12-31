import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase, change_settings
from frappe.utils import flt

from nepal_compliance.ird_checks import check_amounts, decorate_rows
from nepal_compliance.nepal_compliance.report.purchase_register_ird import purchase_register_ird
from nepal_compliance.nepal_compliance.report.purchase_return_register_ird import purchase_return_register_ird
from nepal_compliance.nepal_compliance.report.sales_register_ird import sales_register_ird
from nepal_compliance.nepal_compliance.report.sales_return_register_ird import sales_return_register_ird

COMPANY = "_Test IRD Register Currency"
RATE = 143.5
FILTERS = {"company": COMPANY, "from_nepali_date": "2026-12-01", "to_nepali_date": "2026-12-31"}


def make_invoice(doctype, net, vat_rate=0, is_return=0, country="Germany"):
    """Store a submitted USD invoice with one item, as ERPNext saves it, without its ledgers."""
    net = -net if is_return else net
    vat = net * vat_rate / 100
    invoice = frappe.get_doc(
        {
            "doctype": doctype,
            "name": frappe.generate_hash(length=12),
            "company": COMPANY,
            "docstatus": 1,
            "is_return": is_return,
            "posting_date": "2026-12-20",
            "currency": "USD",
            "conversion_rate": RATE,
            "total": net,
            "base_total": net * RATE,
            "net_total": net,
            "base_net_total": net * RATE,
            "grand_total": net + vat,
            "base_grand_total": (net + vat) * RATE,
            "summary_grand_total": net + vat,
            "total_taxes_and_charges": vat,
            "base_total_taxes_and_charges": vat * RATE,
            "taxable_amount": net if vat else 0,
            "non_taxable_amount": 0 if vat else net,
            "vat_amount": vat,
            # ERPNext keeps the per-item tax in the company currency
            "item_vat_detail": json.dumps({"TEA": [vat_rate, vat * RATE]} if vat else {}),
            "ird_party_country": country,
        }
    )
    invoice.db_insert()
    frappe.get_doc(
        {
            "doctype": f"{doctype} Item",
            "name": frappe.generate_hash(length=12),
            "parent": invoice.name,
            "parenttype": doctype,
            "parentfield": "items",
            "docstatus": 1,
            "item_code": "TEA",
            "item_name": "TEA",
            "qty": -1 if is_return else 1,
            "net_amount": net,
            "base_net_amount": net * RATE,
        }
    ).db_insert()
    return invoice.name


class TestIrdRegisterCurrency(FrappeTestCase):
    """The registers' columns are in rupees, so a foreign currency invoice is shown at its exchange rate."""

    def row(self, report, name):
        with patch.object(frappe, "msgprint"):  # the test company has no VAT account
            return next(r for r in report.get_data(FILTERS) if r.get("invoice_name") == name)

    def test_export_is_shown_in_rupees(self):
        row = self.row(sales_register_ird, make_invoice("Sales Invoice", 1000))
        self.assertEqual(row["total"], 143500)
        self.assertEqual(row["Value of Exported Goods or Services"], 143500)

    def test_exempt_sale_is_shown_in_rupees(self):
        row = self.row(sales_register_ird, make_invoice("Sales Invoice", 1000, country="Nepal"))
        self.assertEqual(row["tax_exempt"], 143500)

    def test_sales_return_is_shown_in_rupees(self):
        row = self.row(sales_return_register_ird, make_invoice("Sales Invoice", 1000, is_return=1))
        self.assertEqual(row["total"], 143500)
        self.assertEqual(row["tax_exempt"], 143500)
        with patch.object(frappe, "msgprint"):
            totals = [r for r in sales_return_register_ird.get_data(FILTERS) if not r.get("invoice")]
        self.assertEqual([r["total"] for r in totals], [143500, 143500])  # the invoice's own total and the grand total

    def test_import_total_matches_its_taxable_amount_and_vat(self):
        with patch.object(purchase_register_ird, "resolve_ird_fiscal_year_start", return_value=None):
            row = self.row(purchase_register_ird, make_invoice("Purchase Invoice", 2000, vat_rate=13))
        self.assertEqual(row["taxable_import_non_capital_amount"], 287000)
        self.assertEqual(row["taxable_import_non_capital_tax"], 37310)
        self.assertEqual(row["total"], 287000 + 37310)

    def test_import_return_total_matches_its_taxable_amount_and_vat(self):
        row = self.row(purchase_return_register_ird, make_invoice("Purchase Invoice", 2000, vat_rate=13, is_return=1))
        self.assertEqual(row["total"], 287000 + 37310)
        self.assertEqual(row["taxable_import_non_capital_amount"], 287000)

    def test_legacy_calculation_keeps_the_invoice_currency(self):
        registers = (
            (sales_register_ird, "Sales Invoice", 0, 1130),
            (sales_return_register_ird, "Sales Invoice", 1, 1000),  # one row per item, without VAT
            (purchase_register_ird, "Purchase Invoice", 0, 1130),
            (purchase_return_register_ird, "Purchase Invoice", 1, 1130),
        )
        # another test adds up every return in the period
        frappe.db.savepoint("legacy")
        self.addCleanup(frappe.db.rollback, save_point="legacy")
        settings = {"use_legacy_ird_report_calculation": 1, "enable_total_amount_check": 1}
        with change_settings("Nepal Compliance Settings", settings), patch.object(
            purchase_register_ird, "resolve_ird_fiscal_year_start", return_value=None
        ):
            for report, doctype, is_return, total in registers:
                with self.subTest(report=report.__name__.rsplit(".", 1)[-1]):
                    name = make_invoice(doctype, 1000, vat_rate=13, is_return=is_return, country="Nepal")
                    row = self.row(report, name)
                    self.assertEqual((row["total"], row["taxable_amount"], row["tax_amount"]), (total, 1000, 130))
                    if not is_return:
                        self.assertNotIn("total_mismatch", decorate_rows([row], doctype)[0]["compliance_error_codes"])

    def test_total_check_compares_in_the_invoice_currency(self):
        context = frappe._dict(
            conversion_rate=RATE, summary_grand_total=2260, disable_rounded_total=1,
            check_taxable_amount=287000, check_non_taxable_amount=0, check_vat_amount=37310,
        )
        settings = {"enable_total_amount_check": 1, "enable_vat_amount_check": 1}
        self.assertEqual(check_amounts(context, settings), [])
        context.summary_grand_total = 2200
        self.assertEqual([e["code"] for e in check_amounts(context, settings)], ["total_mismatch"])

    def test_total_check_allows_base_rounding_when_rate_is_below_one(self):
        context = frappe._dict(
            conversion_rate=0.09, summary_grand_total=100.04, disable_rounded_total=1,
            check_taxable_amount=0, check_non_taxable_amount=9.0, check_vat_amount=0,
        )
        settings = {"enable_total_amount_check": 1, "enable_vat_amount_check": 0}
        self.assertEqual(check_amounts(context, settings), [])
        context.summary_grand_total = 101.0
        self.assertEqual([e["code"] for e in check_amounts(context, settings)], ["total_mismatch"])

    def test_total_check_allows_per_item_base_rounding(self):
        # ten items of INR 3.04 round to 4.86 NPR each, summing to 48.60 instead of 48.64
        amounts = [3.04] * 10
        context = frappe._dict(
            conversion_rate=1.6, summary_grand_total=sum(amounts), disable_rounded_total=1, item_count=len(amounts),
            check_taxable_amount=0, check_non_taxable_amount=sum(flt(a * 1.6, 2) for a in amounts), check_vat_amount=0,
        )
        settings = {"enable_total_amount_check": 1, "enable_vat_amount_check": 0}
        self.assertEqual(check_amounts(context, settings), [])
        context.summary_grand_total = 30.45
        self.assertEqual([e["code"] for e in check_amounts(context, settings)], ["total_mismatch"])

    def test_total_check_allows_whole_unit_rounding_across_half_boundary(self):
        # 9 * 3.04 + 3.15 = 30.51 rounds to 31, while base amounts sum to 48.78 (48.78 / 1.6 = 30.4875)
        settings = {"enable_total_amount_check": 1, "enable_vat_amount_check": 0}
        for sign in (1, -1):
            amounts = [sign * 3.04] * 9 + [sign * 3.15]
            base_total = sum(flt(a * 1.6, 2) for a in amounts)
            context = frappe._dict(
                conversion_rate=1.6, summary_grand_total=sign * 31, disable_rounded_total=0, item_count=len(amounts),
                check_taxable_amount=0, check_non_taxable_amount=base_total, check_vat_amount=0,
            )
            self.assertEqual(check_amounts(context, settings), [])

            context.summary_grand_total = sign * 32
            self.assertEqual([e["code"] for e in check_amounts(context, settings)], ["total_mismatch"])

            context.disable_rounded_total = 1
            context.summary_grand_total = sign * 31
            self.assertEqual([e["code"] for e in check_amounts(context, settings)], ["total_mismatch"])
