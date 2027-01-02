import unittest
from unittest.mock import Mock, patch

import frappe

from nepal_compliance import taxable_summary, utils
from nepal_compliance.nepal_compliance.report.sales_register_ird import sales_register_ird


class TestTaxableSummaryCalculation(unittest.TestCase):
    @patch("nepal_compliance.utils.get_configured_vat_accounts")
    def test_non_taxable_item_flag_classifies_item_totals(self, configured):
        configured.return_value = {
            "ACME": {"purchase": "VAT Receivable", "sales": "VAT Payable"}
        }
        invoice = frappe._dict(
            doctype="Purchase Invoice",
            company="ACME",
            grand_total=32762.94,
            items=[
                frappe._dict(
                    item_code="Taxable", net_amount=4189.33, is_nontaxable_item=0
                ),
                frappe._dict(
                    item_code="Non-Taxable",
                    net_amount=28029,
                    is_nontaxable_item=1,
                ),
            ],
            taxes=[
                frappe._dict(
                    account_head="VAT Receivable",
                    tax_amount_after_discount_amount=544.61,
                    item_wise_tax_detail={"Taxable": [13, 544.61]},
                )
            ],
        )

        check = utils.set_taxable_amounts(
            invoice, None, consider_is_non_taxable_item=True
        )

        self.assertEqual(invoice.taxable_amount, 4189.33)
        self.assertEqual(invoice.non_taxable_amount, 28029)
        self.assertEqual(invoice.vat_amount, 544.61)
        self.assertFalse(check["has_vat_mismatch"])

    @patch("nepal_compliance.utils.get_configured_vat_accounts")
    def test_previous_row_vat_includes_excise_in_taxable_base(self, configured):
        configured.return_value = {
            "ACME": {"purchase": "VAT Receivable", "sales": "VAT Payable"}
        }
        invoice = frappe._dict(
            doctype="Purchase Invoice",
            company="ACME",
            grand_total=5753.9318,
            items=[
                frappe._dict(
                    item_code="Y101642",
                    net_amount=4849.5,
                    is_nontaxable_item=0,
                )
            ],
            taxes=[
                frappe._dict(
                    account_head="Import Duty",
                    charge_type="On Net Total",
                    tax_amount_after_discount_amount=0,
                    item_wise_tax_detail={"Y101642": [0, 0]},
                ),
                frappe._dict(
                    account_head="Excise",
                    charge_type="On Previous Row Total",
                    tax_amount_after_discount_amount=242.475,
                    item_wise_tax_detail={"Y101642": [5, 242.475]},
                ),
                frappe._dict(
                    account_head="VAT Receivable",
                    charge_type="On Previous Row Total",
                    tax_amount_after_discount_amount=661.9568,
                    item_wise_tax_detail={"Y101642": [13, 661.95675]},
                ),
            ],
        )

        check = utils.set_taxable_amounts(
            invoice, None, consider_is_non_taxable_item=True
        )

        self.assertEqual(invoice.taxable_amount, 5091.98)
        self.assertEqual(check["expected_vat"], 661.96)
        self.assertEqual(check["recorded_vat"], 661.96)
        self.assertFalse(check["has_vat_mismatch"])
        self.assertTrue(check["vat_on_added_taxes"])

    @patch("nepal_compliance.utils.get_configured_vat_accounts")
    def test_previous_row_vat_keeps_the_invoice_currency(self, configured):
        configured.return_value = {"ACME": {"sales": "VAT Payable"}}
        # USD 1,000 + 10% service charge + 13% VAT on both, at 143.50
        invoice = frappe._dict(
            doctype="Sales Invoice",
            company="ACME",
            currency="USD",
            conversion_rate=143.5,
            grand_total=1243,
            items=[frappe._dict(item_code="Room", net_amount=1000)],
            taxes=[
                frappe._dict(
                    account_head="Service Charge",
                    charge_type="On Net Total",
                    tax_amount_after_discount_amount=100,
                    item_wise_tax_detail={"Room": [10, 14350]},
                ),
                frappe._dict(
                    account_head="VAT Payable",
                    charge_type="On Previous Row Total",
                    tax_amount_after_discount_amount=143,
                    # ERPNext keeps the per-item tax in the company currency
                    item_wise_tax_detail={"Room": [13, 20520.5]},
                ),
            ],
        )

        check = utils.set_taxable_amounts(invoice, None, consider_is_non_taxable_item=True)

        self.assertEqual(invoice.taxable_amount, 1100)
        self.assertFalse(check["has_vat_mismatch"])

    @patch("nepal_compliance.excise._company_excise_config")
    @patch("nepal_compliance.utils.get_configured_vat_accounts")
    def test_licensed_excise_row_fills_the_excise_amount(self, configured, excise_config):
        configured.return_value = {"ACME": {"sales": "VAT Payable"}}
        for excise_account, separately, expected in (("Excise", True, 4568.07), ("Excise", False, 12.5)):
            excise_config.return_value = (excise_account, separately)
            invoice = frappe._dict(
                doctype="Sales Invoice",
                company="ACME",
                grand_total=108400.30,
                excise_amount=12.5,
                items=[frappe._dict(item_code="Beer", net_amount=91361.40, is_nontaxable_item=0)],
                taxes=[
                    frappe._dict(account_head="Excise", charge_type="On Net Total", tax_amount_after_discount_amount=4568.07),
                    frappe._dict(
                        account_head="VAT Payable",
                        charge_type="On Previous Row Total",
                        tax_amount_after_discount_amount=12470.83,
                        item_wise_tax_detail={"Beer": [13, 12470.83]},
                    ),
                ],
            )
            utils.set_taxable_amounts(invoice, None)
            with self.subTest(record_separately=separately):
                # folded excise was set by excise.py and is left as it is
                self.assertEqual(invoice.excise_amount, expected)
                self.assertEqual(invoice.taxable_amount, 95929.46)

    @patch("nepal_compliance.excise._company_excise_config", return_value=(None, False))
    @patch("nepal_compliance.utils.get_configured_vat_accounts")
    def test_discount_shows_only_the_taxable_items_share(self, configured, _excise_config):
        configured.return_value = {"ACME": {"sales": "VAT Payable"}}
        invoice = frappe._dict(
            doctype="Sales Invoice",
            company="ACME",
            grand_total=1365.30,
            items=[
                # 1000 less 100 item discount and 90 of the invoice discount
                frappe._dict(item_code="Taxable", qty=1, discount_amount=100, distributed_discount_amount=90, net_amount=810),
                # 500 less 50 of the invoice discount, kept inside its own amount
                frappe._dict(
                    item_code="Exempt", qty=1, distributed_discount_amount=50, net_amount=450, is_nontaxable_item=1
                ),
            ],
            taxes=[
                frappe._dict(
                    account_head="VAT Payable",
                    rate=13,
                    tax_amount_after_discount_amount=105.30,
                    item_wise_tax_detail={"Taxable": [13, 105.30]},
                )
            ],
        )

        utils.set_taxable_amounts(invoice, None)

        self.assertEqual(invoice.taxable_discount, 190)
        self.assertEqual(invoice.bill_subtotal, 1450)
        self.assertEqual((invoice.taxable_amount, invoice.non_taxable_amount), (810, 450))

    @patch("nepal_compliance.excise._company_excise_config", return_value=(None, False))
    @patch("nepal_compliance.utils.get_configured_vat_accounts")
    def test_discount_on_a_vat_inclusive_rate_is_shown_without_vat(self, configured, _excise_config):
        configured.return_value = {"ACME": {"sales": "VAT Payable"}}
        invoice = frappe._dict(
            doctype="Sales Invoice",
            company="ACME",
            grand_total=1017,
            items=[frappe._dict(item_code="Taxable", qty=2, discount_amount=56.5, net_amount=900)],
            taxes=[
                frappe._dict(
                    account_head="VAT Payable",
                    rate=13,
                    included_in_print_rate=1,
                    tax_amount_after_discount_amount=117,
                    item_wise_tax_detail={"Taxable": [13, 117]},
                )
            ],
        )

        utils.set_taxable_amounts(invoice, None)

        self.assertAlmostEqual(invoice.taxable_discount, 100)
        self.assertAlmostEqual(invoice.bill_subtotal, 1000)

    @patch("nepal_compliance.utils.get_configured_vat_accounts")
    def test_on_net_total_vat_does_not_include_added_taxes(self, configured):
        configured.return_value = {
            "ACME": {"purchase": "VAT Receivable", "sales": "VAT Payable"}
        }
        invoice = frappe._dict(
            doctype="Purchase Invoice",
            company="ACME",
            taxes=[
                frappe._dict(
                    account_head="VAT Receivable",
                    charge_type="On Net Total",
                )
            ],
        )

        self.assertFalse(utils.vat_charged_on_added_taxes(invoice))



