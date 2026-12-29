# Copyright (c) 2024, Yarsa Labs Pvt. Ltd. and contributors
# For license information, please see LICENSE at the root of this repository

def execute(filters=None):
	columns, data = [], []
	return columns, data

from collections import Counter

import frappe
from frappe import _
from frappe.utils.data import (
    format_date,
    format_datetime,
    get_timespan_date_range,
    get_user_date_format,
    getdate,
)

from nepal_compliance.ird_checks import only_readable
from nepal_compliance.nepal_compliance.report.audit_trail.utils import get_audit_trail_doctypes, readable_doctypes

DoctypeFields = {
    "customer_name": [
        "Delivery Note",
        "Dunning",
        "POS Invoice",
        "Sales Invoice",
    ],
    "grand_total": [
        "Dunning",
        "Delivery Note",
        "Expense Claim"
        "Purchase Invoice",
        "Purchase Receipt",
        "POS Invoice",
        "Sales Invoice",
    ],
    "no_name": [
        "Account Settings",
        "Asset",
        "Asset Repair",
        "Landed Cost Voucher",
        "Period Closing Voucher",
        "Process Deferred Accounting",
    ],
    "remarks_field": [
        "Purchase Invoice",
        "Purchase Receipt",
        "Payment Entry",
        "POS Invoice",
        "Stock Entry",
        "Subcontracting Receipt",
        "Sales Invoice",
        "Period Closing Voucher",
    ],
    "supplier_name": [
        "Purchase Invoice",
        "Purchase Receipt",
        "Stock Entry",
        "Subcontracting Receipt",
    ],
    "total_amount": [
        "Invoice Discounting",
        "Journal Entry",
        "Stock Entry",
    ]
}

def execute(filters=None):
    _class = REPORT_CLASSES_BY_TYPE[filters.pop("report")](filters)
    return _class.get_columns(), _class.get_data()

class BaseAuditTrail:
    def __init__(self, filters) -> None:
        self.filters = filters

    def get_columns(self):
        pass

    def get_data(self):
        pass

    def append_rows(self, new_count, modified_count, doctype):
        pass
    
    def get_conditions(self, doctype=None):
        conditions = []
        date_option = self.filters.get("date_option")
    
        if date_option == "Nepali Date Filter" and doctype:
            from_np = self.filters.get("from_nepali_date")
            to_np = self.filters.get("to_nepali_date")

            date_field = self.get_date_field(doctype)

            if from_np:
                conditions.append([date_field, ">=", from_np])
            if to_np:
                conditions.append([date_field, "<=", to_np])

        else:
            date_condition = self.get_date()
            if date_condition:
                date_field = "modified"
                conditions.append([date_field, date_condition[0], date_condition[1]])
            
        owner = self.get_user()
        if owner:
            if isinstance(owner, list) and len(owner) == 3:
                conditions.append(owner)
            elif isinstance(owner, list) and len(owner) == 2:
                conditions.append(["owner"] + owner)
            else:
                conditions.append(["owner", "=", owner])

        company = self.filters.get("company")
        if company:
            conditions.append(["company", "=", company])

        return conditions

    def get_date(self):
        date_option = self.filters.get("date_option", None)
        date_range = self.filters.get("date_range", None)

        if not date_option:
            return None

        if date_option == "Custom":
            return ["between", date_range]
        else:
            date_range = [get_timespan_date_range(date_option.lower())][0]
            return ("between", date_range)
        
    def get_date_field(self, doctype):
        if doctype:
            if self.field_exists(doctype, "posting_date"):
                return "posting_date"
            elif self.field_exists(doctype, "transaction_date"):
                return "transaction_date"
        return "modified"

    def get_user(self):
        if self.filters.get("user"):
            return self.filters["user"]
        else:
            users = frappe.get_all("User", pluck="name")
            return ["in", users]

    def get_doctypes(self, selected=None):
        return readable_doctypes(get_relevant_doctypes(), selected)

    def update_count(self):
        """Count new documents and changes, leaving out documents the user can't open."""
        filters = {"creation": self.get_date()}
        if user := self.filters.get("user"):
            filters["owner"] = user

        for doctype in self.get_doctypes(self.filters.get("doctype")):
            created = self.get_readable(doctype, filters)
            changes = frappe.get_all(
                "Version", filters={**filters, "ref_doctype": doctype}, fields=["docname", "owner"]
            )
            changed = self.get_readable(doctype, {"name": ["in", list({row.docname for row in changes})]})
            names = {row.name for row in changed}
            changes = [row for row in changes if row.docname in names]
            self.append_rows(self.count_by_user(created), self.count_by_user(changes), doctype)

    def get_readable(self, doctype, filters):
        filters = {**filters, "company": self.filters.get("company")}
        return only_readable(
            doctype, frappe.get_list(doctype, filters=filters, fields=["name", "owner"], limit_page_length=0)
        )

    def count_by_user(self, rows):
        counts = Counter(row.owner for row in rows)
        return [{"user_name": user, "count": count} for user, count in counts.items()]

    def field_exists(self, doctype, fieldname):
        meta = frappe.get_meta(doctype)
        return fieldname in [field.fieldname for field in meta.fields]

