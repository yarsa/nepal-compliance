#!/usr/bin/env python3
"""Check that every changed Frappe JSON file has a newer modified date than on the base branch.

Frappe's migrate skips a file whose modified date isn't newer than the copy in the
database, so a change without a new date never reaches existing sites. DocTypes are
left out: Frappe compares their content instead.

Usage: check_modified_dates.py <base commit>
"""

import json
import subprocess
import sys
from datetime import datetime


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def load(text):
    try:
        doc = json.loads(text)
    except ValueError:
        return None
    return doc if isinstance(doc, dict) and doc.get("doctype") and doc.get("modified") else None


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    base = sys.argv[1]
    changed = git("diff", "--name-only", "--diff-filter=M", f"{base}...HEAD", "--", "nepal_compliance/*.json").split()
    problems = []
    for path in changed:
        with open(path, encoding="utf-8") as f:
            new = load(f.read())
        old = load(git("show", f"{base}:{path}"))
        if not new or not old or new["doctype"] == "DocType" or new == old:
            continue
        if datetime.fromisoformat(new["modified"]) <= datetime.fromisoformat(old["modified"]):
            problems.append(f"{path}: changed, but modified is still {new['modified']}")

    print("\n".join(problems) or f"Checked {len(changed)} changed JSON files")
    if problems:
        print("\nSet modified to the current time in each file above, or existing sites won't get the change.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