def _bill(items, inclusive=False, ignore_pricing_rule=0, discount_amount=0):
    """A one-tax-row Sales Invoice; VAT is 13% of the taxable items' net amount."""
    vat = round(sum(i.net_amount for i in items if not i.get("is_nontaxable_item")) * 0.13, 2)
    return frappe._dict(
        doctype="Sales Invoice",
        company="ACME",
        ignore_pricing_rule=ignore_pricing_rule,
        discount_amount=discount_amount,
        grand_total=sum(i.net_amount for i in items) + vat,
        items=items,
        taxes=[
            frappe._dict(
                account_head="VAT Payable",
                rate=13,
                included_in_print_rate=int(inclusive),
                tax_amount_after_discount_amount=vat,
                item_wise_tax_detail={i.item_code: [13, round(i.net_amount * 0.13, 2)] for i in items if not i.get("is_nontaxable_item")},
            )
        ],
    )


@patch("nepal_compliance.excise._company_excise_config", return_value=(None, False))
@patch("nepal_compliance.utils.get_configured_vat_accounts", return_value={"ACME": {"sales": "VAT Payable"}})
class TestBillDiscount(unittest.TestCase):
    def summarise(self, bill):
        utils.set_taxable_amounts(bill, None)
        # the printed bill always reads Subtotal - Discount = Taxable + Non-Taxable
        self.assertAlmostEqual(bill.bill_subtotal - bill.taxable_discount, bill.taxable_amount + bill.non_taxable_amount)
        return bill

    def test_rate_above_the_price_list_is_not_a_negative_discount(self, *_mocks):
        # ERPNext stores discount_amount = price_list_rate - rate = -141.59 here
        for ignore_pricing_rule in (1, 0):
            with self.subTest(ignore_pricing_rule=ignore_pricing_rule):
                item = frappe._dict(item_code="A", qty=1, price_list_rate=2017.70, rate=2159.29, discount_amount=-141.59, net_amount=2159.29)
                bill = self.summarise(_bill([item], ignore_pricing_rule=ignore_pricing_rule))
                self.assertAlmostEqual(bill.taxable_discount, 0)
                self.assertAlmostEqual(bill.bill_subtotal, 2159.29)

    def test_typed_rate_below_the_price_list_is_not_a_discount(self, *_mocks):
        item = frappe._dict(item_code="A", qty=2, price_list_rate=2500, rate=2159.29, discount_amount=340.71, net_amount=4318.58)
        bill = self.summarise(_bill([item], ignore_pricing_rule=1))
        self.assertAlmostEqual(bill.taxable_discount, 0)
        self.assertAlmostEqual(bill.bill_subtotal, 4318.58)

    def test_real_item_discount_is_counted_and_vat_removed_only_when_inclusive(self, *_mocks):
        # 100 off each of 2 units, with Ignore Pricing Rule off
        exclusive = self.summarise(_bill([frappe._dict(item_code="A", qty=2, discount_amount=100, net_amount=1800)]))
        self.assertAlmostEqual(exclusive.taxable_discount, 200)
        self.assertAlmostEqual(exclusive.bill_subtotal, 2000)
        inclusive = self.summarise(
            _bill([frappe._dict(item_code="A", qty=2, discount_amount=113, net_amount=1800)], inclusive=True)
        )
        self.assertAlmostEqual(inclusive.taxable_discount, 200)
        self.assertAlmostEqual(inclusive.bill_subtotal, 2000)

    def test_additional_discount_on_an_inclusive_template_is_not_divided_again(self, *_mocks):
        # 2,480 including VAT less an Additional Discount of 100: ERPNext spreads 88.50 off the
        # VAT-exclusive net amount, so the bill reads 2,194.69 less 88.50 (not 2,184.51 less 78.31)
        item = frappe._dict(item_code="A", qty=1, rate=2194.69, discount_amount=0, distributed_discount_amount=88.50, net_amount=2106.19)
        bill = self.summarise(_bill([item], inclusive=True, discount_amount=100))
        self.assertAlmostEqual(bill.taxable_discount, 88.50)
        self.assertAlmostEqual(bill.bill_subtotal, 2194.69)

    def test_exclusive_template_with_both_discounts_is_unchanged(self, *_mocks):
        items = [
            frappe._dict(item_code="Taxable", qty=1, discount_amount=100, distributed_discount_amount=90, net_amount=810),
            frappe._dict(item_code="Exempt", qty=1, distributed_discount_amount=50, net_amount=450, is_nontaxable_item=1),
        ]
        bill = self.summarise(_bill(items, discount_amount=140))
        self.assertAlmostEqual(bill.taxable_discount, 190)
        self.assertAlmostEqual(bill.bill_subtotal, 1450)



