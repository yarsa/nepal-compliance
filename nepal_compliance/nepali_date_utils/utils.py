import frappe
import re
from nepal_compliance.nepali_date_utils.nepali_date import bs_calendar_range, format_bs, format_bs_datetime
from datetime import date, datetime, time

def nepal_compliance_enabled() -> bool:
    try:
        settings = frappe.get_single("Nepal Compliance Settings")
        return bool(settings.enable_nepali_date)
    except Exception as e:
        frappe.log_error(f"Error checking Nepal Compliance settings: {e}", "Nepal Compliance Settings Check")
        return False

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
TIME_RE = re.compile(r"^\d{2}:\d{2}:\d{2}$")


def in_bs_calendar(value):
    """Whether the BS calendar covers this date; converting outside it would frappe.throw."""
    if isinstance(value, datetime):
        day = value.date()
    elif isinstance(value, date):
        day = value
    elif isinstance(value, str) and (DATE_RE.match(value) or DATETIME_RE.match(value)):
        try:
            day = date.fromisoformat(value[:10])
        except ValueError:
            return False
    else:
        return True
    first, last = bs_calendar_range()
    return first <= day <= last

def bs_date(value, numeric=False):
    """BS text in the site's BS format; numeric=True keeps month names out, e.g. for IRD files."""

    if not value or not in_bs_calendar(value):
        return value

    try:
        settings = frappe.get_cached_doc("Nepal Compliance Settings")
        if not settings.enable_nepali_date:
            return value
        fmt = settings.date_format or "YYYY-MM-DD"
    except Exception:
        return value
    if numeric and "MMMM" in fmt:
        fmt = "YYYY-MM-DD"

    if isinstance(value, datetime):
        return format_bs_datetime(value, f"{fmt} HH:mm:SS")

    if isinstance(value, date):
        return format_bs(value, fmt)

    if isinstance(value, time):
        return value.strftime("%H:%M:%S")

    if isinstance(value, str):
        if DATETIME_RE.match(value):
            return format_bs_datetime(value, f"{fmt} HH:mm:SS")

        if DATE_RE.match(value):
            return format_bs(value, fmt)

        if TIME_RE.match(value):
            return value

    return value


def bs_date_text(value):
    """BS text for a date, or "" when it cannot be shown in BS (Nepali dates off, outside the calendar)."""
    if not value or not isinstance(value, (date, str)):
        return ""
    converted = bs_date(value)
    return converted if converted != value and isinstance(converted, str) else ""


def _date_column(column):
    """(label, fieldname, is_dict) for a Date column, else None."""
    if isinstance(column, dict):
        if column.get("fieldtype") == "Date":
            return column.get("label"), column.get("fieldname"), True
        return None
    parts = str(column).split(":")
    if len(parts) > 1 and parts[1] == "Date":
        return parts[0], frappe.scrub(parts[0]), False
    return None


def add_bs_date_columns(columns, data):
    """Add a BS text column after each Date column, so exports carry both calendars."""
    if not nepal_compliance_enabled():
        return columns, data

    new_columns, added = [], []
    for index, column in enumerate(columns):
        new_columns.append(column)
        found = _date_column(column)
        if not found:
            continue
        label, fieldname, is_dict = found
        bs_label = f"{label} (BS)"
        new_columns.append(
            {"label": bs_label, "fieldname": f"{fieldname}_bs", "fieldtype": "Data", "width": 130}
            if is_dict
            else f"{bs_label}:Data:130"
        )
        added.append((index, fieldname))

    for position, row in enumerate(data):
        if isinstance(row, dict):
            for _index, fieldname in added:
                row[f"{fieldname}_bs"] = bs_date_text(row.get(fieldname))
        elif isinstance(row, (list, tuple)):
            if isinstance(row, tuple):
                row = data[position] = list(row)
            for index, _fieldname in reversed(added):
                row.insert(index + 1, bs_date_text(row[index]) if index < len(row) else "")
    return new_columns, data
