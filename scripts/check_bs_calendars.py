#!/usr/bin/env python3
"""Check that the server and browser BS calendars agree on every month they both cover."""

import importlib.util
import json
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "nepal_compliance/nepali_date_utils/nepali_date.py"
BROWSER = ROOT / "nepal_compliance/public/js/nepali_date_lib.js"

# runs the shipped browser library and prints {year: [[days, ad_of_day_1], ...]}
NODE = """
const vm = require("vm"), fs = require("fs");
vm.runInThisContext(fs.readFileSync(process.argv[1], "utf8") + ";globalThis.lib = NepaliDateLib;");
const out = {};
for (let y = lib.REF_BS.year; lib.getDaysInYear(y); y++) {
  out[y] = [...Array(12).keys()].map(m => [lib.getDaysInMonth(y, m), lib.bsToAd(y, m, 1).toISOString().slice(0, 10)]);
}
console.log(JSON.stringify(out));
"""


def server_calendar():
    sys.modules["frappe"] = None  # use the module's plain-Python fallback
    spec = importlib.util.spec_from_file_location("nepali_date", SERVER)
    calendar = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(calendar)
    calendar._ensure_loaded()
    return {
        y: [(calendar.days_in_bs_month(y, m), calendar.bs_to_ad(y, m, 1)) for m in range(1, 13)]
        for y in sorted(calendar._bs_months)
    }


def browser_calendar():
    node = shutil.which("node") or sys.exit("node is needed to run the browser calendar")
    out = subprocess.run([node, "-e", NODE, BROWSER], capture_output=True, text=True, check=True).stdout
    return {
        int(y): [(days, date.fromisoformat(ad)) for days, ad in months]
        for y, months in json.loads(out).items()
    }


def main():
    server, browser = server_calendar(), browser_calendar()
    both = sorted(server.keys() & browser.keys())
    if not both:
        sys.exit("The two calendars share no years")

    print(f"Server BS years {min(server)}-{max(server)}, browser {min(browser)}-{max(browser)}, checking {both[0]}-{both[-1]}")
    problems = [
        f"BS {y}-{m:02d}: server {s[0]} days from {s[1]}, browser {b[0]} days from {b[1]}"
        for y in both
        for m, (s, b) in enumerate(zip(server[y], browser[y]), start=1)
        if s != b
    ]
    print("\n".join(problems) or "No differences")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
