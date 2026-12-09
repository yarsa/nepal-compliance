import unittest
from unittest.mock import patch, MagicMock
from types import SimpleNamespace

from nepal_compliance.cbms_api import (
    CBMSIntegration,
    post_sales_invoice_or_return_to_cbms,
    post_sales_invoice_status,
)

# Pure logic tests
class TestCBMSUtils(unittest.TestCase):

    def test_convert_to_nepali_fy_format_ad(self):
        cbms = CBMSIntegration(None)
        result = cbms.convert_to_nepali_fy_format("2023-2024")
        self.assertEqual(result, "2080/81")

    def test_convert_to_nepali_fy_format_bs(self):
        cbms = CBMSIntegration(None)
        result = cbms.convert_to_nepali_fy_format("2080/81")
        self.assertEqual(result, "2080/81")

    def test_get_buyer_pan_valid(self):
        doc = SimpleNamespace(vat_number="123456789")
        cbms = CBMSIntegration(doc)
        self.assertEqual(cbms.get_buyer_pan(), "123456789")

    def test_get_buyer_pan_invalid(self):
        doc = SimpleNamespace(vat_number="ABC123")
        cbms = CBMSIntegration(doc)
        self.assertIsNone(cbms.get_buyer_pan())


# Configuration tests
class TestCBMSConfiguration(unittest.TestCase):

    @patch("nepal_compliance.cbms_api.frappe.get_doc")
    def test_cbms_disabled(self, mock_get_doc):
        mock_settings = MagicMock()
        mock_settings.configure_cbms = 0
        mock_get_doc.return_value = mock_settings

        cbms = CBMSIntegration(None)
        result = cbms.is_cbms_configured()

        self.assertEqual(result["status"], "disabled")

    @patch("nepal_compliance.cbms_api.frappe.get_doc")
    def test_cbms_configured(self, mock_get_doc):
        mock_settings = MagicMock()
        mock_settings.configure_cbms = 1
        mock_settings.user_name = "user"
        mock_settings.panvat_no = "123456789"
        mock_settings.sales_api_url = "http://test"
        mock_settings.credit_note_api_url = "http://test"
        mock_settings.get_password.return_value = "pass"

        mock_get_doc.return_value = mock_settings

        cbms = CBMSIntegration(None)
        result = cbms.is_cbms_configured()

        self.assertEqual(result["status"], "configured")


# Send to CBMS tests (Mocked HTTP)
class TestCBMSSend(unittest.TestCase):

    def setUp(self):
        self.test_doc = MagicMock()
        self.test_doc.is_return = False
        self.test_doc.name = "INV-001"
        self.test_doc.reload = MagicMock()
        self.test_doc.save = MagicMock()

        self.cbms = CBMSIntegration(self.test_doc)

        # Mock configuration
        self.cbms.is_cbms_configured = MagicMock(
            return_value={"status": "configured"}
        )

        self.cbms.prepare_payload = MagicMock(
            return_value={"test": "data"}
        )

        self.cbms.cbms_settings = MagicMock(
            sales_api_url="http://test.api",
            credit_note_api_url="http://test.credit.api"
        )

    @patch("nepal_compliance.cbms_api.frappe.db.commit")
    @patch("nepal_compliance.cbms_api.requests.post")
    def test_send_success_200(self, mock_post, mock_commit):

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "200"
        mock_post.return_value = mock_response

        result = self.cbms.send_to_cbms(self.test_doc)

        self.assertEqual(result["status"], "success")
        self.assertEqual(self.test_doc.cbms_status, "Success")
        mock_commit.assert_called_once()

    @patch("nepal_compliance.cbms_api.frappe.db.commit")
    @patch("nepal_compliance.cbms_api.requests.post")
    def test_send_invalid_response_format(self, mock_post, mock_commit):

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "INVALID"
        mock_post.return_value = mock_response

        result = self.cbms.send_to_cbms(self.test_doc)

        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.test_doc.cbms_status, "Failed")
        mock_commit.assert_called_once()

    @patch("nepal_compliance.cbms_api.frappe.db.commit")
    @patch("nepal_compliance.cbms_api.requests.post")
    def test_send_http_error(self, mock_post, mock_commit):

        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.text = "Server Error"
        mock_post.return_value = mock_response

        result = self.cbms.send_to_cbms(self.test_doc)

        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.test_doc.cbms_status, "Failed")
        mock_commit.assert_called_once()

    @patch("nepal_compliance.cbms_api.frappe.get_doc")
    @patch("nepal_compliance.cbms_api.frappe.db.commit")
    @patch("nepal_compliance.cbms_api.requests.post")
    def test_send_with_string_doc_name(self, mock_post, mock_commit, mock_get_doc):

        mock_get_doc.return_value = self.test_doc
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "200"
        mock_post.return_value = mock_response

        result = self.cbms.send_to_cbms("INV-001")

        mock_get_doc.assert_called_with("Sales Invoice", "INV-001")
        self.assertEqual(result["status"], "success")
        self.assertEqual(self.test_doc.cbms_status, "Success")

    @patch("nepal_compliance.cbms_api.frappe.db.commit")
    @patch("nepal_compliance.cbms_api.requests.post")
    def test_send_with_none_doc_uses_self_doc(self, mock_post, mock_commit):

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "200"
        mock_post.return_value = mock_response

        result = self.cbms.send_to_cbms()

        self.assertEqual(result["status"], "success")
        self.assertEqual(self.test_doc.cbms_status, "Success")