class TestBillTotalRounding(unittest.TestCase):
    def test_bill_total_follows_the_rounded_total(self):
        # 1,628.32 + 13% VAT = 1,840.0016; ERPNext's Rounded Total and the amount in words are 1,840
        order = frappe._dict(doctype="Sales Order", currency="NPR", grand_total=1840.0016, rounded_total=1840, disable_rounded_total=0)
        utils.set_bill_total(order)
        self.assertEqual(order.summary_grand_total, 1840)

    def test_bill_total_stays_exact_with_rounding_disabled(self):
        # ERPNext leaves Rounded Total at 0 when rounding is disabled
        order = frappe._dict(doctype="Sales Order", currency="NPR", grand_total=1840.0016, rounded_total=0, disable_rounded_total=1)
        utils.set_bill_total(order)
        self.assertEqual(order.summary_grand_total, 1840.0016)

    @patch("nepal_compliance.utils.get_tds_amount", return_value=15.01)
    def test_purchase_bill_is_rounded_before_withholding(self, _tds):
        # bill 1,130.38 less 15.01 TDS: ERPNext rounds the 1,115.37 it pays, the bill rounds to 1,130
        invoice = frappe._dict(doctype="Purchase Invoice", currency="NPR", grand_total=1115.37, rounded_total=1115, disable_rounded_total=0)
        utils.set_bill_total(invoice)
        self.assertEqual(invoice.summary_grand_total, 1130)

