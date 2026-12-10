import frappe

from nepal_compliance.custom_field import BS_COPY_FIELD_PROPERTIES, is_bs_copy_field


def execute():
    fields = frappe.get_all(
        "Custom Field",
        filters={"fieldtype": "Data"},
        fields=["name", "dt", "fieldname", "module"],
    )
    doctypes = set()
    for field in fields:
        # fields made before Jan 2025 were saved without a module
        if field.module not in ("Nepal Compliance", None, ""):
            continue
        if is_bs_copy_field(field.fieldname, "Data"):
            frappe.db.set_value("Custom Field", field.name, BS_COPY_FIELD_PROPERTIES)
            doctypes.add(field.dt)
    for doctype in doctypes:
        frappe.clear_cache(doctype=doctype)
