# Copyright (c) 2025, Yarsa Labs Pvt. Ltd. and Contributors
# See LICENSE at the root of this repository

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from nepal_compliance.nepal_compliance.doctype.cbms_settings import cbms_settings


class TestCBMSSettings(FrappeTestCase):
	def settings(self, panvat_no=" 123456789 ", **values):
		doc = frappe.get_doc("CBMS Settings")
		doc.update(
			{
				"configure_cbms": 1,
				"companies": [
					{"company": "_Test Company", "user_name": " ird-user ", "password": "secret", "panvat_no": panvat_no}
				],
				"sales_api_url": "https://cbapi.ird.gov.np/api/bill",
				"credit_note_api_url": "https://cbapi.ird.gov.np/api/billreturn",
				**values,
			}
		)
		return doc

	def test_valid_settings_are_trimmed(self):
		doc = self.settings()
		doc.validate()
		self.assertEqual((doc.companies[0].user_name, doc.companies[0].panvat_no), ("ird-user", "123456789"))

	def test_pan_must_be_nine_digits(self):
		for pan in ("12345678", "1234567890", "12345678A"):
			with self.subTest(pan=pan), self.assertRaises(frappe.ValidationError):
				self.settings(panvat_no=pan).validate()

	def test_endpoints_must_use_https(self):
		with self.assertRaises(frappe.ValidationError):
			self.settings(sales_api_url="http://cbapi.ird.gov.np/api/bill").validate()

	def test_nothing_is_checked_while_cbms_is_off(self):
		self.settings(configure_cbms=0, panvat_no="", sales_api_url="").validate()

	def test_sync_summary_groups_blank_and_pending_as_not_sent(self):
		rows = [
			frappe._dict(cbms_status="Success", count=5),
			frappe._dict(cbms_status="Failed", count=2),
			frappe._dict(cbms_status="Pending", count=1),
			frappe._dict(cbms_status=None, count=3),
		]
		with patch.object(cbms_settings.frappe, "get_list", return_value=rows):
			summary = cbms_settings.get_sync_summary()
		self.assertEqual(summary, {"synced": 5, "failed": 2, "not_sent": 4})

	def test_sync_summary_adds_null_and_empty_statuses_together(self):
		null, empty = frappe._dict(cbms_status=None, count=3), frappe._dict(cbms_status="", count=2)
		for rows in ([null, empty], [empty, null]):
			with self.subTest(order=[r.cbms_status for r in rows]):
				with patch.object(cbms_settings.frappe, "get_list", return_value=rows):
					self.assertEqual(cbms_settings.get_sync_summary()["not_sent"], 5)
