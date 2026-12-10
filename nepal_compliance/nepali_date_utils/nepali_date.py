from __future__ import annotations
import json, os, threading, re
from datetime import date, datetime, timedelta
from typing import Dict, List, Union

try:
    import frappe
    HAS_FRAPPE = True
    def _to_date(v):
        """Coerce a value to date via Frappe."""
        return frappe.utils.getdate(v)
    def _to_datetime(v):
        """Coerce a value to datetime via Frappe."""
        return frappe.utils.get_datetime(v)
    def _throw(msg):
        """Raise a Frappe validation error."""
        frappe.throw(msg)
    def _log(msg):
        """Write a Frappe error log entry."""
        frappe.log_error(msg)
except ModuleNotFoundError as exc:
    if getattr(exc, "name", None) != "frappe":
        raise
    HAS_FRAPPE = False
    def _to_date(v):
        """Coerce a value to date without Frappe."""
        return date.fromisoformat(str(v))
    def _to_datetime(v):
        """Coerce a value to datetime without Frappe."""
        return datetime.fromisoformat(str(v))
    class NepaliDateError(Exception): pass
    def _throw(msg):
        """Raise NepaliDateError when Frappe is unavailable."""
        raise NepaliDateError(msg)
    def _log(msg):
        """Print a date-conversion error when Frappe is unavailable."""
        print("NepaliDateError:", msg)

CALENDAR_FILENAME = "bs_calendar.json"
# set from the calendar file's reference day when it loads
BASE_AD: date = None
BASE_BS_YEAR, BASE_BS_MONTH, BASE_BS_DAY = None, 1, 1

NEPALI_MONTHS = ["", "बैशाख", "जेठ", "असार", "साउन",
                 "भदौ", "असोज", "कार्तिक", "मंसिर",
                 "पुष", "माघ", "फागुन", "चैत"]

# same spelling as the JS date library's month names
ENGLISH_MONTHS = ["", "Baishakh", "Jestha", "Ashadh", "Shrawan", "Bhadra", "Ashwin",
                  "Kartik", "Mangsir", "Poush", "Magh", "Falgun", "Chaitra"]

_bs_months: Dict[int, List[int]] = {}
_loaded = False
_range = None
_lock = threading.Lock()


def _calendar_path() -> str:
    """Absolute path of the bundled BS calendar data file."""
    if HAS_FRAPPE:
        app_path = frappe.get_app_path("nepal_compliance")
        return os.path.join(app_path, "nepali_date_utils", "data", CALENDAR_FILENAME)
    return os.path.join(os.path.dirname(__file__), "data", CALENDAR_FILENAME)


