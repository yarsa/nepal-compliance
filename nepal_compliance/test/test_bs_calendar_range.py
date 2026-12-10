import unittest
from datetime import date, datetime, timedelta
from unittest.mock import patch

import frappe

from nepal_compliance.nepali_date_utils import nepali_date, utils


class TestBSCalendarRange(unittest.TestCase):
    def test_range_ends_on_the_last_day_of_the_calendar(self):
        first, last = nepali_date.bs_calendar_range()
        self.assertEqual(first, nepali_date.BASE_AD)
        self.assertEqual(nepali_date.ad_to_bs(last), {"year": 2100, "month": 12, "day": 30})

    def test_dates_inside_and_outside_the_calendar(self):
        _first, last = nepali_date.bs_calendar_range()
        self.assertTrue(utils.in_bs_calendar(last))
        self.assertTrue(utils.in_bs_calendar(datetime(2026, 10, 5, 9, 30)))
        self.assertTrue(utils.in_bs_calendar("2026-10-05"))
        self.assertFalse(utils.in_bs_calendar(last + timedelta(days=1)))
        self.assertFalse(utils.in_bs_calendar("2099-12-31"))
        self.assertFalse(utils.in_bs_calendar("2099-12-31 00:00:00"))
        self.assertFalse(utils.in_bs_calendar(date(1900, 1, 1)))

    def test_date_past_the_calendar_stays_in_ad_without_a_message(self):
        # ERPNext's default Item End of Life; a failed conversion queues a frappe.throw message
        with patch.object(nepali_date, "_throw", side_effect=ValueError) as throw:
            self.assertEqual(utils.bs_date("2099-12-31"), "2099-12-31")
            self.assertEqual(utils.bs_date(date(2099, 12, 31)), date(2099, 12, 31))
        throw.assert_not_called()


    def test_bs_date_text_is_blank_outside_the_calendar(self):
        self.assertEqual(utils.bs_date_text("2099-12-31"), "")

    def test_retired_switch_no_longer_turns_bs_off(self):
        with patch.object(utils.frappe, "get_cached_doc", return_value=frappe._dict(enable_nepali_date=0, date_format="YYYY-MM-DD")):
            self.assertEqual(utils.bs_date_text("2026-12-10"), "2083-08-24")

    def test_numeric_keeps_month_names_out_of_ird_files(self):
        settings = frappe._dict(date_format="MMMM D, YYYY")
        with patch.object(utils.frappe, "get_cached_doc", return_value=settings):
            self.assertEqual(utils.bs_date("2026-12-10"), "Mangsir 24, 2083")
            self.assertEqual(utils.bs_date("2026-12-10", numeric=True), "2083-08-24")


if __name__ == "__main__":
    unittest.main()
