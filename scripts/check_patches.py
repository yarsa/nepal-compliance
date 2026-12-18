#!/usr/bin/env python3
"""Check that patches.txt and the patches folder list the same patches."""

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "nepal_compliance"
PATCHES = APP / "patches"
# modules in the patches folder that aren't patches
NOT_PATCHES = {"nepal_compliance.patches.payroll_entry"}  # a Payroll Entry doc event, see hooks.py


def listed():
    entries = []
    for line in (APP / "patches.txt").read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line and not line.startswith("[") and not line.startswith("execute:"):
            entries.append(line.split()[0])
    return entries


def module_path(name):
    return ROOT.joinpath(*name.split(".")).with_suffix(".py")


def has_execute(path):
    tree = ast.parse(path.read_text(), filename=str(path))
    return any(isinstance(node, ast.FunctionDef) and node.name == "execute" for node in tree.body)


def main():
    entries = listed()
    on_disk = {
        ".".join(path.relative_to(ROOT).with_suffix("").parts)
        for path in PATCHES.rglob("*.py")
        if path.name != "__init__.py"
    }
    problems = [f"{name} is listed twice in patches.txt" for name in sorted({n for n in entries if entries.count(n) > 1})]
    for name in dict.fromkeys(entries):
        path = module_path(name)
        if not path.exists():
            problems.append(f"{name} is in patches.txt but {path.relative_to(ROOT)} doesn't exist")
        elif not has_execute(path):
            problems.append(f"{name} has no execute() function")
    for name in sorted(on_disk - set(entries) - NOT_PATCHES):
        problems.append(f"{name} isn't in patches.txt, so it never runs")

    print("\n".join(problems) or f"All {len(set(entries))} patches are listed and present")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