class ReportSummary(BaseAuditTrail):
    def get_columns(self):
        columns = [
            {
                "label": _("Date and Time"),
                "fieldtype": "DateTime",
                "fieldname": "date_time",
                "width": 160,
            },
            {
                "label": _("DocType"),
                "fieldtype": "Data",
                "fieldname": "doctype",
                "width": 120,
            },
            {
                "label": _("Document Name"),
                "fieldtype": "Dynamic Link",
                "fieldname": "document_name",
                "width": 200,
                "options": "doctype",
            },
            {
                "label": _("Creation Date"),
                "fieldtype": "Date",
                "fieldname": "creation_date",
                "width": 120,
            },
            {
                "label": _("Posting Date"),
                "fieldtype": "Date",
                "fieldname": "posting_date",
                "width": 120,
            },
            {
                "label": _("Party Type"),
                "fieldtype": "Data",
                "fieldname": "party_type",
                "width": 100,
            },
            {
                "label": _("Party Name"),
                "fieldtype": "Dynamic Link",
                "fieldname": "party_name",
                "width": 150,
                "options": "party_type",
            },
            {
                "label": _("Amount"),
                "fieldtype": "Int",
                "fieldname": "amount",
                "width": 80,
            },
            {
                "label": _("Created By"),
                "fieldtype": "Link",
                "fieldname": "created_by",
                "options": "User",
                "width": 150,
            },
            {
                "label": _("Modified By"),
                "fieldtype": "Link",
                "fieldname": "modified_by",
                "options": "User",
                "width": 150,
            },
            {
                "label": _("Remarks"),
                "fieldtype": "Data",
                "fieldname": "remarks",
                "width": 180,
            },
        ]

        return columns

    def get_data(self):
        self.data = []

        doctypes = self.get_doctypes(self.filters.get("doctype"))

        for doctype in doctypes:
            conditions = self.get_conditions(doctype)
            fields = self.get_fields(doctype)
            records = frappe.get_list(doctype, fields=fields, filters=conditions, limit_page_length=0)
            self.append_rows(only_readable(doctype, records, "document_name"), doctype)

        return self.data

    def get_fields(self, doctype):
        fields = [
            "modified as date_time",
            "company",
            "name as document_name",
            "owner as created_by",
            "modified_by as modified_by",
        ]
        if self.field_exists(doctype, 'posting_date'):
            fields.append("posting_date")

        date_field = self.get_date_field(doctype)
        if self.field_exists(doctype, date_field):
            fields.append(date_field)
            
        if doctype == "Purchase Invoice":
            fields.append("grand_total as amount")
            
        if doctype == "Payment Entry":
            fields.extend(
                ["party_type", "party_name", "total_allocated_amount as amount"]
            )

        if doctype == "Subcontracting Receipt":
            fields.append("total as amount")

        elif doctype in DoctypeFields["grand_total"]:
            fields.append("grand_total as amount")

        elif doctype in DoctypeFields["total_amount"]:
            fields.append("total_amount as amount")

        if doctype in DoctypeFields["supplier_name"]:
            fields.append("supplier_name as party_name")

        elif doctype in DoctypeFields["customer_name"]:
            fields.append("customer_name as party_name")

        if doctype == "Journal Entry":
            fields.append("user_remark as remarks")
            fields.append("total_debit as amount")

        elif doctype in DoctypeFields["remarks_field"]:
            fields.append("remarks")

        return fields

    def append_rows(self, records, doctype):
        for row in records:
            row["date_time"] = format_datetime(row["date_time"])
            row["doctype"] = doctype
            row["creation_date"] = getdate(
                format_date(row["date_time"], get_user_date_format())
            )
            row["posting_date"] = row.get("posting_date") or row.get("transaction_date", "") or row.get("creation_date", "")
            
            if doctype in DoctypeFields["no_name"]:
                row["party_name"] = ""
                row["amount"] = ""

            elif doctype in DoctypeFields["supplier_name"]:
                row["party_type"] = "Supplier"

            elif doctype in DoctypeFields["customer_name"]:
                row["party_type"] = "Customer"

            self.data.append(row)

