import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urlencode

import frappe
import requests
from frappe.utils.password import get_decrypted_password
from frappe.utils.background_jobs import enqueue, is_job_enqueued
from frappe.utils.user import get_users_with_role
from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification
from frappe.permissions import get_doctype_roles
from frappe.model.document import Document
from frappe import _
from frappe.utils import add_to_date, flt, now_datetime
from typing import Optional, Any
from urllib3.exceptions import NewConnectionError

from nepal_compliance.utils import get_configured_vat_accounts

# a job outlives its 60-second IRD request, so it always gets to record the answer
JOB_TIMEOUT = 120
STUCK_AFTER_MINUTES = 60
RETRY_AFTER_HOURS = (1, 2, 4, 8, 24)
STUCK_RESPONSE = "The background job stopped before IRD answered"
# a retry run ends early while IRD is down, so it doesn't hold the queue
MAX_UNREACHABLE = 3
MAX_RETRY_RUN_MINUTES = 20
# seconds to connect, and to wait for the answer
REQUEST_TIMEOUT = (10, 60)
PAUSE_MINUTES = 10
FAILURES_KEY, PAUSE_KEY = "cbms_failures_in_a_row", "cbms_paused"
RETRY_JOB_ID = "nepal_compliance::cbms_retry_failed"


def site_key(create=False):
    """Differs between a site and a copy of it, also one with the same name, as every Docker site is "frontend"."""
    # not part of a backup, so a restored site doesn't have it
    id_file = Path(frappe.get_site_path("cbms_site_id"))
    if create and not id_file.exists():
        id_file.write_text(frappe.generate_hash(length=16))
    site_id = id_file.read_text() if id_file.exists() else ""
    site = os.path.basename(os.path.realpath(frappe.get_site_path()))
    return hashlib.sha256(f"{site}:{frappe.conf.db_name}:{site_id}".encode()).hexdigest()[:16]


def is_site_copy(settings=None):
    saved = (settings or frappe.get_doc("CBMS Settings")).get("sending_site")
    return bool(saved and saved != site_key())


def site_copy_message():
    return _("This looks like a copy of your live site, so nothing is sent to IRD. If it is the live site, confirm that in CBMS Settings.")


def note_connection(reached):
    """After a few failures in a row, new invoices skip IRD for a while, so they don't hold the queue."""
    if reached:
        frappe.cache.delete_value([FAILURES_KEY, PAUSE_KEY])
        return
    failures = (frappe.cache.get_value(FAILURES_KEY, expires=True) or 0) + 1
    frappe.cache.set_value(FAILURES_KEY, failures, expires_in_sec=3600)
    if failures >= MAX_UNREACHABLE:
        frappe.cache.set_value(PAUSE_KEY, 1, expires_in_sec=PAUSE_MINUTES * 60)


def job_id(invoice_name):
    return f"nepal_compliance::cbms::{invoice_name}"


def get_retry(invoice_name):
    return frappe.db.get_value("CBMS Retry", invoice_name, ["attempts", "may_be_saved"], as_dict=True) or frappe._dict(attempts=0)


def lock_retry(invoice_name):
    # the latest saved values; lock it before the invoice, as every send saves them in that order
    return frappe.db.get_value("CBMS Retry", invoice_name, ["retry_at", "may_be_saved"], as_dict=True, for_update=True)


def save_retry(invoice_name, **values):
    if frappe.db.exists("CBMS Retry", invoice_name):
        frappe.db.set_value("CBMS Retry", invoice_name, values)
    else:
        frappe.get_doc({"doctype": "CBMS Retry", "sales_invoice": invoice_name, **values}).insert(ignore_permissions=True)


def stop_retry(invoice_name):
    # a bill IRD may have stays marked until IRD accepts it or a person checks
    if get_retry(invoice_name).may_be_saved:
        save_retry(invoice_name, retry_at=None)
    else:
        frappe.db.delete("CBMS Retry", {"name": invoice_name})


def restart_retries(invoice_name):
    # sent by hand, so the automatic retries start over
    stop_retry(invoice_name)
    frappe.db.set_value("CBMS Retry", invoice_name, "attempts", 0)