def read_calendar_file() -> dict:
    """The calendar data file as stored: its reference day and BS month lengths."""
    path = _calendar_path()
    safe_base = os.path.abspath(os.path.dirname(__file__))
    full_path = os.path.abspath(path)
    if not full_path.startswith(safe_base + os.sep):
        _throw("Invalid file path")
    try:
        # nosemgrep: frappe-semgrep-rules.rules.security.frappe-security-file-traversal
        with open(full_path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        _throw(f"Failed to read calendar file {path}: {e}")


def load_calendar() -> None:
    """Load BS month lengths from the calendar data file into the process cache."""
    global _loaded, _bs_months, BASE_AD, BASE_BS_YEAR
    if _loaded:
        return

    with _lock:
        if _loaded:
            return

        data = read_calendar_file()
        parsed: Dict[int, List[int]] = {}
        for key, months in data["years"].items():
            year = int(key)
            if len(months) != 12 or any(int(m) <= 0 for m in months):
                _throw(f"Invalid month lengths for BS year {year}: {months}")
            total = sum(months)
            # 2096 is published with 364 days
            if total not in (365, 366) and not (year == 2096 and total == 364):
                _throw(f"BS year {year} has {total} days: {months}")
            parsed[year] = [int(m) for m in months]

        years = sorted(parsed)
        if not years:
            _throw("No BS years found in the calendar file")
        for prev, nxt in zip(years, years[1:]):
            if nxt != prev + 1:
                _throw(f"Missing BS year in calendar: {prev + 1}")

        ref_year, ref_month, ref_day = (int(x) for x in data["reference"]["bs"].split("-"))
        if (ref_year, ref_month, ref_day) != (years[0], 1, 1):
            _throw("Calendar reference must be the first day of the first BS year")

        BASE_AD = date.fromisoformat(data["reference"]["ad"])
        BASE_BS_YEAR = ref_year
        _bs_months = parsed
        _loaded = True


def _ensure_loaded():
    """Load the calendar cache if it has not been loaded yet."""
    if not _loaded:
        load_calendar()


def days_in_bs_month(year: int, month: int) -> int:
    """Number of days in BS year-month (1-indexed month)."""
    _ensure_loaded()
    if year not in _bs_months:
        _throw(f"Year {year} outside supported BS range {min(_bs_months)}–{max(_bs_months)}")
    if not 1 <= month <= 12:
        _throw("Month must be between 1 and 12")
    return _bs_months[year][month - 1]


def _validate_bs(year: int, month: int, day: int):
    """Raise if the BS year-month-day is outside the calendar."""
    max_day = days_in_bs_month(year, month)
    if not (1 <= day <= max_day):
        _throw(f"Invalid BS day {day} for {year}-{month} (max {max_day})")


def _d(v):
    """Coerce a value to datetime.date."""
    if isinstance(v, date) and not isinstance(v, datetime):
        return v
    if isinstance(v, datetime):
        return v.date()
    d = _to_date(v)
    if d is None:
        _throw(f"Invalid AD date input: {v}")
    return d


def _dt(v):
    """Coerce a value to datetime.datetime."""
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime.combine(v, datetime.min.time())
    dt = _to_datetime(v)
    if dt is None:
        _throw(f"Invalid datetime input: {v}")
    return dt


def ad_to_bs(ad: Union[str, date, datetime]):
    """Convert an AD date to a BS year/month/day dict."""
    _ensure_loaded()

    ad_date = _d(ad)
    if ad_date < BASE_AD:
        _throw(f"AD date before supported range {BASE_AD}")

    delta = (ad_date - BASE_AD).days
    y, m, d = BASE_BS_YEAR, BASE_BS_MONTH, BASE_BS_DAY

    max_year = max(_bs_months)
    for year in range(BASE_BS_YEAR, max_year + 1):
        days_in_year = sum(_bs_months[year])
        if delta >= days_in_year:
            delta -= days_in_year
            y += 1
        else:
            break

    if delta and y > max_year:
        _throw("Exceeded available BS calendar data.")
    while delta:
        dim = _bs_months[y][m - 1]
        d += 1
        if d > dim:
            d = 1
            m += 1
            if m > 12:
                m = 1
                y += 1
                if y not in _bs_months:
                    _throw("Exceeded available BS calendar data.")
        delta -= 1

    return {"year": y, "month": m, "day": d}


def bs_calendar_range():
    """First and last AD dates the bundled BS calendar covers."""
    global _range
    if _range is None:
        _ensure_loaded()
        days = sum(sum(months) for months in _bs_months.values())
        _range = (BASE_AD, BASE_AD + timedelta(days=days - 1))
    return _range


def bs_to_ad(year: int, month: int, day: int) -> date:
    """Convert a BS year/month/day to an AD date."""
    _ensure_loaded()
    _validate_bs(year, month, day)

    ad = BASE_AD

    for y in range(BASE_BS_YEAR, year):
        ad += timedelta(days=sum(_bs_months[y]))

    for m in range(1, month):
        ad += timedelta(days=_bs_months[year][m - 1])

    ad += timedelta(days=day - 1)
    return ad


def _safe_replace(fmt: str, mapping: Dict[str, str]) -> str:
    """Replace date-format tokens, including legacy standalone M and D."""

    # Replaces known tokens and support legacy M and D only when used as standalone tokens (e.g. YYYY.M.D, YYYY-M-D).

    # Replace explicit tokens first
    tokens = sorted(mapping, key=len, reverse=True)
    pattern = "|".join(re.escape(t) for t in tokens)
    result = re.sub(pattern, lambda m: mapping[m.group(0)], fmt)

    # Legacy compatibility: standalone M and D
    result = re.sub(r'(?<![A-Za-z])M(?![A-Za-z])', mapping["M_S"], result)
    result = re.sub(r'(?<![A-Za-z])D(?![A-Za-z])', mapping["D_S"], result)

    return result


def format_bs(ad_date, fmt="YYYY-MM-DD"):
    """Format an AD date as a BS string using the given token pattern."""
    bs = ad_to_bs(ad_date)
    return _safe_replace(fmt, {
        "YYYY": str(bs["year"]),
        "MM": f"{bs['month']:02d}",
        "DD": f"{bs['day']:02d}",
        "M_S": str(bs["month"]),
        "D_S": str(bs["day"]),
        "M_NP": NEPALI_MONTHS[bs["month"]],
        "MMMM": ENGLISH_MONTHS[bs["month"]],
    })


def format_bs_datetime(ad_dt, fmt="YYYY-MM-DD HH:mm:SS"):
    """Format an AD datetime as a BS string using the given token pattern."""
    dt = _dt(ad_dt)
    bs = ad_to_bs(dt.date())
    return _safe_replace(fmt, {
        "YYYY": str(bs["year"]),
        "MM": f"{bs['month']:02d}",
        "DD": f"{bs['day']:02d}",
        "M_NP": NEPALI_MONTHS[bs["month"]],
        "MMMM": ENGLISH_MONTHS[bs["month"]],
        "M_S": str(bs["month"]),
        "D_S": str(bs["day"]),
        "HH": f"{dt.hour:02d}",
        "mm": f"{dt.minute:02d}",
        "SS": f"{dt.second:02d}",
    })

__all__ = ["ad_to_bs", "bs_calendar_range", "bs_to_ad", "days_in_bs_month", "format_bs", "format_bs_datetime"]