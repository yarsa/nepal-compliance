import frappe
import requests
import json
from frappe.utils.password import get_decrypted_password
from frappe.utils.background_jobs import enqueue
from frappe.model.document import Document
from frappe import _
from datetime import datetime
from typing import Optional, Any

class CBMSIntegration:
    def __init__(self, doc):
        self.doc = doc
        self.cbms_settings = None
        self.api_url = None
        self.invoice_payload = None

    def is_cbms_configured(self):
        try:
            self.cbms_settings = frappe.get_doc("CBMS Settings")
            
            configure_cbms_enabled = getattr(self.cbms_settings, "configure_cbms", None)

            if not configure_cbms_enabled:
                return {
                    "status": "disabled",
                    "message": _("CBMS is disabled.")
                }
            
            if not all([
                self.cbms_settings.user_name,
                self.cbms_settings.get_password("password"),  
                self.cbms_settings.panvat_no,
                self.cbms_settings.sales_api_url,  
                self.cbms_settings.credit_note_api_url  
            ]):
                return {
                    "status": "configuration_error",
                    "message": _("CBMS is enabled but configuration is incomplete. Please fill all required fields in CBMS Settings.")
                }

            return {
                "status": "configured",
                "message": None
            }

        except frappe.DoesNotExistError:
            return {
                "status": "not_found",
                "message": _("CBMS Settings not found.")
            }
    
    def convert_to_nepali_fy_format(self, fy_name):
        if "/" in fy_name and len(fy_name.split("/")[0]) == 4:
            return fy_name
        try:
            start, end = [int(x) for x in fy_name.split("-")]
            nep_start = start + 57
            nep_end = end + 57
            return f"{nep_start}/{str(nep_end)[-2:]}"
        except Exception:
            return fy_name

    def get_buyer_pan(self):
        vat = getattr(self.doc, "vat_number", None)
        tax = getattr(self.doc, "tax_id", None)

        pan = vat or tax or ""
        pan = pan.strip()
    
        if pan and pan.isdigit() or pan.replace('.', '').isdigit():
            return pan
        else:
            return None

    def prepare_payload(self):
        from nepal_compliance.nepali_date_utils.nepali_date import format_bs
        try:
            if not self.cbms_settings:
                self.cbms_settings = frappe.get_doc("CBMS Settings")
            
            if not self.cbms_settings:
                frappe.log_error("CBMS Settings not found", "CBMS API Error")
                return None

            fiscal_year = frappe.db.get_value(
                "Fiscal Year",
                {"year_start_date": ["<=", self.doc.posting_date], "year_end_date": [">=", self.doc.posting_date]},
                "name"
            )
            if not fiscal_year:
                frappe.log_error(f"Fiscal Year not found for posting date: {self.doc.posting_date}", "CBMS API Error")
                return None
            
            fiscal_year = self.convert_to_nepali_fy_format(fiscal_year)

            try:
                invoice_date = format_bs(self.doc.posting_date, "YYYY.MM.DD")
            except ValueError as e:
                frappe.log_error(f"Invalid Posting date format: {self.doc.posting_date}. Error: {str(e)}", "CBMS API Error")
                return None
            except AttributeError as e:
                frappe.msgprint(_("Posting Date Missing"))
                frappe.log_error("Posting date is missing in the Sales Invoice.", "CBMS API Error")
                return None

            datetimeclient = frappe.utils.now()
            datetime_obj = datetime.strptime(datetimeclient, "%Y-%m-%d %H:%M:%S.%f")
            formatted_datetime = datetime_obj.strftime("%Y-%m-%dT%H:%M:%SZ")

            self.invoice_payload = {
                "username": self.cbms_settings.user_name,
                "password": self.cbms_settings.get_password("password"),
                "seller_pan": self.cbms_settings.panvat_no,
                "buyer_pan": self.get_buyer_pan(),  
                "fiscal_year": fiscal_year,
                "total_sales": self.doc.grand_total if not self.doc.is_return else abs(self.doc.grand_total), 
                "taxable_sales_vat": abs(self.doc.net_total) if self.doc.is_return else (self.doc.net_total if self.doc.discount_amount else abs(self.doc.total)),
                "vat": self.doc.total_taxes_and_charges if not self.doc.is_return else abs(self.doc.total_taxes_and_charges),  
                "excisable_amount" : 0.0, 
                "excise" : 0.0,
                "taxable_sales_hst" : 0.0,
                "hst" : 0.0, 
                "amount_for_esf" : 0.0, 
                "esf" : 0.0, 
                "export_sales" : 0.0,
                "tax_exempted_sales" : 0.0,
                "isrealtime" : True, 
                "datetimeclient": formatted_datetime
            }

            if self.doc.is_return:
                self.invoice_payload.update({
                    "ref_invoice_number": self.doc.return_against,
                    "credit_note_date": invoice_date,
                    "credit_note_number": self.doc.name,
                    "reason_for_return": self.doc.reason
                })
            else:
                self.invoice_payload.update({
                    "invoice_number": self.doc.name,
                    "invoice_date": invoice_date
                })
            
            return self.invoice_payload
        except Exception as e:
            frappe.log_error(f"Error preparing payload: {str(e)}", "CBMS API Error")
            return None

    def send_to_cbms(self, doc=None):
        """Send sales invoice or credit note to CBMS and record response status."""
        doc = self.doc if doc is None else doc
        if isinstance(doc, str):
            doc = frappe.get_doc("Sales Invoice", doc)
        self.doc = doc
        
        try:
            config = self.is_cbms_configured()
            
            if config["status"] in ["disabled", "not_found"]:
                return {
                    "message": config.get("message"),
                    "status": config.get("status")
                }

            if config["status"] != "configured":
                frappe.throw(config["message"], title=_("CBMS Configuration Error"))

            api_url = self.cbms_settings.credit_note_api_url if self.doc.is_return else self.cbms_settings.sales_api_url
            if not api_url:
                frappe.log_error(_("API URL is not configured for CBMS.", "CBMS API Error"))
                return {"message": _("API URL is not configured for CBMS."), "status": "failed"}

            payload = self.prepare_payload()
            if not payload:
                raise Exception(_("Failed to prepare payload."))

            headers = {"Content-Type": "application/json"}
            response = requests.post(api_url, json=payload, headers=headers, timeout=60)

            if response.status_code != 200:
                doc.reload()
                doc.cbms_status = "Failed"
                doc.cbms_response = f"HTTP Error {response.status_code}: {response.text[:500]}"
                doc.save(ignore_permissions=True)
                frappe.db.commit()
                frappe.log_error(
                    f"CBMS HTTP Error {response.status_code}: {response.text}",
                    "CBMS API"
                )
                return {
                    "message": _("HTTP error while connecting to CBMS"),
                    "status": "failed"
                }

            cbms_raw_response = (response.text or "").strip()
            try:
                cbms_code = int(cbms_raw_response)
            except ValueError:
                doc.reload()
                doc.cbms_status = "Failed"
                doc.cbms_response = f"Invalid CBMS response: {cbms_raw_response}"
                doc.save(ignore_permissions=True)
                frappe.db.commit()
                frappe.log_error(
                    f"Invalid CBMS response format: {cbms_raw_response}",
                    "CBMS API"
                )
                return {"message": _("Invalid response received from CBMS"), "status": "failed"}

            doc.reload()
            if cbms_code == 200:
                doc.cbms_status = "Success"
                doc.cbms_response = "200 - Invoice successfully recorded in CBMS"
            elif cbms_code == 100:
                doc.cbms_status = "Failed"
                doc.cbms_response = "100 - API credentials do not match"
            elif cbms_code == 101:
                doc.cbms_status = "Success"
                doc.cbms_response = "101 - Invoice already exists in CBMS"
            elif cbms_code == 102:
                doc.cbms_status = "Failed"
                doc.cbms_response = "102 - Exception while saving invoice"
            elif cbms_code == 103:
                doc.cbms_status = "Failed"
                doc.cbms_response = "103 - Unknown exception (check URL/model)"
            elif cbms_code == 104:
                doc.cbms_status = "Failed"
                doc.cbms_response = "104 - Invalid model or validation error"
            elif cbms_code == 105:
                doc.cbms_status = "Failed"
                doc.cbms_response = "105 - Invoice does not exist (return case)"
            else:
                doc.cbms_status = "Failed"
                doc.cbms_response = f"{cbms_code} - Unknown CBMS response"
            doc.save(ignore_permissions=True)
            frappe.db.commit()

            if doc.cbms_status == "Success":
                return {
                    "message": _("Invoice/Return successfully posted to CBMS"),
                    "status": "success"
                }
            else:
                frappe.log_error(
                    f"CBMS Business Error {cbms_code}",
                    "CBMS API"
                )
                return {
                    "message": _("CBMS rejected the invoice"),
                    "status": "failed"
                }

        except Exception as e:
            doc.reload()
            doc.cbms_status = "Failed"
            doc.cbms_response = str(e)
            doc.save(ignore_permissions=True)
            frappe.db.commit()
            frappe.log_error(f"Unexpected error while sending data to CBMS: {str(e)}", "CBMS API")
            return {"message": _("Unexpected error occurred"), "status": "failed", "error": str(e)}