# Whitelist method tests
class TestCBMSWhitelist(unittest.TestCase):

    @patch("nepal_compliance.cbms_api.frappe.db.set_value")
    @patch("nepal_compliance.cbms_api.enqueue", side_effect=Exception("queue full"))
    @patch("nepal_compliance.cbms_api.frappe.get_doc")
    def test_queue_failure_marks_invoice_failed(self, mock_get_doc, _enqueue, mock_set_value):
        with patch.object(CBMSIntegration, "is_cbms_configured", return_value={"status": "configured"}):
            result = post_sales_invoice_or_return_to_cbms("INV-001")
        mock_set_value.assert_called_once_with("Sales Invoice", "INV-001", "cbms_status", "Failed")
        self.assertEqual(result["status"], "error")

    @patch("nepal_compliance.cbms_api.enqueue")
    @patch("nepal_compliance.cbms_api.frappe.get_doc")
    def test_post_sales_invoice_queued(self, mock_get_doc, mock_enqueue):

        test_doc = MagicMock()
        mock_get_doc.return_value = test_doc

        with patch.object(
            CBMSIntegration,
            "is_cbms_configured",
            return_value={"status": "configured"}
        ):
            result = post_sales_invoice_or_return_to_cbms("INV-001")

        mock_enqueue.assert_called_once()
        self.assertTrue(mock_enqueue.call_args.kwargs.get("enqueue_after_commit"))
        self.assertEqual(result["status"], "queued")

    @patch("nepal_compliance.cbms_api.enqueue")
    @patch("nepal_compliance.cbms_api.frappe.get_doc")
    def test_post_sales_invoice_with_document_instance(self, mock_get_doc, mock_enqueue):

        doc = MagicMock()
        doc.doctype = "Sales Invoice"
        doc.name = "INV-2024-001"

        with patch.object(
            CBMSIntegration,
            "is_cbms_configured",
            return_value={"status": "configured"}
        ):
            result = post_sales_invoice_or_return_to_cbms(doc)

        # When a Document instance is provided, frappe.get_doc should not be called with it
        mock_get_doc.assert_not_called()
        mock_enqueue.assert_called_once()
        self.assertEqual(mock_enqueue.call_args.kwargs.get("doc"), doc)
        self.assertTrue(mock_enqueue.call_args.kwargs.get("enqueue_after_commit"))
        self.assertEqual(result["status"], "queued")

    @patch("nepal_compliance.cbms_api.frappe.db.exists")
    def test_post_sales_invoice_status_not_found(self, mock_exists):

        mock_exists.return_value = False
        result = post_sales_invoice_status("INVALID")

        self.assertEqual(result["status"], "error")

    @patch("nepal_compliance.cbms_api.frappe.db.exists")
    def test_post_sales_invoice_status_with_document_instance(self, mock_exists):

        doc = MagicMock()
        doc.doctype = "Sales Invoice"
        doc.name = "INV-2024-001"
        mock_exists.return_value = True

        with patch.object(
            CBMSIntegration,
            "is_cbms_configured",
            return_value={"status": "configured"}
        ):
            result = post_sales_invoice_status(doc)

        mock_exists.assert_called_with("Sales Invoice", "INV-2024-001")
        self.assertEqual(result["status"], "queued")

    @patch("nepal_compliance.cbms_api.frappe.log_error")
    @patch("nepal_compliance.cbms_api.frappe.get_doc")
    def test_post_sales_invoice_error_logging_includes_invoice_name(self, mock_get_doc, mock_log_error):

        doc = MagicMock()
        doc.name = "INV-FAIL-001"
        doc.doctype = "Sales Invoice"

        with patch.object(
            CBMSIntegration,
            "is_cbms_configured",
            side_effect=Exception("Database connection error")
        ):
            result = post_sales_invoice_or_return_to_cbms(doc)

        self.assertEqual(result["status"], "error")
        mock_log_error.assert_called_once()
        log_message = mock_log_error.call_args.kwargs.get("message")
        self.assertIn("INV-FAIL-001", log_message)
        self.assertIn("Database connection error", log_message)