def plan_retry(doc, wait_for_original=False, may_be_saved=False, not_tried=False):
    """Plan the next automatic send of a failed invoice and return a note about it for the invoice."""
    previous = get_retry(doc.name)
    attempts, may_be_saved = previous.attempts, int(may_be_saved or previous.may_be_saved or 0)
    if may_be_saved and doc.is_return:
        # IRD has no "already exists" answer for credit notes, so a second copy could be recorded twice
        save_retry(doc.name, retry_at=None, may_be_saved=1)
        return "IRD may already have this credit note. Check the taxpayer portal, then use Confirm IRD Status."

    if wait_for_original and frappe.db.get_value("Sales Invoice", doc.return_against, "cbms_status") != "Success":
        retry_at, note = None, "It is sent again automatically once the original invoice reaches IRD."
    elif not_tried:
        retry_at, note = now_datetime(), "It is sent automatically once IRD can be reached."
    elif attempts < len(RETRY_AFTER_HOURS):
        # 10 minutes early, so the hourly job doesn't miss it by seconds
        retry_at = add_to_date(now_datetime(), hours=RETRY_AFTER_HOURS[attempts], minutes=-10)
        attempts, note = attempts + 1, "It is sent again automatically."
    else:
        if may_be_saved:
            save_retry(doc.name, may_be_saved=1)
        stop_retry(doc.name)
        return "Automatic retries stopped. Use Send to IRD to try again."

    save_retry(doc.name, attempts=attempts, retry_at=retry_at, may_be_saved=may_be_saved)
    return note


def set_status(doc, status, response, retry=None):
    if retry is not None:
        response = f"{response}. {plan_retry(doc, **retry)}"
    elif status == "Failed":
        stop_retry(doc.name)
    # written past the document hooks, which keep these fields away from users
    doc.cbms_status, doc.cbms_response, doc.modified = status, response, now_datetime()
    frappe.db.set_value(
        "Sales Invoice", doc.name,
        {"cbms_status": status, "cbms_response": response, "modified": doc.modified}, update_modified=False,
    )
    # an open form reloads, so it shows the answer and doesn't trip over the new timestamp
    doc.notify_update()
    # IRD already has the bill, so keep its answer even if the job is killed before it ends
    frappe.db.commit()  # nosemgrep: frappe-semgrep-rules.rules.frappe-manual-commit


def queue_invoice(doc, realtime=True):
    """Mark the invoice Pending and queue it, so an invoice that never reaches IRD is never left blank."""
    enqueue(
        method=CBMSIntegration(doc).send_to_cbms,
        queue="short",
        timeout=JOB_TIMEOUT,
        is_async=True,
        enqueue_after_commit=True,
        job_id=job_id(doc.name),
        deduplicate=True,
        doc=doc,
        realtime=realtime,
    )
    # set once queued, in the same transaction as the submit; the new timestamp keeps the stuck check off it
    doc.cbms_status, doc.cbms_response, doc.modified = "Pending", "Queued for IRD", now_datetime()
    frappe.db.set_value(
        "Sales Invoice", doc.name,
        {"cbms_status": "Pending", "cbms_response": "Queued for IRD", "modified": doc.modified}, update_modified=False,
    )


def sign_in_companies():
    return frappe.db.get_values("CBMS Company", {"parent": "CBMS Settings"}, "company", pluck=True)


def company_filter():
    """Only the companies that send to IRD; all of them while a sign-in has no company yet."""
    companies = sign_in_companies()
    return {"company": ["in", companies]} if companies and all(companies) else {}


def sends_to_cbms(company):
    """Whether this company's invoices go to IRD."""
    if not frappe.db.get_single_value("CBMS Settings", "configure_cbms"):
        return False
    companies = sign_in_companies()
    return company in companies or not companies or not all(companies)


def clean_pan(value):
    """The 9-digit PAN in English digits, None if it isn't one. Only 301-234-567 may be grouped, as 12-3456789 is a US number."""
    if not re.fullmatch(r"\d{3}([\s.-]?)\d{3}\1\d{3}", str(value or "").strip()):
        return None
    return "".join(str(int(d)) for d in str(value) if d.isdigit())


def buyer_pans(doc):
    """Every PAN entered for the buyer, in the order the Sales Register reads them."""
    from nepal_compliance.ird_country import is_foreign_country

    if is_foreign_country(getattr(doc, "ird_party_country", None)):
        return []
    customer = getattr(doc, "customer", None)
    saved = (customer and frappe.db.get_value("Customer", customer, ["tax_id", "customer_vat_number"], as_dict=True)) or {}
    entered = [getattr(doc, "tax_id", None), saved.get("tax_id"), getattr(doc, "vat_number", None), saved.get("customer_vat_number")]
    # "N/A" or "0" means the buyer has none
    return [pan for pan in entered if re.search(r"[1-9१-९]", str(pan or ""))]


