import frappe

from nepal_compliance.custom_field import create_custom_fields


def execute():
    """Create the company stamp, user signature and Signed By fields on existing sites (idempotent)."""
    if frappe.db.db_type != "mariadb":
        return create_custom_fields(quiet=True)

    # adding a User column waits for every open transaction on tabUser; fail fast instead of freezing logins
    previous = frappe.db.sql("SELECT @@SESSION.lock_wait_timeout")[0][0]
    frappe.db.sql("SET SESSION lock_wait_timeout = 30")
    try:
        create_custom_fields(quiet=True)
    except frappe.QueryTimeoutError as e:
        raise Exception(
            "Could not add the stamp and signature fields: another connection kept a table busy for 30 seconds. "
            "Stop the web server, workers and scheduler, then run bench migrate again."
        ) from e
    finally:
        frappe.db.sql("SET SESSION lock_wait_timeout = %s", (int(previous),))