class TestSelectableTaxableSummary(unittest.TestCase):
    def test_refresh_endpoints_are_post_only(self):
        allowed = frappe.allowed_http_methods_for_whitelisted_func
        self.assertEqual(
            allowed[taxable_summary.preview_taxable_summary_refresh], ["POST"]
        )
        self.assertEqual(
            allowed[taxable_summary.apply_taxable_summary_refresh], ["POST"]
        )
        self.assertEqual(
            allowed[taxable_summary.download_taxable_summary_csv], ["POST"]
        )

    @patch("nepal_compliance.taxable_summary.frappe.db.commit")
    @patch("nepal_compliance.taxable_summary._apply_change")
    @patch("nepal_compliance.taxable_summary._compute_refresh_row")
    @patch("nepal_compliance.taxable_summary._iter_invoice_rows")
    def test_apply_updates_only_selected_invoice(
        self, iter_rows, compute, apply_change, _commit
    ):
        selected_row = frappe._dict(name="PINV-1")
        other_row = frappe._dict(name="PINV-2")
        iter_rows.return_value = iter(
            [
                ("Purchase Invoice", selected_row),
                ("Purchase Invoice", other_row),
            ]
        )
        change = {"calculation_check": {"has_vat_mismatch": False}}
        compute.return_value = ("changed", change)

        result = taxable_summary._run_apply(
            "2026-01-01",
            "2026-12-31",
            [{"doctype": "Purchase Invoice", "name": "PINV-1"}],
            True,
        )

        compute.assert_called_once_with("Purchase Invoice", selected_row, True)
        apply_change.assert_called_once_with(change)
        self.assertEqual(result["updated"], 1)

    def test_csv_contains_selected_preview_row(self):
        data = taxable_summary.taxable_summary_csv_data(
            [
                {
                    "document_type": "Purchase Invoice",
                    "name": "YTPI-1",
                    "posting_date": "2026-08-24",
                    "company": "ACME",
                    "old_taxable_amount": 4849.5,
                    "new_taxable_amount": 5091.98,
                    "old_non_taxable_amount": 0,
                    "new_non_taxable_amount": 0,
                    "old_vat_amount": 661.96,
                    "new_vat_amount": 661.96,
                    "old_summary_grand_total": 5753.93,
                    "new_summary_grand_total": 5753.93,
                    "would_change": True,
                    "vat_on_added_taxes": True,
                    "calculation_check": {
                        "expected_vat": 661.96,
                        "recorded_vat": 661.96,
                        "vat_difference": 0,
                        "has_vat_mismatch": False,
                    },
                }
            ]
        )

        self.assertEqual(data[0], taxable_summary.TAXABLE_SUMMARY_CSV_COLUMNS)
        self.assertEqual(data[1][1], "YTPI-1")
        self.assertEqual(data[1][13], "Includes added taxes")
        self.assertEqual(data[1][17], "OK")
        self.assertEqual(data[0][-1], "Tags")

    @patch("nepal_compliance.taxable_summary.frappe.get_doc")
    @patch("nepal_compliance.taxable_summary.frappe.db.set_value")
    def test_vat_mismatch_adds_error_tag_and_comment(self, _set_value, get_doc):
        doc = Mock()
        get_doc.return_value = doc
        change = {
            "doctype": "Sales Invoice",
            "name": "YTCN-1",
            "old_taxable_amount": 1663.7,
            "new_taxable_amount": 1796.44,
            "old_non_taxable_amount": 132.74,
            "new_non_taxable_amount": 0,
            "old_vat_amount": 216.28,
            "new_vat_amount": 216.28,
            "old_summary_grand_total": 2012.72,
            "new_summary_grand_total": 2012.72,
            "summary_grand_total": 2012.72,
            "item_vat_detail": None,
            "calculation_check": {
                "expected_vat": 233.54,
                "recorded_vat": 216.28,
                "vat_difference": -17.26,
                "has_vat_mismatch": True,
            },
        }

        taxable_summary._apply_change(change)

        doc.add_tag.assert_called_once_with("VAT Accounting Error")
        comments = [call.args[1] for call in doc.add_comment.call_args_list]
        self.assertTrue(any("VAT Accounting Error" in text for text in comments))
        self.assertTrue(any("accounting has 216.28" in text for text in comments))

    @patch("nepal_compliance.taxable_summary.frappe.db.commit")
    @patch("nepal_compliance.taxable_summary._flag_invoice")
    @patch("nepal_compliance.taxable_summary._apply_change")
    @patch("nepal_compliance.taxable_summary._compute_refresh_row")
    @patch("nepal_compliance.taxable_summary._iter_invoice_rows")
    def test_warning_only_invoice_is_tagged_without_summary_write(
        self, iter_rows, compute, apply_change, flag_invoice, _commit
    ):
        row = frappe._dict(name="YTCN-1")
        iter_rows.return_value = iter([("Sales Invoice", row)])
        change = {
            "would_change": False,
            "calculation_check": {"has_vat_mismatch": True},
        }
        compute.return_value = ("warning", change)

        result = taxable_summary._run_apply(
            "2026-01-01",
            "2026-12-31",
            [{"doctype": "Sales Invoice", "name": "YTCN-1"}],
            True,
        )

        apply_change.assert_not_called()
        flag_invoice.assert_called_once_with(change)
        self.assertEqual(result["updated"], 1)
        self.assertEqual(result["calculation_warnings"], 1)

    def test_paisa_taxable_difference_is_ignored(self):
        old = frappe._dict(
            taxable_amount=681.41,
            non_taxable_amount=0,
            vat_amount=88.58,
            summary_grand_total=770,
        )
        new = frappe._dict(
            taxable_amount=681.42,
            non_taxable_amount=0,
            vat_amount=88.58,
            summary_grand_total=770,
        )

        self.assertFalse(
            taxable_summary._figures_changed(old, new, disable_rounded_total=1)
        )

    def test_sub_rupee_bill_total_difference_is_ignored(self):
        old = frappe._dict(
            taxable_amount=35690,
            non_taxable_amount=0,
            vat_amount=4639.7,
            summary_grand_total=40330,
        )
        new = frappe._dict(
            taxable_amount=35690,
            non_taxable_amount=0,
            vat_amount=4639.7,
            summary_grand_total=40329.7,
        )

        self.assertFalse(
            taxable_summary._figures_changed(old, new, disable_rounded_total=0)
        )

    def test_real_taxable_change_is_not_ignored(self):
        old = frappe._dict(
            taxable_amount=4849.5,
            non_taxable_amount=0,
            vat_amount=661.96,
            summary_grand_total=5753.93,
        )
        new = frappe._dict(
            taxable_amount=5091.98,
            non_taxable_amount=0,
            vat_amount=661.96,
            summary_grand_total=5753.93,
        )

        self.assertTrue(
            taxable_summary._figures_changed(old, new, disable_rounded_total=0)
        )