def check_buyer_pan(doc, submitted=False):
    pans = buyer_pans(doc)
    if pans and not any(clean_pan(pan) for pan in pans):
        if submitted:
            message = _("{1} is not a valid Nepali PAN. Correct the Tax ID of {0}, or if the buyer is outside Nepal, set their country with IRD Country Correction. Then try again.")
        else:
            message = _("{1} is not a valid Nepali PAN. Correct the Tax ID of {0}, or if the buyer is outside Nepal, select their address on the invoice. Then try again.")
        frappe.throw(message.format(doc.customer, frappe.utils.escape_html(pans[0])), title=_("Invalid Customer PAN"))


def check_original_invoice(doc):
    if doc.is_return and not doc.return_against:
        frappe.throw(
            _("IRD accepts a credit note only against its original invoice. Open that invoice and use Create > Return / Credit Note instead of this one."),
            title=_("Original Invoice Missing"),
        )


def check_before_submit(doc, method=None):
    # IRD can't correct a bill it has, so stop what it would refuse or record wrongly
    if not sends_to_cbms(doc.company):
        return
    # ERPNext makes the merged POS returns itself, so an error would stop the POS closing
    if not doc.get("is_consolidated"):
        check_original_invoice(doc)
    check_buyer_pan(doc)
    # the bill and the Sales Register show the same PAN as IRD gets
    pan = CBMSIntegration(doc).get_buyer_pan()
    for field in ("tax_id", "vat_number"):
        if pan and doc.get(field) and not clean_pan(doc.get(field)):
            doc.set(field, pan)


