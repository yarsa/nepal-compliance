import unittest
from datetime import date
from unittest.mock import patch

import frappe
from frappe.utils.data import format_date as frappe_format_date

from nepal_compliance.nepali_date_utils import patch as date_patch
from nepal_compliance.nepali_date_utils.nepali_date import format_bs

DAY = date(2026, 7, 15)


class TestBSCanRender(unittest.TestCase):
    def test_bs_token_formats_are_rendered_in_bs(self):
        for fmt in (None, "", "YYYY-MM-DD", "DD/MM/YYYY", "YYYY.M.D", "D_S M_NP YYYY", "YYYY-MM-DD HH:mm:SS"):
            self.assertTrue(date_patch._bs_can_render(fmt), fmt)

    def test_gregorian_formats_are_left_to_frappe(self):
        for fmt in ("MMM", "MMMM", "MMM YYYY", "ddd", "Do MMM", "dd-mm-yyyy", "mm-dd-yyyy"):
            self.assertFalse(date_patch._bs_can_render(fmt), fmt)


class TestPatchedFormatdate(unittest.TestCase):
    """Issue #431: the patched formatdate must accept frappe's signature and leave
    Gregorian-only formats to frappe."""

    @classmethod
    def setUpClass(cls):
        date_patch.apply_runtime_patches()
        cls.formatdate = staticmethod(frappe.utils.formatdate)

    def setUp(self):
        self.assertEqual(frappe.utils.formatdate.__name__, "patched_formatdate")

    def _with_bs(self, enabled):
        return patch.multiple(date_patch, is_bs_enabled=lambda: enabled, _in_bs_calendar=lambda value: True)

    def test_format_string_keyword_works_with_bs_off(self):
        with self._with_bs(False):
            self.assertEqual(self.formatdate(DAY, format_string="MMM"), frappe_format_date(DAY, "MMM"))

    def test_format_string_keyword_works_with_bs_on(self):
        # Budget Variance Report calls formatdate(from_date, format_string="MMM")
        with self._with_bs(True):
            self.assertEqual(self.formatdate(DAY, format_string="MMM"), frappe_format_date(DAY, "MMM"))

    def test_gregorian_tokens_are_not_turned_into_digits(self):
        with self._with_bs(True):
            self.assertEqual(self.formatdate(DAY, "MMM"), frappe_format_date(DAY, "MMM"))
            self.assertEqual(self.formatdate(DAY, "dd-mm-yyyy"), frappe_format_date(DAY, "dd-mm-yyyy"))

    def test_bs_tokens_still_render_bs(self):
        with self._with_bs(True):
            self.assertEqual(self.formatdate(DAY, format_string="YYYY-MM-DD"), format_bs(DAY, "YYYY-MM-DD"))

    def test_parse_day_first_goes_to_frappe(self):
        with self._with_bs(True):
            self.assertEqual(
                self.formatdate("15-07-2026", "YYYY-MM-DD", parse_day_first=True),
                frappe_format_date("15-07-2026", "YYYY-MM-DD", True),
            )

    def test_legacy_format_keyword_still_accepted(self):
        with self._with_bs(True):
            self.assertEqual(self.formatdate(DAY, format="YYYY-MM-DD"), format_bs(DAY, "YYYY-MM-DD"))
