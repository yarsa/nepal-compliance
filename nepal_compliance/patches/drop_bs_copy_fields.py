import frappe

COPY_FIELDNAMES = (
    "nepali_date", "nepali_start_date", "nepali_end_date", "nepali_year_start_date", "nepali_year_end_date",
    "nepali_from_date", "nepali_to_date", "nepali_date_holiday", "from_nepali_date", "to_nepali_date",
    "from_nepali_date_leave_allocation", "to_nepali_date_leave_allocation",
    "from_nepali_date_leave_application", "to_nepali_date_leave_application",
    "valid_from_bs", "valid_to_bs", "from_date_bs", "to_date_bs", "start_date_bs", "end_date_bs",
    "effective_from_bs", "effective_to_bs", "work_from_date_bs", "work_end_date_bs",
    "att_fr_date_bs", "att_to_date_bs", "customs_declaration_date_bs", "warranty_expiry_date_bs",
    "amc_expiry_date_bs", "expiry_date_bs", "manufacturing_date_bs", "report_date_bs_quality_inspection",
    "encashment_date_bs",
)


def execute():
    fields = frappe.get_all(
        "Custom Field",
        filters={"fieldtype": "Data", "fieldname": ["in", COPY_FIELDNAMES]},
        fields=["name", "dt", "fieldname", "module"],
    )
    for field in fields:
        # fields made before Jan 2025 were saved without a module
        if field.module not in ("Nepal Compliance", None, ""):
            continue
        # read now, an earlier deletion may have moved it
        insert_after = frappe.db.get_value("Custom Field", field.name, "insert_after")
        frappe.db.set_value(
            "Custom Field", {"dt": field.dt, "insert_after": field.fieldname}, "insert_after", insert_after
        )
        frappe.delete_doc("Custom Field", field.name, ignore_permissions=True)