def check_invoice_arg(doc_name: Any, ptype: str) -> None:
    # RPC can send a JSON object, which get_doc and db.exists would read as filters
    if isinstance(doc_name, str):
        if frappe.db.exists("Sales Invoice", doc_name):
            frappe.has_permission("Sales Invoice", ptype, doc_name, throw=True)
    elif isinstance(doc_name, (dict, list)) or not hasattr(doc_name, "doctype"):
        frappe.throw(_("Invalid Sales Invoice"), frappe.PermissionError)

@frappe.whitelist(methods=["POST"])
def post_sales_invoice_or_return_to_cbms(doc_name: Any, method: Optional[str] = None) -> None:
    """Submit sales invoice or return to CBMS via background queue upon submission.

    Supports both Document instances (from Frappe on_submit doc_events hook)
    and string document names (from direct whitelisted RPC invocations).
    """
    # outside the try, so a refusal isn't turned into an error log
    check_invoice_arg(doc_name, "submit")
    try:
        if isinstance(doc_name, Document) or hasattr(doc_name, "doctype") or hasattr(doc_name, "name"):
            doc = doc_name
            invoice_name = getattr(doc, "name", str(doc_name))
        else:
            doc = frappe.get_doc("Sales Invoice", doc_name)
            invoice_name = doc_name

        if not doc:
            frappe.throw(_("Sales Invoice not found"))

        cbms_integration = CBMSIntegration(doc)
        config = cbms_integration.is_cbms_configured()
        
        if config.get("status") != "configured":
            return config

        try:
            enqueue(
                method=cbms_integration.send_to_cbms,
                queue="short",
                timeout=60,
                is_async=True,
                enqueue_after_commit=True,
                doc=doc
            )
        except Exception:
            # So Retry Failed Invoices picks it up
            frappe.db.set_value("Sales Invoice", invoice_name, "cbms_status", "Failed")
            raise
        frappe.msgprint(_("Invoice/Return has been queued for sending to CBMS."))
        return {"message": _("Request processed successfully"), "status": "queued"}

    except Exception as e:
        invoice_ref = getattr(doc_name, "name", str(doc_name)) if doc_name else "Unknown"
        frappe.log_error(
            message=f"CBMS submission error for {invoice_ref}: {str(e)}",
            title="CBMS API Error"
        )
        return {"message": _("An error occurred while processing the request: {0}").format(str(e)), "status": "error"}

