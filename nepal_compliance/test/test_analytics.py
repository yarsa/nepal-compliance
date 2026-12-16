import unittest
from datetime import date
from unittest.mock import patch

import frappe

from nepal_compliance import analytics


def company_and_year():
    company = frappe.get_all("Company", pluck="name", limit=1)[0]
    years = frappe.get_all(
        "Fiscal Year", filters={"year_start_date": ["between", ["2000-01-01", "2035-12-31"]]},
        pluck="name", order_by="year_start_date desc", limit=1,
    )
    if not years:
        raise unittest.SkipTest("No fiscal year inside the BS calendar range")
    return company, years[0]


class TestAnalytics(unittest.TestCase):
    def test_period_is_split_into_bs_months(self):
        period = analytics.Period("X", "2026-07-17", "2027-07-16")
        self.assertEqual(len(period.labels), 12)
        self.assertEqual((period.labels[0], period.labels[-1]), ("Shrawan 2083", "Ashadh 2084"))
        self.assertEqual(period.month_of(date(2026, 8, 16)), 0)
        self.assertEqual(period.month_of(date(2026, 8, 17)), 1)
        self.assertIsNone(period.month_of(date(2027, 7, 17)))

    def test_monthly_totals_follow_bs_months(self):
        period = analytics.Period("X", "2026-07-17", "2027-07-16")
        rows = [
            frappe._dict(day=date(2026, 7, 20), v0=100),
            frappe._dict(day=date(2026, 8, 16), v0=50),
            frappe._dict(day=date(2026, 8, 17), v0=7),
        ]
        with patch.object(analytics.frappe, "get_list", return_value=rows):
            series = analytics.monthly(period, "Sales Invoice", ["sum(base_net_total)"], [])
        self.assertEqual(series[0][:3], [150, 7, 0])

    def test_vat_is_converted_to_company_currency(self):
        self.assertEqual(analytics.in_base("vat_amount"), "sum(vat_amount * conversion_rate)")
        rows = [frappe._dict(conversion_rate=1, v0=10), frappe._dict(conversion_rate=133.5, v0=2)]
        with patch.object(analytics.frappe, "get_list", return_value=rows) as get_list:
            self.assertEqual(analytics.total("Sales Invoice", analytics.in_base("vat_amount"), []), 277)
        fields = get_list.call_args.kwargs["fields"]
        self.assertIn({"SUM": "vat_amount", "as": "v0"}, fields)
        self.assertEqual(get_list.call_args.kwargs["group_by"], "conversion_rate")

    def test_month_ranges_cover_the_period(self):
        period = analytics.Period("X", "2026-07-17", "2027-07-16")
        ranges = period.month_ranges()
        self.assertEqual(ranges[0], (date(2026, 7, 17), date(2026, 8, 16)))
        self.assertEqual(ranges[-1][1], date(2027, 7, 16))

    def test_vat_cards_show_company_currency(self):
        company = frappe.get_all("Company", pluck="name", limit=1)[0]
        currency = frappe.get_cached_value("Company", company, "default_currency")
        expected = frappe.utils.fmt_money(1234.5, precision=0, currency=currency)
        for filters in (None, "[]", {"company": company}):
            with (
                patch.object(analytics.frappe.defaults, "get_user_default", return_value=company),
                patch.object(analytics, "total", return_value=1234.5),
            ):
                self.assertEqual(analytics.output_vat_this_month(filters), expected)
                self.assertEqual(analytics.input_vat_this_month(filters), expected)

    def test_dashboard_queries_run_on_a_real_site(self):
        company, fiscal_year = company_and_year()
        data = analytics.get_dashboard(company, fiscal_year)
        titles = [s["title"] for s in data["sections"]]
        self.assertIn("Sales", titles)
        self.assertIn("Compliance", titles)
        for section in data["sections"]:
            for widget in section["widgets"]:
                if widget["type"] == "chart":
                    for dataset in widget["datasets"]:
                        self.assertEqual(len(dataset["values"]), len(widget["labels"]))


def make_user(email, roles, companies=()):
    if not frappe.db.exists("User", email):
        frappe.get_doc(doctype="User", email=email, first_name="NC", send_welcome_email=0, roles=[{"role": r} for r in roles]).insert(ignore_permissions=True)
    for company in companies:
        frappe.get_doc(doctype="User Permission", user=email, allow="Company", for_value=company).insert(ignore_permissions=True)
    return email


class TestAnalyticsPermissions(unittest.TestCase):
    def setUp(self):
        self.company, self.fiscal_year = company_and_year()
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, "Administrator")

    def titles_for(self, user, company=None):
        frappe.set_user(user)
        return [s["title"] for s in analytics.get_dashboard(company or self.company, self.fiscal_year)["sections"]]

    def test_accounts_user_sees_finance_but_not_payroll(self):
        titles = self.titles_for(make_user("nc-accounts@example.com", ["Accounts User", "Employee"]))
        self.assertIn("Sales", titles)
        self.assertIn("Purchases", titles)
        self.assertNotIn("Payroll", titles)

    def test_hr_user_sees_payroll_without_company_access(self):
        titles = self.titles_for(make_user("nc-hr@example.com", ["HR User"]))
        self.assertIn("Payroll", titles)
        self.assertNotIn("Sales", titles)

    def test_employee_only_user_is_refused(self):
        frappe.set_user(make_user("nc-employee@example.com", ["Employee"]))
        with self.assertRaises(frappe.PermissionError):
            analytics.get_dashboard(self.company, self.fiscal_year)

    def test_company_restricted_user_cannot_pick_another_company(self):
        user = make_user("nc-restricted@example.com", ["Accounts User"], [self.company])
        self.assertIn("Sales", self.titles_for(user))
        frappe.set_user(user)
        with self.assertRaises(frappe.PermissionError):
            analytics.check_company("Some Other Company")

    def test_company_granted_for_a_dashboard_doctype_is_allowed(self):
        other = "Scoped Co"
        user = make_user("nc-mixed@example.com", ["Accounts User"], [self.company])
        perms = {"Company": [
            {"doc": self.company, "applicable_for": None},
            {"doc": other, "applicable_for": "Sales Invoice"},
            {"doc": "Order Only Co", "applicable_for": "Purchase Order"},
        ]}
        frappe.set_user(user)
        with patch.object(analytics, "get_user_permissions", return_value=perms):
            analytics.check_company(other)
            with self.assertRaises(frappe.PermissionError):
                analytics.check_company("Order Only Co")
            with self.assertRaises(frappe.PermissionError):
                analytics.check_company("Some Other Company")

    def test_company_permission_scoped_to_one_doctype_is_not_global(self):
        user = make_user("nc-scoped@example.com", ["Accounts User"])
        frappe.get_doc(
            doctype="User Permission", user=user, allow="Company", for_value=self.company,
            apply_to_all_doctypes=0, applicable_for="Purchase Order",
        ).insert(ignore_permissions=True)
        frappe.set_user(user)
        analytics.check_company("Some Other Company")
