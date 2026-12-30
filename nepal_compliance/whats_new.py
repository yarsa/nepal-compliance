import frappe
from frappe import _
from frappe.utils import get_datetime

# newest first; everyone sees an update without roles
UPDATES = [
    {
        "title": "Read your HR policy, the Labour Act and the minimum wage notice in one place",
        "date": "2026-12-30",
        "link": "/policies",
    },
    {
        "title": "Annual Sick Leave of more than 3 days in a row now needs a medical certificate",
        "date": "2026-12-30",
        "link": "/app/leave-application",
        "roles": ["Employee", "HR User", "HR Manager"],
    },
    {
        "title": "Unused home leave can be carried forward and paid out",
        "date": "2026-12-30",
        "link": "/app/leave-encashment",
        "roles": ["HR User", "HR Manager"],
    },
    {
        "title": "Payroll now applies the legal minimum wage",
        "date": "2026-12-30",
        "link": "/app/payroll-entry",
        "roles": ["HR Manager"],
    },
    {
        "title": "Bills that fail to reach IRD are sent again automatically",
        "date": "2026-12-29",
        "link": "/app/cbms-settings",
        "roles": ["Accounts Manager", "System Manager"],
    },
    {
        "title": "IRD Certification is now one page that shows your progress",
        "date": "2026-12-21",
        "link": "/app/ird-certification",
        "roles": ["System Manager"],
    },
    {
        "title": "See who can open or change what in the Permission Viewer",
        "date": "2026-12-17",
        "link": "/app/nc-permissions",
        "roles": ["System Manager"],
    },
]


def set_whats_new(bootinfo):
    """Put our updates in the bell's What's New tab, and keep Frappe's own news for System Managers."""
    roles = set(frappe.get_roles())
    items = [
        frappe._dict(
            title=_(update["title"]),
            app_name="nepal_compliance",
            app_title="Nepal Compliance",
            link=update["link"],
            posting_timestamp=f"{update['date']} 00:00:00",
        )
        for update in UPDATES
        if roles.intersection(update.get("roles") or roles)
    ]
    if "System Manager" in roles:
        items += bootinfo.get("changelog_feed") or []
    bootinfo["changelog_feed"] = sorted(items, key=lambda item: get_datetime(item["posting_timestamp"]), reverse=True)
