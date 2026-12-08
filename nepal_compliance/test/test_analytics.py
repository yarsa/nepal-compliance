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

    def test_sections_the_user_cannot_read_are_hidden(self):
        company, fiscal_year = company_and_year()
        allowed = lambda doctype, *args, **kwargs: doctype not in ("Salary Slip", "Purchase Invoice")
        with patch.object(analytics.frappe, "has_permission", side_effect=allowed):
            titles = [s["title"] for s in analytics.get_dashboard(company, fiscal_year)["sections"]]
        self.assertNotIn("Payroll", titles)
        self.assertNotIn("Purchases", titles)
        self.assertNotIn("VAT and TDS", titles)
        self.assertIn("Sales", titles)
