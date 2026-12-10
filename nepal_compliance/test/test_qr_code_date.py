import unittest
from datetime import date
from unittest.mock import MagicMock, patch

import frappe

from nepal_compliance import qr_code


class TestQRCodeNepaliDate(unittest.TestCase):
    def setUp(self):
        frappe.local.is_qr_code_updated = False

    def tearDown(self):
        frappe.local.is_qr_code_updated = False

    @patch.object(qr_code.frappe, "msgprint")
    @patch.object(qr_code, "bs_date_text", return_value="2083-08-24")
    @patch.object(qr_code.qrcode, "QRCode")
    def test_nepali_date_comes_from_the_posting_date(self, qr_class, _bs_date, _msgprint):
        qr = qr_class.return_value
        qr.make_image.return_value = MagicMock()
        # the stored copy is empty on Purchase Invoices; the QR must not depend on it
        doc = frappe._dict(
            doctype="Purchase Invoice", supplier="SUP-1", posting_date=date(2026, 12, 10),
            nepali_date=None, due_date=None, total_taxes_and_charges=0, discount_amount=0,
            grand_total=100, qr_code=None,
        )

        qr_code.create_qr_code(doc)

        self.assertIn("Nepali Date: 2083-08-24", qr.add_data.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
