"""Add the installed commit to Nepal Compliance's line in Help > About."""
import subprocess

import frappe
from frappe.utils import escape_html, getdate
from frappe.utils.change_log import get_versions as get_frappe_versions

from nepal_compliance.hooks import source_link

APP = "nepal_compliance"


@frappe.whitelist()
def get_versions():
    """Frappe's app versions, with this app's branch shown as "master - 2f4c378, 28 Dec 2026"."""
    versions = get_frappe_versions()
    commit = get_commit()
    if commit and APP in versions:
        branch, sha, day = commit
        # the About dialog puts branch into the page as HTML
        link = f'<a href="{source_link}/commit/{escape_html(sha)}" target="_blank">{escape_html(sha[:7])}</a>'
        versions[APP]["branch"] = f"{escape_html(branch)} - {link}, {day.day} {day:%b %Y}"
    return versions


def get_commit():
    """Return (branch, sha, date), or None when the commit isn't known."""
    path = frappe.get_app_source_path(APP)
    try:
        branch = _git(path, "rev-parse", "--abbrev-ref", "HEAD")
        sha, day = _git(path, "log", "-1", "--format=%H %cs").split()
        return branch, sha, getdate(day)
    except Exception:
        return None


def _git(path, *args):
    return subprocess.check_output(["git", "-C", path, *args], stderr=subprocess.DEVNULL, text=True).strip()