class CBMSIntegration:
    def __init__(self, doc):
        self.doc = doc
        self.cbms_settings = None
        self.sign_in = None
        self.api_url = None
        self.invoice_payload = None
        self.realtime = True

    def is_cbms_configured(self):
        try:
            self.cbms_settings = frappe.get_doc("CBMS Settings")
            
            configure_cbms_enabled = getattr(self.cbms_settings, "configure_cbms", None)

            if not configure_cbms_enabled:
                return {
                    "status": "disabled",
                    "message": _("CBMS is disabled.")
                }

            if is_site_copy(self.cbms_settings):
                return {"status": "configuration_error", "message": site_copy_message()}
            
            rows = self.cbms_settings.companies
            self.sign_in = next((row for row in rows if row.company == self.doc.company), None)
            if not self.sign_in and rows and all(row.company for row in rows):
                return {
                    "status": "not_listed",
                    "message": _("{0} has no IRD sign-in in CBMS Settings.").format(self.doc.company)
                }

            if not self.sign_in:
                return {
                    "status": "configuration_error",
                    "message": _("Choose the company of the IRD sign-in in CBMS Settings, then retry.")
                }

            if not all([
                self.sign_in.user_name,
                self.sign_in.get_password("password", raise_exception=False),
                self.sign_in.panvat_no,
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
    
    def bs_fiscal_year(self):
        # Nepal's fiscal year starts on Shrawan 1; IRD writes it as 2083.084
        from nepal_compliance.nepali_date_utils.nepali_date import ad_to_bs

        bs = ad_to_bs(self.doc.posting_date)
        start = bs["year"] if bs["month"] >= 4 else bs["year"] - 1
        return f"{start}.{(start + 1) % 1000:03d}"

    def sale_amounts(self):
        """IRD's split of the bill in NPR, from the invoice's taxable summary."""
        from nepal_compliance.ird_country import is_foreign_country
        from nepal_compliance.utils import set_taxable_amounts

        doc = self.doc
        # a summary saved before the VAT account was set calls every item exempt; one with VAT is kept
        if doc.get("summary_grand_total") is None or not flt(doc.get("vat_amount")):
            set_taxable_amounts(doc, None)
        rate = flt(doc.conversion_rate) or 1.0
        non_taxable = abs(flt(doc.get("non_taxable_amount")))
        exempt, export = non_taxable, 0.0
        if is_foreign_country(doc.get("ird_party_country")):
            # on an export bill, items without VAT are zero-rated unless the item itself is non-taxable
            exempt = min(non_taxable, abs(sum(flt(i.net_amount) for i in doc.items if i.get("is_nontaxable_item"))))
            export = non_taxable - exempt
        excisable, excise = self.excise_amounts()
        amounts = {
            "total_sales": abs(flt(doc.get("summary_grand_total") or doc.grand_total)),
            "taxable_sales_vat": abs(flt(doc.get("taxable_amount"))),
            "vat": abs(flt(doc.get("vat_amount"))),
            "excisable_amount": excisable,
            "excise": excise,
            "export_sales": export,
            "tax_exempted_sales": exempt,
        }
        return {key: flt(value * rate, 2) for key, value in amounts.items()}

    def excise_amounts(self):
        from nepal_compliance.excise import _company_excise_config
        from nepal_compliance.utils import add_item_wise_vat, parse_item_vat_entry

        account, separate = _company_excise_config(self.doc.company)
        rows = [t for t in self.doc.get("taxes") or [] if account and separate and t.account_head == account]
        excise = abs(flt(self.doc.get("excise_amount")))
        if not rows or not excise:
            return 0.0, 0.0
        per_item = {}
        for row in rows:
            add_item_wise_vat(per_item, row.item_wise_tax_detail)
        charged = {key for key, value in per_item.items() if flt(parse_item_vat_entry(value)[1])}
        items = [i for i in self.doc.items if (i.item_code or i.item_name) in charged] or self.doc.items
        return abs(sum(flt(i.net_amount) for i in items)), excise

    def get_buyer_pan(self):
        return next((pan for value in buyer_pans(self.doc) if (pan := clean_pan(value))), None)

    def prepare_payload(self):
        from nepal_compliance.nepali_date_utils.nepali_date import format_bs
        if not get_configured_vat_accounts().get(self.doc.company, {}).get("sales"):
            # without it every item reads as VAT-free and IRD would get the bill as exempt
            raise Exception(_("Set the sales VAT account for {0} in Nepal Compliance Settings, then retry.").format(self.doc.company))
        check_original_invoice(self.doc)
        check_buyer_pan(self.doc, submitted=True)
        try:
            invoice_date = format_bs(self.doc.posting_date, "YYYY.MM.DD")
            # site time zone, so no UTC "Z"
            formatted_datetime = now_datetime().strftime("%Y-%m-%dT%H:%M:%S")

            self.invoice_payload = {
                "username": self.sign_in.user_name,
                "password": self.sign_in.get_password("password"),
                "seller_pan": self.sign_in.panvat_no,
                "buyer_pan": self.get_buyer_pan(),
                "buyer_name": self.doc.customer_name or "",
                "fiscal_year": self.bs_fiscal_year(),
                **self.sale_amounts(),
                "taxable_sales_hst": 0.0,
                "hst": 0.0,
                "amount_for_esf": 0.0,
                "esf": 0.0,
                "isrealtime": self.realtime,
                "datetimeClient": formatted_datetime
            }

            if self.doc.is_return:
                self.invoice_payload.update({
                    "ref_invoice_number": self.doc.return_against,
                    "credit_note_date": invoice_date,
                    "credit_note_number": self.doc.name,
                    "reason_for_return": self.doc.get("reason") or ""
                })
            else:
                self.invoice_payload.update({
                    "invoice_number": self.doc.name,
                    "invoice_date": invoice_date
                })
            
            return self.invoice_payload
        except Exception as e:
            frappe.log_error(title="CBMS API Error", message=f"Error preparing {self.doc.name}\n{frappe.get_traceback()}")
            raise Exception(_("Could not prepare the bill for IRD: {0}").format(str(e) or type(e).__name__)) from e

    def send_to_cbms(self, doc=None, realtime=True):
        """Send sales invoice or credit note to CBMS and record response status."""
        self.realtime = realtime
        doc = self.doc if doc is None else doc
        if isinstance(doc, str):
            doc = frappe.get_doc("Sales Invoice", doc)
        self.doc = doc
        sent, answer = False, None
        
        try:
            config = self.is_cbms_configured()
            
            if config["status"] in ["disabled", "not_found"]:
                # Failed, so Retry sends it once CBMS is back on; Failed can still be cancelled
                set_status(doc, "Failed", "Not sent: CBMS was turned off")
                return {
                    "message": config.get("message"),
                    "status": config.get("status")
                }

            if config["status"] == "not_listed":
                set_status(doc, "Failed", f"Not sent: {config['message']}")
                return config

            if config["status"] != "configured":
                frappe.throw(config["message"], title=_("CBMS Configuration Error"))

            api_url = self.cbms_settings.credit_note_api_url if self.doc.is_return else self.cbms_settings.sales_api_url
            if not api_url:
                frappe.log_error(_("API URL is not configured for CBMS.", "CBMS API Error"))
                return {"message": _("API URL is not configured for CBMS."), "status": "failed"}

            payload = self.prepare_payload()

            if realtime and frappe.cache.get_value(PAUSE_KEY, expires=True):
                set_status(doc, "Failed", "Not sent yet, because IRD can't be reached", retry={"not_tried": True})
                return {"message": _("Could not reach CBMS"), "status": "failed", "unreachable": True}

            headers = {"Content-Type": "application/json"}
            sent = True
            response = requests.post(api_url, json=payload, headers=headers, timeout=REQUEST_TIMEOUT)

            if response.status_code != 200:
                unreachable = response.status_code >= 500 or response.status_code in (408, 429)
                set_status(
                    doc, "Failed", f"HTTP Error {response.status_code}: {response.text[:500]}",
                    retry={"may_be_saved": response.status_code != 429} if unreachable else None,
                )
                note_connection(not unreachable)
                frappe.log_error(
                    title="CBMS API",
                    message=f"CBMS HTTP Error {response.status_code}: {response.text}",
                )
                return {
                    "message": _("HTTP error while connecting to CBMS"),
                    "status": "failed",
                    "unreachable": unreachable
                }

            cbms_raw_response = (response.text or "").strip()
            try:
                cbms_code = int(cbms_raw_response)
            except ValueError:
                set_status(doc, "Failed", f"Invalid CBMS response: {cbms_raw_response[:500] or 'empty'}", retry={"may_be_saved": True})
                note_connection(False)
                frappe.log_error(
                    title="CBMS API",
                    message=f"Invalid CBMS response format: {cbms_raw_response}",
                )
                return {"message": _("Invalid response received from CBMS"), "status": "failed", "unreachable": True}

            if cbms_code == 200:
                doc.cbms_status = "Success"
                doc.cbms_response = "200 - Invoice successfully recorded in CBMS"
            elif cbms_code == 100:
                doc.cbms_status = "Failed"
                doc.cbms_response = "100 - API credentials do not match"
            elif cbms_code == 101 and not doc.is_return:
                doc.cbms_status = "Success"
                doc.cbms_response = "101 - Invoice already exists in CBMS"
            elif cbms_code == 101:
                # on the credit note endpoint IRD documents 101 as "bill does not exist"
                doc.cbms_status = "Failed"
                doc.cbms_response = "101 - Original invoice not found in CBMS"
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
            retry = None
            if cbms_code in (102, 103):
                retry = {}
            elif doc.is_return and doc.return_against and cbms_code in (101, 105):
                retry = {"wait_for_original": True}
            elif cbms_code not in (100, 101, 104, 105, 200):
                retry = {"may_be_saved": True}
            answer = (doc.cbms_status, doc.cbms_response, retry)
            set_status(doc, *answer)
            note_connection(True)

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

        except requests.exceptions.RequestException as e:
            never_connected = could_not_connect(e)
            reason = "Could not connect to IRD" if never_connected else "IRD did not answer"
            set_status(doc, "Failed", reason, retry={"may_be_saved": not never_connected})
            note_connection(False)
            frappe.log_error(title="CBMS API", message=f"No answer from CBMS for {doc.name}: {str(e)}")
            return {"message": _("Could not reach CBMS"), "status": "failed", "unreachable": True}

        except Exception as e:
            # IRD may have the bill by now, so keep its answer or have a person check
            set_status(doc, *(answer or ("Failed", str(e), {"may_be_saved": True} if sent else None)))
            frappe.log_error(title="CBMS API", message=f"Unexpected error while sending data to CBMS: {str(e)}")
            return {"message": _("Unexpected error occurred"), "status": "failed", "error": str(e)}

def could_not_connect(error):
    """Whether the request never left, so IRD can't have the bill."""
    if isinstance(error, (requests.exceptions.ConnectTimeout, requests.exceptions.ProxyError)):
        return True
    reason = getattr(error.args[0], "reason", None) if error.args else None
    return isinstance(reason, NewConnectionError)


def check_invoice_arg(doc_name: Any, ptype: str) -> None:
    # RPC can send a JSON object, which get_doc and db.exists would read as filters
    if isinstance(doc_name, str):
        if frappe.db.exists("Sales Invoice", doc_name):
            frappe.has_permission("Sales Invoice", ptype, doc_name, throw=True)
    elif isinstance(doc_name, (dict, list)) or not hasattr(doc_name, "doctype"):
        frappe.throw(_("Invalid Sales Invoice"), frappe.PermissionError)

def check_can_send(invoice_name: str) -> None:
    """Refuse a direct call for a bill that isn't submitted, or that IRD has or is about to get."""
    retry = lock_retry(invoice_name)
    # locked, so two calls at once can't both send it
    invoice = frappe.db.get_value("Sales Invoice", invoice_name, ["docstatus", "cbms_status", "is_return"], as_dict=True, for_update=True)
    if invoice and (invoice.docstatus != 1 or invoice.cbms_status not in (None, "", "Failed")):
        frappe.throw(_("Only a submitted invoice that is not already sent or queued can be sent to IRD CBMS."))
    if invoice and invoice.is_return and retry and retry.may_be_saved:
        frappe.throw(_("IRD may already have credit note {0}. Check the taxpayer portal, then use Confirm IRD Status on it.").format(frappe.bold(invoice_name)))


def unclear_credit_notes():
    """Failed credit notes IRD may already have, which are not sent again until a person has checked."""
    unclear = frappe.get_all("CBMS Retry", filters={"may_be_saved": 1}, pluck="name")
    if not unclear:
        return []
    return frappe.get_all("Sales Invoice", filters={"name": ["in", unclear], "is_return": 1, "docstatus": 1, "cbms_status": "Failed"}, pluck="name")


@frappe.whitelist(methods=["POST"])
def post_sales_invoice_or_return_to_cbms(doc_name: Any, method: Optional[str] = None) -> None:
    """Submit sales invoice or return to CBMS via background queue upon submission.

    Supports both Document instances (from Frappe on_submit doc_events hook)
    and string document names (from direct whitelisted RPC invocations).
    """
    # outside the try, so a refusal isn't turned into an error log
    check_invoice_arg(doc_name, "submit")
    sent_by_hand = isinstance(doc_name, str)
    if sent_by_hand:
        check_can_send(doc_name)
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
        
        if config.get("status") == "configuration_error":
            # Failed, so Retry sends it once the settings are complete
            frappe.db.set_value("Sales Invoice", invoice_name, {"cbms_status": "Failed", "cbms_response": f"Not sent: {config['message']}"}, update_modified=False)
        if config.get("status") != "configured":
            return config

        try:
            queue_invoice(doc, realtime=not sent_by_hand)
            if sent_by_hand:
                restart_retries(invoice_name)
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

        company = frappe.db.get_value("Sales Invoice", invoice_name, "company")
        cbms_integration = CBMSIntegration(frappe._dict(company=company))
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
    if not frappe.db.get_single_value("CBMS Settings", "configure_cbms"):
        frappe.throw(_("Turn on Send Invoices to IRD CBMS first."))
    if is_site_copy():
        frappe.throw(site_copy_message())

    failed_invoices = frappe.get_list(
        "Sales Invoice",
        filters={**company_filter(), "docstatus": 1, "cbms_status": "Failed"},
        order_by="is_return, creation",
        pluck="name"
    )

    if not failed_invoices:
        frappe.msgprint(_("No invoices with failed status found.")) 
        return {"message": 0} 

    unclear = set(unclear_credit_notes()) & set(failed_invoices)
    failed_invoices = [name for name in failed_invoices if name not in unclear]

    # one job sends them in turn; what it doesn't get to is left for the hourly one
    for name in failed_invoices:
        save_retry(name, attempts=0, retry_at=now_datetime())
    if failed_invoices:
        frappe.db.set_value(
            "Sales Invoice", {"name": ["in", failed_invoices], "cbms_status": "Failed"},
            "cbms_response", "Waiting to be sent to IRD again", update_modified=False,
        )
        enqueue(
            "nepal_compliance.cbms_api.retry_failed_invoices",
            queue="long", job_id=RETRY_JOB_ID, deduplicate=True, enqueue_after_commit=True,
        )

    message = _("{0} invoice(s) will be sent to IRD one at a time in the background. Refresh the page to see the result.").format(len(failed_invoices))
    if unclear:
        message += "<br>" + _("{0} credit note(s) left out, because IRD may already have them. Open each one and use Confirm IRD Status.").format(len(unclear))
    frappe.msgprint(message)


def is_failed(invoice_name):
    # locked, so the button and the hourly job can't both send it
    invoice = frappe.db.get_value("Sales Invoice", invoice_name, ["docstatus", "cbms_status"], as_dict=True, for_update=True)
    return bool(invoice and invoice.docstatus == 1 and invoice.cbms_status == "Failed")


def retry_failed_invoices():
    """Hourly, and from Retry Failed: send again the failed invoices that are due."""
    if not frappe.db.get_single_value("CBMS Settings", "configure_cbms") or is_site_copy():
        return
    remove_finished_retries()
    stop_at = add_to_date(now_datetime(), minutes=MAX_RETRY_RUN_MINUTES)
    unreachable = 0
    # credit notes last, as their originals may reach IRD in this run
    for get_names in (due_retries, credit_notes_ready):
        for name in get_names():
            if unreachable >= MAX_UNREACHABLE or now_datetime() > stop_at:
                return
            retry = lock_retry(name)
            if not retry or not is_failed(name):
                continue
            try:
                doc = frappe.get_doc("Sales Invoice", name)
                if doc.is_return and retry.may_be_saved:
                    # another run marked it after the list was read
                    if retry.retry_at:
                        set_status(doc, "Failed", "Not sent again", retry={})
                    continue
                set_status(doc, "Pending", "Sending to IRD again")
                result = CBMSIntegration(doc).send_to_cbms(realtime=False)
            except Exception:
                frappe.log_error(title="CBMS Sync Retry", message=f"{name}\n{frappe.get_traceback()}")
                continue
            unreachable = unreachable + 1 if result.get("unreachable") else 0


def due_retries():
    # Frappe counts a blank date as the earliest one, so leave those out
    filters = [["retry_at", "is", "set"], ["retry_at", "<=", now_datetime()]]
    return frappe.get_all("CBMS Retry", filters=filters, order_by="retry_at", pluck="name")


def credit_notes_ready():
    retry, credit_note, original = frappe.qb.DocType("CBMS Retry"), frappe.qb.DocType("Sales Invoice"), frappe.qb.DocType("Sales Invoice").as_("original")
    return (
        frappe.qb.from_(retry)
        .join(credit_note).on(credit_note.name == retry.name)
        .join(original).on(original.name == credit_note.return_against)
        .select(retry.name)
        .where(retry.retry_at.isnull() & (retry.may_be_saved == 0) & (original.cbms_status == "Success"))
        .run(pluck=True)
    )


def remove_finished_retries():
    names = frappe.get_all("CBMS Retry", pluck="name")
    open_invoices = frappe.get_all(
        "Sales Invoice", filters={"name": ["in", names], "docstatus": 1, "cbms_status": ["in", ["Failed", "Pending"]]}, pluck="name"
    ) if names else []
    finished = set(names) - set(open_invoices)
    if finished:
        frappe.db.delete("CBMS Retry", {"name": ["in", list(finished)]})


def fail_stuck_invoices():
    """Hourly: mark a Pending invoice Failed when its job is gone, so it is sent again."""
    cutoff = frappe.utils.add_to_date(now_datetime(), minutes=-STUCK_AFTER_MINUTES)
    stuck = frappe.get_all(
        "Sales Invoice",
        filters={"docstatus": 1, "cbms_status": "Pending", "modified": ["<", cutoff]},
        pluck="name",
    )
    invoice = frappe.qb.DocType("Sales Invoice")
    for name in stuck:
        if is_job_enqueued(job_id(name)):
            continue
        stamp = now_datetime()
        # only if still Pending and not queued again since, so a saved answer or a new send is kept
        (
            frappe.qb.update(invoice)
            .set(invoice.cbms_status, "Failed")
            .set(invoice.cbms_response, STUCK_RESPONSE)
            .set(invoice.modified, stamp)
            .where((invoice.name == name) & (invoice.cbms_status == "Pending") & (invoice.modified < cutoff))
        ).run()
        if frappe.db.get_value("Sales Invoice", name, "modified") == stamp:
            doc = frappe.get_doc("Sales Invoice", name)
            note = plan_retry(doc, may_be_saved=True)
            frappe.db.set_value("Sales Invoice", name, "cbms_response", f"{STUCK_RESPONSE}. {note}", update_modified=False)
            doc.notify_update()


def notify_failed_invoices():
    """Daily: tell the people who can fix them about the invoices that are not sent again automatically."""
    notice = {"type": "Alert", "document_type": "CBMS Settings", "document_name": "CBMS Settings"}
    # only the latest count stays in the bell
    frappe.db.delete("Notification Log", {**notice, "link": ["is", "set"], "read": 0})
    names = need_attention() if frappe.db.get_single_value("CBMS Settings", "configure_cbms") else []
    if not names:
        return

    for user in {user for role in get_doctype_roles("CBMS Settings", "write") for user in get_users_with_role(role)}:
        if not frappe.has_permission("Sales Invoice", "read", user=user):
            continue
        readable = frappe.get_list("Sales Invoice", filters={"name": ["in", names]}, pluck="name", user=user)
        if not readable:
            continue
        # a long list of names doesn't fit in a link
        filters = {"name": json.dumps(["in", readable])} if len(readable) <= 50 else {"docstatus": 1, "cbms_status": "Failed"}
        subject = _("IRD has not accepted {0} invoice(s), and they are not sent again automatically. Read the CBMS Response on each to see why.")
        enqueue_create_notification(user, {**notice, "subject": subject.format(len(readable)), "link": f"/app/sales-invoice?{urlencode(filters)}"})


def need_attention():
    """Failed invoices with no automatic retry ahead, and credit notes whose original was never sent."""
    invoice, retry, original = frappe.qb.DocType("Sales Invoice"), frappe.qb.DocType("CBMS Retry"), frappe.qb.DocType("Sales Invoice").as_("original")
    query = (
        frappe.qb.from_(invoice)
        .left_join(retry).on(retry.name == invoice.name)
        .left_join(original).on(original.name == invoice.return_against)
        .select(invoice.name)
        .where((invoice.docstatus == 1) & (invoice.cbms_status == "Failed") & retry.retry_at.isnull())
        .where(retry.name.isnull() | (retry.may_be_saved == 1) | original.cbms_status.isnull() | (original.cbms_status == ""))
    )
    companies = company_filter().get("company")
    if companies:
        query = query.where(invoice.company.isin(companies[1]))
    return query.run(pluck=True)


def set_cbms_onload(doc, method=None):
    """Tell the form which IRD buttons to show."""
    if doc.docstatus != 1 or doc.get("cbms_status") not in (None, "", "Failed"):
        return
    unclear = bool(get_retry(doc.name).may_be_saved)
    if unclear and frappe.has_permission("CBMS Settings", "write"):
        doc.set_onload("cbms_unclear", True)
    if not (unclear and doc.is_return) and sends_to_cbms(doc.company) and doc.has_permission("submit"):
        doc.set_onload("cbms_can_send", True)


@frappe.whitelist(methods=["POST"])
def confirm_ird_status(invoice_name: str, ird_has_it: int) -> None:
    """Record what a person found in the taxpayer portal for a bill IRD gave no clear answer to."""
    frappe.has_permission("CBMS Settings", "write", throw=True)
    frappe.has_permission("Sales Invoice", "write", invoice_name, throw=True)
    if not is_failed(invoice_name) or not get_retry(invoice_name).may_be_saved:
        frappe.throw(_("{0} is not waiting for an IRD status check.").format(frappe.bold(invoice_name)))

    doc = frappe.get_doc("Sales Invoice", invoice_name)
    frappe.db.delete("CBMS Retry", {"name": invoice_name})
    if ird_has_it:
        status, response = "Success", "Found in the taxpayer portal"
    else:
        status, response = "Failed", "Not found in the taxpayer portal. Use Send to IRD, or cancel it."
    doc.add_comment("Info", _("confirmed the IRD CBMS status: {0}").format(response))
    set_status(doc, status, response)


def ird_may_have(doc):
    return doc.get("cbms_status") in ("Success", "Pending") or bool(doc.get("cbms_status") == "Failed" and get_retry(doc.name).may_be_saved)


def keep_what_ird_has(doc, method=None):
    """Only the CBMS job sets the status, and the buyer's PAN stays as IRD got it."""
    before = doc.get_doc_before_save()
    if not before:
        return
    doc.cbms_status, doc.cbms_response = before.get("cbms_status"), before.get("cbms_response")
    if (doc.get("vat_number") or "") != (before.get("vat_number") or "") and ird_may_have(doc):
        frappe.throw(
            _("The Customer VAT/PAN of {0} can't be changed, because IRD may already have the bill.").format(frappe.bold(doc.name)),
            title=_("Reported to IRD"),
        )


def block_cancel_after_cbms(doc, method=None):
    """IRD keeps every bill it receives and has no way to cancel one, so a reported bill is reversed with a credit note."""
    if frappe.flags.nc_clearing_test_data or doc.get("cbms_status") not in ("Success", "Pending", "Failed"):
        return
    if doc.cbms_status == "Failed":
        if not get_retry(doc.name).may_be_saved:
            return
        message = _("IRD CBMS gave no clear answer for {0} and may already have it, so it cannot be cancelled. Check the taxpayer portal, then an Accounts Manager can use Confirm IRD Status on it.")
    elif doc.cbms_status == "Pending":
        message = _("{0} is being sent to IRD CBMS, so it cannot be cancelled. Once it is sent, make a Sales Return for it instead.")
    elif doc.is_return:
        message = _("IRD CBMS already has credit note {0}, so it cannot be cancelled. Make a new Sales Invoice to reverse it.")
    else:
        message = _("IRD CBMS already has invoice {0}, so it cannot be cancelled. Make a Sales Return (credit note) for it instead.")
    frappe.throw(message.format(frappe.bold(doc.name)), title=_("May Be Reported to IRD") if doc.cbms_status == "Failed" else _("Reported to IRD"))
