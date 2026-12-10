import json
import re

import frappe
from frappe import _

DATE_FIELDTYPES = ("Date", "Datetime")
MARKER = "nc-bs-date"
TEMPLATE_MARKER = "{# nepal_compliance: bs date #}"
FIELDNAME_RE = re.compile(r"^[a-z_][a-z0-9_]*$")

# documents whose Beta builder gets ready-made "(BS)" fields
TEMPLATE_DOCTYPES = (
    "Sales Invoice",
    "Purchase Invoice",
    "Sales Order",
    "Purchase Order",
    "Delivery Note",
    "Purchase Receipt",
    "Quotation",
    "Journal Entry",
    "Payment Entry",
    "Salary Slip",
)


def _jinja_string(text):
    return json.dumps(str(text))


def classic_block(fieldname, label, no_of_cols=2):
    """Custom HTML for the classic builder, laid out like Frappe's own label and value row."""
    label_class, value_class = ("col-xs-12", "col-xs-12") if no_of_cols >= 3 else ("col-xs-5", "col-xs-7")
    return (
        f'{{% set bs = bs_date_text(doc.{fieldname}) %}}{{% if bs %}}'
        f'<div class="row data-field {MARKER}" data-nc-bs-for="{fieldname}">'
        f'<div class="{label_class}"><label>{{{{ _({_jinja_string(label)})|e }}}} (BS): </label></div>'
        f'<div class="{value_class} value">{{{{ bs }}}}</div>'
        f"</div>{{% endif %}}"
    )


def _is_bs_block(entry):
    return entry.get("fieldname") == "_custom_html" and MARKER in (entry.get("options") or "")


def _columns_per_section(format_data):
    """Number of columns in the section each entry belongs to."""
    counts, sections, current = [], [], []
    for entry in format_data:
        if entry.get("fieldtype") == "Section Break":
            sections.append(current)
            current = []
        current.append(entry)
    sections.append(current)
    for section in sections:
        columns = max(1, sum(1 for e in section if e.get("fieldtype") == "Column Break"))
        counts.extend([columns] * len(section))
    return counts


def without_bs_dates(format_data):
    return [entry for entry in format_data if not _is_bs_block(entry)]


def with_bs_dates(format_data, meta):
    """Format data with a BS line after each top-level Date or Datetime field."""
    format_data = without_bs_dates(format_data)
    columns = _columns_per_section(format_data)
    result, added = [], 0
    for entry, no_of_cols in zip(format_data, columns):
        result.append(entry)
        fieldname = entry.get("fieldname")
        if not fieldname or not FIELDNAME_RE.match(fieldname):
            continue
        df = meta.get_field(fieldname)
        if not df or df.fieldtype not in DATE_FIELDTYPES:
            continue
        label = entry.get("label") or df.label or fieldname
        result.append(
            {
                "fieldname": "_custom_html",
                "fieldtype": "HTML",
                "label": "Custom HTML",
                "print_hide": 0,
                "options": classic_block(fieldname, label, no_of_cols),
            }
        )
        added += 1
    return result, added


def _editable_classic_format(name):
    doc = frappe.get_doc("Print Format", name)
    doc.check_permission("write")
    if doc.standard == "Yes" and not frappe.conf.developer_mode:
        frappe.throw(_("{0} comes with an app and cannot be changed. Duplicate it, then add BS dates to the copy.").format(frappe.bold(name)))
    if doc.print_format_builder_beta:
        frappe.throw(_("This format uses the new Print Format Builder. Drag the \"(BS)\" fields from its field list instead."))
    if not doc.format_data:
        frappe.throw(_("Only formats made with the Print Format Builder can get BS dates this way."))
    return doc


@frappe.whitelist(methods=["POST"])
def add_bs_dates(print_format: str):
    doc = _editable_classic_format(print_format)
    format_data, added = with_bs_dates(json.loads(doc.format_data), frappe.get_meta(doc.doc_type))
    doc.format_data = json.dumps(format_data)
    doc.save()
    return added


@frappe.whitelist(methods=["POST"])
def remove_bs_dates(print_format: str):
    doc = _editable_classic_format(print_format)
    format_data = json.loads(doc.format_data)
    kept = without_bs_dates(format_data)
    doc.format_data = json.dumps(kept)
    doc.save()
    return len(format_data) - len(kept)


def field_template_html(fieldname, label):
    """Beta builder template, laid out like its own Data field."""
    return (
        f"{TEMPLATE_MARKER}"
        f"{{% set bs = bs_date_text(doc.{fieldname}) %}}{{% if bs %}}"
        f'<div class="field {MARKER}"><div class="label">{{{{ _({_jinja_string(label)})|e }}}} (BS)</div>'
        f'<div class="value">{{{{ bs }}}}</div></div>{{% endif %}}'
    )


def sync_field_templates():
    """Create a "(BS)" Field Template per date field, for dragging into the Beta builder."""
    for doctype in TEMPLATE_DOCTYPES:
        if not frappe.db.exists("DocType", doctype):
            continue
        for df in frappe.get_meta(doctype).fields:
            if df.fieldtype not in DATE_FIELDTYPES or df.hidden or not FIELDNAME_RE.match(df.fieldname):
                continue
            # no `field` link, so Frappe adds it beside the AD date instead of replacing it
            name = f"{df.label or df.fieldname} (BS) - {doctype}"
            template = field_template_html(df.fieldname, df.label or df.fieldname)
            existing = frappe.db.get_value("Print Format Field Template", name, "template")
            if existing is None:
                frappe.get_doc(
                    {"doctype": "Print Format Field Template", "document_type": doctype, "template": template, "standard": 0}
                ).insert(ignore_permissions=True, set_name=name)
            elif TEMPLATE_MARKER in existing and existing != template:
                # deleting the marker line keeps hand edits
                frappe.db.set_value("Print Format Field Template", name, "template", template)