VAT_ACCOUNTS = {"ACME": {"sales": "VAT Payable"}}
STORED = frappe._dict(taxable_amount=1000, non_taxable_amount=0, vat_amount=130, summary_grand_total=1130, bill_subtotal=1000, taxable_discount=0)


@patch.object(taxable_summary, "get_configured_vat_accounts", return_value=VAT_ACCOUNTS)
class TestClassify(unittest.TestCase):
    def tags(self, stored=None, check=None, **recomputed):
        row = frappe._dict(STORED, **(stored or {}))
        doc = frappe._dict(STORED, doctype="Sales Invoice", company="ACME", items=[], taxes=[], total_taxes_and_charges=130)
        doc.update(recomputed)
        return taxable_summary._classify(row, doc, check)

    def test_each_cause_gets_its_tag(self, _vat):
        inclusive = [frappe._dict(account_head="VAT Payable", included_in_print_rate=1)]
        cases = {
            "VAT Accounting Error": self.tags(check={"has_vat_mismatch": True}),
            "Bill Summary Missing": self.tags(stored={"taxable_amount": 0, "vat_amount": None, "bill_subtotal": 0}),
            "Negative Discount": self.tags(stored={"taxable_discount": -141.59, "bill_subtotal": 858.41}),
            "Price Gap as Discount": self.tags(
                stored={"taxable_discount": 681.42}, ignore_pricing_rule=1, items=[frappe._dict(discount_amount=340.71)]
            ),
            "Discount VAT Removed Twice": self.tags(stored={"taxable_discount": 78.32}, taxes=inclusive, discount_amount=100, taxable_discount=88.50),
            "Taxable Split Changed": self.tags(taxable_amount=900, non_taxable_amount=100),
            "Bill Summary Corrected": self.tags(summary_grand_total=1140),
        }
        for tag, tags in cases.items():
            with self.subTest(tag=tag):
                self.assertEqual(tags, [tag])

    def test_a_document_can_get_several_tags_and_unchanged_gets_none(self, _vat):
        self.assertEqual(
            self.tags(stored={"taxable_discount": -141.59}, check={"has_vat_mismatch": True}, taxable_amount=900, non_taxable_amount=100),
            ["VAT Accounting Error", "Negative Discount", "Taxable Split Changed"],
        )
        self.assertEqual(self.tags(), [])