@frappe.whitelist()
def post_sales_invoice_status(doc_name: Any, method: Optional[str] = None) -> dict:
    """Check CBMS configuration status for a given Sales Invoice."""
    check_invoice_arg(doc_name, "read")
    try:
        invoice_name = getattr(doc_name, "name", doc_name) if hasattr(doc_name, "doctype") or hasattr(doc_name, "name") else doc_name
        if not frappe.db.exists("Sales Invoice", invoice_name):
            return {"message": _("Sales Invoice not found"), "status": "error"}

        cbms_integration = CBMSIntegration(None)
        config = cbms_integration.is_cbms_configured()

        if config["status"] == "configured":
            return {"message": _("CBMS is configured, Invoice Queued....."), "status": "queued"}
        
        return config

    except Exception as e:
        invoice_ref = getattr(doc_name, "name", str(doc_name)) if doc_name else "Unknown"
        frappe.log_error(
            message=f"CBMS status check error for {invoice_ref}: {str(e)}",
            title="CBMS API Error"
        )
        return {"message": _("An error occurred while processing the request: {0}").format(str(e)), "status": "error"}

@frappe.whitelist()
def sync_failed_cbms_invoices():
    if not frappe.has_permission("CBMS Settings", "write"):
        frappe.throw(_("You are not permitted to sync CBMS invoices."), frappe.PermissionError)

    failed_invoices = frappe.get_list(
        "Sales Invoice",
        filters={"docstatus": 1, "cbms_status": "Failed"},
        pluck="name"
    )

    if not failed_invoices:
        frappe.msgprint(_("No invoices with failed status found.")) 
        return {"message": 0} 

    for inv_name in failed_invoices:
        try:
            doc = frappe.get_doc("Sales Invoice", inv_name)
            cbms = CBMSIntegration(doc)

            enqueue(
                method=cbms.send_to_cbms,
                queue="short",
                timeout=60,
                is_async=True,
                doc=doc
            )
            frappe.logger().info(f"Invoice {inv_name} queued for CBMS sync.")
        except Exception as e:
            frappe.log_error(f"Error processing invoice {inv_name} for CBMS sync: {str(e)}", "CBMS Sync Retry")

    frappe.msgprint(_("{} invoice(s) queued for CBMS sync.").format(len(failed_invoices)))