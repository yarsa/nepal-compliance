import frappe
from datetime import date, datetime
import re, threading

from nepal_compliance.nepali_date_utils.nepali_date import (
    bs_calendar_range,
    format_bs,
    format_bs_datetime,
)

DATE_REGEX = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATETIME_REGEX = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")

_patch_lock = threading.Lock()

# Cache helpers (TTL based)
def is_bs_enabled():
    key = "nepal_compliance:bs_enabled"
    cached = frappe.cache().get_value(key)
    if cached is not None:
        return cached

    try:
        enabled = bool(
            frappe.get_single("Nepal Compliance Settings").enable_nepali_date
        )
        frappe.cache().set_value(key, enabled, expires_in_sec=300)
        return enabled
    except Exception:
        return False


def get_bs_date_format():
    key = "nepal_compliance:date_format"
    cached = frappe.cache().get_value(key)
    if cached is not None:
        return cached

    try:
        fmt = (
            frappe.get_single("Nepal Compliance Settings").date_format
            or "YYYY-MM-DD"
        )
        frappe.cache().set_value(key, fmt, expires_in_sec=300)
        return fmt
    except Exception:
        return "YYYY-MM-DD"

def _in_bs_calendar(value):
    """Whether the bundled BS calendar covers this date, so converting it cannot fail.

    A date past the calendar (e.g. ERPNext's 2099-12-31 Item End of Life) stays in AD.
    Checking first matters: a failed conversion raises through frappe.throw, which
    queues its message for the user even when the error is caught.
    """
    if isinstance(value, datetime):
        day = value.date()
    elif isinstance(value, date):
        day = value
    elif isinstance(value, str) and (DATE_REGEX.match(value) or DATETIME_REGEX.match(value)):
        try:
            day = date.fromisoformat(value[:10])
        except ValueError:
            return False
    else:
        return True
    first, last = bs_calendar_range()
    return first <= day <= last

def _convert_to_bs_if_date(value):
    if not value or not is_bs_enabled() or not _in_bs_calendar(value):
        return value

    fmt = get_bs_date_format()

    try:
        if isinstance(value, datetime):
            return format_bs_datetime(value, f"{fmt} HH:mm:SS")

        if isinstance(value, date):
            return format_bs(value, fmt)

        if isinstance(value, str):
            if DATE_REGEX.match(value):
                return format_bs(value, fmt)
            if DATETIME_REGEX.match(value):
                return format_bs_datetime(value, f"{fmt} HH:mm:SS")

    except Exception:
        frappe.log_error(
            frappe.get_traceback(),
            "Nepal Compliance BS conversion failed"
        )

    return value

# Tokens format_bs / format_bs_datetime understand. "MM(?!M)" so "MMM" is not read as "MM" + "M".
_BS_TOKENS = re.compile(r"YYYY|M_NP|M_S|D_S|MM(?!M)|DD|HH|mm|SS|(?<![A-Za-z])[MD](?![A-Za-z])")


def _bs_can_render(fmt):
    """True when every letter in fmt is a BS token, so the BS formatter renders it fully.

    Gregorian tokens such as MMM, MMMM, ddd or Do, and Frappe's lowercase system
    formats like dd-mm-yyyy, are left to Frappe's own formatdate.
    """
    if not fmt:
        return True
    return not re.search(r"[A-Za-z]", _BS_TOKENS.sub("", fmt))


def apply_runtime_patches():
    with _patch_lock:
        if getattr(frappe.flags, "nepal_compliance_patched", False):
            return

        frappe.flags.nepal_compliance_patched = True

        from frappe.utils import formatdate as _orig_formatdate
        from frappe.utils.xlsxutils import make_xlsx as _orig_make_xlsx
        from frappe.utils.csvutils import to_csv as _orig_to_csv
        from frappe import format_value as _orig_format_value

        def patched_format_value(value, df=None, *args, **kwargs):
            fieldtype = None
            if isinstance(df, dict):
                fieldtype = df.get("fieldtype")
            elif df and hasattr(df, "fieldtype"):
                fieldtype = df.fieldtype

            if fieldtype in ("Date", "Datetime") and is_bs_enabled():
                converted = _convert_to_bs_if_date(value)
                if converted != value:
                    return converted

            return _orig_format_value(value, df, *args, **kwargs)

        def patched_formatdate(string_date=None, format_string=None, parse_day_first=False, format=None):
            # Same signature as frappe.utils.format_date, so callers passing
            # format_string= or parse_day_first= by keyword keep working.
            # `format` is kept as an alias for older callers of this patch.
            value = string_date
            fmt = format_string if format_string is not None else format

            def original():
                return _orig_formatdate(value, fmt, parse_day_first)

            if not is_bs_enabled() or parse_day_first or not _bs_can_render(fmt):
                return original()

            if not value:
                return value

            if not _in_bs_calendar(value):
                return original()

            try:
                if fmt:
                    if isinstance(value, datetime):
                        return format_bs_datetime(value, fmt)
                    return format_bs(value, fmt)

                return _convert_to_bs_if_date(value)

            except Exception:
                return original()

        def patched_make_xlsx(data, *args, **kwargs):
            # Only the rows are changed. Every other argument goes through as given,
            # so arguments Frappe adds (styles in version 16) keep working.
            if not is_bs_enabled():
                return _orig_make_xlsx(data, *args, **kwargs)

            converted = []
            for row in data:
                new_row = []
                for cell in row:
                    val = _convert_to_bs_if_date(cell)

                    if isinstance(val, (date, datetime)):
                        val = str(val)

                    new_row.append(val)
                converted.append(new_row)

            return _orig_make_xlsx(converted, *args, **kwargs)

        def patched_to_csv(data):
            if not is_bs_enabled():
                return _orig_to_csv(data)

            return _orig_to_csv(
                [[_convert_to_bs_if_date(c) for c in row] for row in data]
            )

        frappe.format_value = patched_format_value
        frappe.utils.formatdate = patched_formatdate
        frappe.utils.xlsxutils.make_xlsx = patched_make_xlsx
        frappe.utils.csvutils.to_csv = patched_to_csv