@patch("nepal_compliance.taxable_summary.frappe.db.commit")
@patch("nepal_compliance.taxable_summary.frappe.has_permission", return_value=True)
@patch.object(taxable_summary, "get_configured_vat_accounts", return_value=VAT_ACCOUNTS)
@patch("nepal_compliance.utils.get_configured_vat_accounts", return_value=VAT_ACCOUNTS)
class TestSalesOrderRecompute(unittest.TestCase):
    @patch("nepal_compliance.taxable_summary.frappe.get_all", return_value=[])
    def test_sales_orders_are_read_by_order_date(self, get_all, *_mocks):
        list(taxable_summary._iter_invoice_rows("2023-11-01", "2026-09-30"))
        order = next(c.kwargs for c in get_all.call_args_list if c.args[0] == "Sales Order")
        self.assertIn("transaction_date", order["filters"])
        self.assertIn("transaction_date as posting_date", order["fields"])
        self.assertNotIn("is_return", order["fields"])

    @patch("nepal_compliance.taxable_summary.frappe.db.set_value")
    @patch("nepal_compliance.taxable_summary.frappe.get_doc")
    @patch("nepal_compliance.taxable_summary._iter_invoice_rows")
    def test_an_order_without_a_summary_is_previewed_and_applied(self, iter_rows, get_doc, set_value, *_mocks):
        # stored before the summary fields existed: taxes, but nothing in the summary
        row = frappe._dict(name="SO-1", company="ACME", posting_date="2025-01-01", taxable_amount=0, vat_amount=0)
        order = frappe._dict(
            doctype="Sales Order", company="ACME", total_taxes_and_charges=130, grand_total=1130, add_tag=Mock(), add_comment=Mock(),
            items=[frappe._dict(item_code="A", qty=1, net_amount=1000)],
            taxes=[frappe._dict(account_head="VAT Payable", rate=13, tax_amount_after_discount_amount=130, item_wise_tax_detail={"A": [13, 130]})],
        )
        get_doc.return_value = order
        iter_rows.side_effect = lambda *_args: iter([("Sales Order", row)])

        preview = taxable_summary._scan_changes("2025-01-01", "2025-01-31")
        change = preview["changes"][0]
        self.assertEqual(preview["sales_order_changed"], 1)
        self.assertEqual((change["document_type"], change["tags"]), ("Sales Order", ["Bill Summary Missing"]))
        self.assertEqual((change["old_taxable_amount"], change["new_taxable_amount"], change["new_bill_subtotal"]), (0, 1000, 1000))

        result = taxable_summary._run_apply("2025-01-01", "2025-01-31", [{"doctype": "Sales Order", "name": "SO-1"}])
        self.assertEqual(result["updated"], 1)
        written = set_value.call_args.args[2]
        self.assertEqual((written["taxable_amount"], written["bill_subtotal"], written["taxable_discount"]), (1000, 1000, 0))
        order.add_tag.assert_called_once_with("Bill Summary Missing")
        self.assertIn("Tags: Bill Summary Missing", order.add_comment.call_args.args[1])


