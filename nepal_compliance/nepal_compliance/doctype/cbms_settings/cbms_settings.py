# Copyright (c) 2025, Yarsa Labs Pvt. Ltd. and contributors
# For license information, please see LICENSE at the root of this repository

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils.password import remove_encrypted_password

from nepal_compliance.cbms_api import company_filter, is_site_copy, site_key, unclear_credit_notes


class CBMSSettings(Document):
	def validate(self):
		for field in ("sales_api_url", "credit_note_api_url"):
			self.set(field, (self.get(field) or "").strip())
		for row in self.companies:
			for field in ("user_name", "panvat_no"):
				row.set(field, (row.get(field) or "").strip())

		if not self.configure_cbms:
			return

		before = self.get_doc_before_save()
		if not (before and before.configure_cbms):
			self.sending_site = site_key(create=True)

		self.validate_companies()

		for field in ("sales_api_url", "credit_note_api_url"):
			if not self.get(field).startswith("https://"):
				frappe.throw(
					_("{0} must be an https:// address.").format(_(self.meta.get_label(field))),
					title=_("Invalid Address"),
				)

	def validate_companies(self):
		if not self.companies:
			frappe.throw(_("Add the IRD sign-in of at least one company."), title=_("Missing Sign-in"))

		seen = set()
		for row in self.companies:
			if row.company in seen:
				frappe.throw(_("Row {0}: {1} is already in the list.").format(row.idx, frappe.bold(row.company)), title=_("Duplicate Company"))
			seen.add(row.company)

			if not re.fullmatch(r"\d{9}", row.panvat_no):
				frappe.throw(
					_("Row {0}: PAN/VAT Number must be the 9-digit PAN registered with IRD.").format(row.idx), title=_("Invalid PAN")
				)

			tax_id = frappe.db.get_value("Company", row.company, "tax_id") if row.company else None
			if tax_id and re.sub(r"\D", "", tax_id) != row.panvat_no:
				frappe.throw(
					_("Row {0}: PAN {1} does not match the Tax ID of {2}, which is {3}. Correct whichever is wrong.").format(
						row.idx, row.panvat_no, frappe.bold(row.company), frappe.bold(frappe.utils.escape_html(tax_id))
					),
					title=_("PAN Does Not Match"),
				)

			if not row.get_password(raise_exception=False):
				frappe.throw(
					_("Row {0}: Enter the IRD password of {1} again. A duplicated row doesn't keep it.").format(row.idx, frappe.bold(row.company)),
					title=_("Missing Password"),
				)

	def on_update(self):
		before = self.get_doc_before_save()
		kept = {row.name for row in self.companies}
		for row in before.companies if before else []:
			if row.name not in kept:
				remove_encrypted_password(row.doctype, row.name)


@frappe.whitelist(methods=["POST"])
def send_from_this_site():
	doc = frappe.get_doc("CBMS Settings")
	doc.sending_site = site_key(create=True)
	doc.save()


@frappe.whitelist()
def get_sync_summary():
	frappe.has_permission("CBMS Settings", "read", throw=True)
	rows = frappe.get_list(
		"Sales Invoice",
		filters={**company_filter(), "docstatus": 1},
		fields=["cbms_status", "count(name) as count"],
		group_by="cbms_status",
	)
	counts = {}
	for row in rows:
		key = row.cbms_status or ""
		counts[key] = counts.get(key, 0) + row.count
	return {
		"synced": counts.get("Success", 0),
		"failed": counts.get("Failed", 0),
		"not_sent": counts.get("Pending", 0) + counts.get("", 0),
	}


@frappe.whitelist()
def get_overview():
	frappe.has_permission("CBMS Settings", "read", throw=True)
	fields = ["name", "company", "customer_name", "grand_total", "currency", "posting_date", "is_return", "cbms_status", "cbms_response", "modified"]
	summary = get_sync_summary()
	# only invoices submitted while CBMS was on carry a status
	summary["unsynced"] = frappe.get_list(
		"Sales Invoice",
		filters={**company_filter(), "docstatus": 1, "cbms_status": ["in", ["Failed", "Pending"]]},
		fields=fields,
		order_by="modified desc",
		limit=20,
	)
	summary["reasons"] = frappe.get_list(
		"Sales Invoice",
		filters={**company_filter(), "docstatus": 1, "cbms_status": "Failed"},
		fields=["cbms_response", "count(name) as count"],
		group_by="cbms_response",
		order_by="count desc",
		limit=5,
	)
	summary["replies"] = frappe.get_list(
		"Sales Invoice",
		filters={**company_filter(), "docstatus": 1, "cbms_response": ["is", "set"]},
		fields=["name", "is_return", "cbms_status", "cbms_response", "modified"],
		order_by="modified desc",
		limit=8,
	)
	summary["last_success"] = frappe.get_list(
		"Sales Invoice",
		filters={**company_filter(), "docstatus": 1, "cbms_status": "Success"},
		fields=["name", "cbms_response", "modified"],
		order_by="modified desc",
		limit=1,
	)
	companies = company_filter().get("company", [None, []])[1]
	readable = frappe.get_list("Company", pluck="name", order_by="name")
	summary["companies"] = [c for c in companies if frappe.has_permission("Company", "read", c)]
	summary["not_reporting"] = [c for c in readable if c not in companies] if companies else []
	summary["rejected"] = rejected_sign_ins(summary["companies"])
	summary["unclear"] = len(frappe.get_list("Sales Invoice", filters={**company_filter(), "name": ["in", unclear_credit_notes()]}, pluck="name"))
	summary["site_copy"] = is_site_copy()
	summary["can_write"] = frappe.has_permission("CBMS Settings", "write")
	return summary


def rejected_sign_ins(companies):
	"""IRD answers 100 when the username, password or PAN is wrong, so every later invoice fails the same way."""
	rejected = []
	for company in companies:
		latest = frappe.get_list(
			"Sales Invoice",
			filters={"company": company, "docstatus": 1, "cbms_status": ["in", ["Success", "Failed"]]},
			fields=["company", "cbms_response"],
			order_by="modified desc",
			limit=1,
		)
		rejected += [row for row in latest if (row.cbms_response or "").startswith("100")]
	return rejected
