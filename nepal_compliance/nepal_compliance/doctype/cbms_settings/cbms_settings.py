# Copyright (c) 2025, Yarsa Labs Pvt. Ltd. and contributors
# For license information, please see LICENSE at the root of this repository

import re

import frappe
from frappe import _
from frappe.model.document import Document


class CBMSSettings(Document):
	def validate(self):
		for field in ("user_name", "panvat_no", "sales_api_url", "credit_note_api_url"):
			self.set(field, (self.get(field) or "").strip())

		if not self.configure_cbms:
			return

		if not re.fullmatch(r"\d{9}", self.panvat_no):
			frappe.throw(_("PAN/VAT Number must be the 9-digit PAN registered with IRD."), title=_("Invalid PAN"))

		for field in ("sales_api_url", "credit_note_api_url"):
			if not self.get(field).startswith("https://"):
				frappe.throw(
					_("{0} must be an https:// address.").format(_(self.meta.get_label(field))),
					title=_("Invalid Address"),
				)


@frappe.whitelist()
def get_sync_summary():
	frappe.has_permission("CBMS Settings", "read", throw=True)
	rows = frappe.get_list(
		"Sales Invoice",
		filters={"docstatus": 1},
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
	fields = ["name", "customer_name", "grand_total", "currency", "posting_date", "is_return", "cbms_status", "cbms_response", "modified"]
	summary = get_sync_summary()
	# only invoices submitted while CBMS was on carry a status
	summary["unsynced"] = frappe.get_list(
		"Sales Invoice",
		filters={"docstatus": 1, "cbms_status": ["in", ["Failed", "Pending"]]},
		fields=fields,
		order_by="modified desc",
		limit=20,
	)
	summary["reasons"] = frappe.get_list(
		"Sales Invoice",
		filters={"docstatus": 1, "cbms_status": "Failed"},
		fields=["cbms_response", "count(name) as count"],
		group_by="cbms_response",
		order_by="count desc",
		limit=5,
	)
	summary["replies"] = frappe.get_list(
		"Sales Invoice",
		filters={"docstatus": 1, "cbms_response": ["is", "set"]},
		fields=["name", "is_return", "cbms_status", "cbms_response", "modified"],
		order_by="modified desc",
		limit=8,
	)
	summary["last_success"] = frappe.get_list(
		"Sales Invoice",
		filters={"docstatus": 1, "cbms_status": "Success"},
		fields=["name", "cbms_response", "modified"],
		order_by="modified desc",
		limit=1,
	)
	summary["can_retry"] = frappe.has_permission("CBMS Settings", "write")
	return summary
