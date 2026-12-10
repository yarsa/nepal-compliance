import json

import frappe
import frappe.permissions
from frappe import _
from frappe.core.doctype.access_log.access_log import make_access_log
from frappe.desk.reportview import (
    append_totals_row,
    get_field_info,
    get_form_params,
    handle_duration_fieldtype_values,
    parse_field,
)
from frappe.model.db_query import DatabaseQuery

from nepal_compliance.nepali_date_utils.date_display import get_date_display
from nepal_compliance.nepali_date_utils.utils import bs_date_text, nepal_compliance_enabled

STANDARD_DATETIME_FIELDS = ("creation", "modified")


# copy of frappe.desk.reportview.export_query; test_report_view_export flags Frappe changes
@frappe.whitelist(methods=["POST"])
@frappe.read_only()
def export_query():
    from frappe.desk.utils import pop_csv_params

    form_params = get_form_params()
    form_params["limit_page_length"] = None
    form_params["as_list"] = True
    csv_params = pop_csv_params(form_params)
    export_in_background = int(form_params.pop("export_in_background", 0))

    if export_in_background:
        user = frappe.session.user
        user_email = frappe.get_cached_value("User", user, "email")
        frappe.enqueue(
            "nepal_compliance.overrides.report_view_export.run_report_view_export_job",
            user_email=user_email,
            form_params=form_params,
            csv_params=csv_params,
            queue="long",
            now=frappe.flags.in_test,
        )

        frappe.msgprint(
            _(
                "Your report is being generated in the background. You will receive an email on {0} with a download link once it is ready."
            ).format(user_email)
        )
        return

    return _export_query(form_params, csv_params)


def run_report_view_export_job(user_email, form_params, csv_params):
    from frappe.desk.utils import send_report_email

    report_name, file_extension, content = _export_query(form_params, csv_params, populate_response=False)
    send_report_email(user_email, report_name, file_extension, content, attached_to_name=report_name)


def _export_query(form_params, csv_params, populate_response=True):
    from frappe.desk.utils import get_csv_bytes, provide_binary_file
    from frappe.utils.xlsxutils import handle_html, make_xlsx

    doctype = form_params.pop("doctype")
    if isinstance(form_params["fields"], list):
        form_params["fields"].append("owner")
    elif isinstance(form_params["fields"], tuple):
        form_params["fields"] = form_params["fields"] + ("owner",)
    file_format_type = form_params.pop("file_format_type")
    title = form_params.pop("title", doctype)
    add_totals_row = 1 if form_params.pop("add_totals_row", None) == "1" else None
    translate_values = 1 if form_params.pop("translate_values", None) == "1" else None

    if selection := form_params.pop("selected_items", None):
        form_params["filters"] = {"name": ("in", json.loads(selection))}

    make_access_log(
        doctype=doctype,
        file_type=file_format_type,
        report_name=form_params.report_name,
        filters=form_params.filters,
    )

    db_query = DatabaseQuery(doctype)
    ret = db_query.execute(**form_params)

    if not frappe.permissions.can_export(doctype):
        if frappe.permissions.can_export(doctype, is_owner=True):
            for row in ret:
                if row[-1] != frappe.session.user:
                    raise frappe.PermissionError(
                        _("You are not allowed to export {} doctype").format(doctype)
                    )
        else:
            raise frappe.PermissionError(_("You are not allowed to export {} doctype").format(doctype))

    if add_totals_row:
        ret = append_totals_row(ret)

    fields_info = get_field_info(db_query.fields, doctype)

    labels = [info["label"] for info in fields_info]
    data = [[_("Sr"), *labels]]
    processed_data = []

    if frappe.local.lang == "en" or not translate_values:
        data.extend([i + 1, *list(row)] for i, row in enumerate(ret))
    elif translate_values:
        translatable_fields = [field["translatable"] for field in fields_info]
        processed_data = []
        for i, row in enumerate(ret):
            processed_row = [i + 1] + [
                _(value) if translatable_fields[idx] else value for idx, value in enumerate(row)
            ]
            processed_data.append(processed_row)
        data.extend(processed_data)

    data = handle_duration_fieldtype_values(doctype, data, db_query.fields)
    data = add_bs_columns(doctype, data, db_query.fields)

    if file_format_type == "CSV":
        file_extension = "csv"
        content = get_csv_bytes(
            [[handle_html(frappe.as_unicode(v)) if isinstance(v, str) else v for v in r] for r in data],
            csv_params,
        )
    elif file_format_type == "Excel":
        file_extension = "xlsx"
        content = make_xlsx(data, doctype).getvalue()

    if not populate_response:
        return title, file_extension, content

    provide_binary_file(_(title), file_extension, content)


def date_column_indexes(doctype, fields):
    """Positions in an export row (after the Sr column) of Date and Datetime fields."""
    indexes = []
    for position, field in enumerate(fields):
        try:
            parenttype, fieldname = parse_field(field)
        except ValueError:
            continue
        df = frappe.get_meta(parenttype or doctype).get_field(fieldname)
        fieldtype = df.fieldtype if df else ("Datetime" if fieldname in STANDARD_DATETIME_FIELDS else None)
        if fieldtype in ("Date", "Datetime"):
            indexes.append(position + 1)
    return indexes


def add_bs_columns(doctype, data, fields):
    """Add a BS text column after each date column; the AD column stays as it is for re-import."""
    if not data or not nepal_compliance_enabled() or get_date_display() == "AD Only":
        return data
    try:
        indexes = set(date_column_indexes(doctype, fields))
        if not indexes:
            return data
        header, *rows = data
        new_header = []
        for index, label in enumerate(header):
            new_header.append(label)
            if index in indexes:
                new_header.append(f"{label} ({_('BS')})")
        new_rows = []
        for row in rows:
            new_row = []
            for index, value in enumerate(row):
                new_row.append(value)
                if index in indexes:
                    new_row.append(bs_date_text(value))
            new_rows.append(new_row)
        return [new_header, *new_rows]
    except Exception:
        # BS columns are an extra; never fail the export over them
        frappe.log_error(title="Report view export: BS columns")
        return data