class DocTypeReport(BaseAuditTrail):
    def get_columns(self):
        columns = [
            {
                "label": _("DocType"),
                "fieldtype": "Data",
                "fieldname": "doctype",
                "width": 150,
            },
            {
                "label": _("New Records"),
                "fieldtype": "Data",
                "fieldname": "new_count",
                "width": 150,
            },
            {
                "label": _("Modified Records"),
                "fieldtype": "Data",
                "fieldname": "modify_count",
                "width": 150,
            },
        ]

        return columns

    def get_data(self):
        self.data = {}
        self.update_count()
        return list(self.data.values())

    def append_rows(self, new_records, modified_records, doctype):
        new_count = modify_count = 0
        for row in new_records:
            new_count += row["count"]

        for row in modified_records:
            modify_count += row["count"]

        if not (new_count or modify_count):
            return

        row = {"doctype": doctype, "new_count": new_count, "modify_count": modify_count}
        self.data.setdefault(doctype, row)
    
class UserReport(BaseAuditTrail):
    def get_columns(self):
        columns = [
            {
                "label": _("User"),
                "fieldtype": "Link",
                "fieldname": "user_name",
                "options": "User",
                "width": 200,
            },
            {
                "label": _("New Records"),
                "fieldtype": "Data",
                "fieldname": "new_count",
                "width": 150,
            },
            {
                "label": _("Modified Records"),
                "fieldtype": "Data",
                "fieldname": "modify_count",
                "width": 150,
            },
        ]

        return columns

    def get_data(self):
        self.data = {}
        self.update_count()

        return list(self.data.values())

    def append_rows(self, new_records, modified_records, doctype):
        for row in new_records:
            user_name = row["user_name"]
            user_count = self.data.setdefault(
                user_name,
                {
                    "user_name": user_name,
                    "new_count": 0,
                    "modify_count": 0,
                },
            )

            user_count["new_count"] += row["count"]

        for row in modified_records:
            user_name = row["user_name"]
            user_count = self.data.setdefault(
                user_name,
                {
                    "user_name": user_name,
                    "new_count": 0,
                    "modify_count": 0,
                },
            )

            user_count["modify_count"] += row["count"]


@frappe.whitelist()
def get_relevant_doctypes():
    doctypes = get_audit_trail_doctypes()
    return doctypes


REPORT_CLASSES_BY_TYPE = {
    "Detail Report": ReportSummary,
    "DocType Summary": DocTypeReport,
    "User Summary": UserReport,
}