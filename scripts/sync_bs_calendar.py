#!/usr/bin/env python3
"""Write the BS calendar data file into the bundled JS date library."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "nepal_compliance/nepali_date_utils/data/bs_calendar.json"
JS_LIB = ROOT / "nepal_compliance/public/js/nepali_date_lib.js"
TABLE = re.compile(r"var c = \{[^}]*\}, E = ")


def js_table(years):
    rows = ", ".join(f"{year}: [{', '.join(str(days) for days in months)}]" for year, months in years.items())
    return f"var c = {{ {rows} }}, E = "


def main():
    years = json.loads(DATA.read_text())["years"]
    source = JS_LIB.read_text()
    if len(TABLE.findall(source)) != 1:
        sys.exit(f"calendar table not found in {JS_LIB}")
    updated = TABLE.sub(lambda _m: js_table(years), source)
    if updated != source:
        JS_LIB.write_text(updated)
        print(f"updated {JS_LIB.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