class TestLegacyIrdReportCalculation(unittest.TestCase):
    @patch("nepal_compliance.utils.frappe.get_cached_doc")
    def test_setting_enables_legacy_calculation(self, get_settings):
        get_settings.return_value = frappe._dict(
            use_legacy_ird_report_calculation=1
        )

        self.assertTrue(utils.use_legacy_ird_report_calculation())

    def test_legacy_exemption_matches_ee01aef(self):
        plain_item = frappe._dict(is_nontaxable_item=0, item_tax_template=None)
        templated_item = frappe._dict(
            is_nontaxable_item=0, item_tax_template="VAT Taxable"
        )
        flagged_item = frappe._dict(
            is_nontaxable_item=1, item_tax_template="VAT Taxable"
        )

        self.assertTrue(utils.legacy_ird_item_is_exempt(plain_item, 0))
        self.assertFalse(utils.legacy_ird_item_is_exempt(templated_item, 0))
        self.assertTrue(utils.legacy_ird_item_is_exempt(flagged_item, 130))

    def test_legacy_tax_is_allocated_proportionally(self):
        allocated = utils.allocate_legacy_ird_tax((600, 300, 100), 130)

        self.assertEqual(allocated, (78, 39, 13))

    @patch.object(sales_register_ird, "report_permission_condition", return_value="")
    @patch.object(sales_register_ird, "use_legacy_ird_report_calculation", return_value=True)
    @patch.object(sales_register_ird, "get_vat_breakup", return_value={})
    @patch.object(sales_register_ird, "resolve_ird_country", return_value="Singapore")
    @patch.object(sales_register_ird, "is_foreign_country", return_value=True)
    @patch.object(sales_register_ird.frappe.db, "sql")
    @patch.object(sales_register_ird.frappe, "get_all")
    def test_legacy_sales_report_keeps_zero_tax_export_exempt(
        self, get_all, sql, _foreign, _country, _breakup, _legacy, _permission
    ):
        sql.return_value = [
            frappe._dict(
                invoice="SINV-EXPORT",
                company="ACME",
                customer_name="Foreign Customer",
                invoice_pan=None,
                customer_tax_id=None,
                net_total=1000,
                total=1000,
                rounded_total=1000,
                grand_total=1000,
                total_tax=0,
                stored_taxable_amount=0,
                stored_item_vat_detail=None,
                customs_declaration_number=None,
                customs_declaration_date_bs=None,
                posting_date="2026-07-23",
            )
        ]
        get_all.side_effect = [
            [
                frappe._dict(
                    parent="SINV-EXPORT",
                    item_code="Service Export",
                    item_name="Service Export",
                    net_amount=1000,
                    is_nontaxable_item=0,
                    item_tax_template=None,
                )
            ],
            [],
        ]

        row = sales_register_ird.get_data({})[0]

        self.assertEqual(row["tax_exempt"], 1000)
        self.assertEqual(row["taxable_amount"], 0)
        self.assertEqual(row["tax_amount"], 0)



class TestVatFreeItemKeys(unittest.TestCase):
    def test_items_without_vat_in_the_stored_map_are_vat_free(self):
        invoice = frappe._dict(
            item_vat_detail='{"Taxable": [13, 130], "Exempt": [0, 0], "Legacy": 26}',
            items=[
                frappe._dict(item_code="Taxable"),
                frappe._dict(item_code="Exempt"),
                frappe._dict(item_code="Legacy"),  # bare amount, as written before rates were stored
                frappe._dict(item_code=None, item_name="Not In Map"),
            ],
        )

        self.assertEqual(utils.vat_free_item_keys(invoice), ["Exempt", "Not In Map"])

    def test_no_stored_map_marks_nothing(self):
        self.assertEqual(utils.vat_free_item_keys(frappe._dict(items=[frappe._dict(item_code="A")])), [])


if __name__ == "__main__":
    unittest.main()
