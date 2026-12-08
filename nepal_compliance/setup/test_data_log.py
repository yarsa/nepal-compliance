import json

import frappe
from frappe.utils import now

SETTINGS = "IRD Certification"
TEST_COMPANY = "Test Pvt Ltd"


def read():
    raw = frappe.db.get_single_value(SETTINGS, "test_data_log")
    try:
        return json.loads(raw) if raw else []
    except ValueError:
        return []


def add(action, doctype, name, note=""):
    entries = read()
    entries.append({"time": now(), "action": action, "doctype": doctype, "name": name, "note": note})
    frappe.db.set_single_value(SETTINGS, "test_data_log", json.dumps(entries))


def owned():
    records = []
    for entry in read():
        key = (entry["doctype"], entry["name"])
        if entry["action"] == "Created" and key not in records:
            records.append(key)
        elif entry["action"] == "Deleted" and key in records:
            records.remove(key)
    return records


def insert(values, **kwargs):
    doc = frappe.get_doc(values).insert(**kwargs)
    add("Created", doc.doctype, doc.name)
    return doc
