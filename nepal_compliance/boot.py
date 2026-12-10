import frappe

from nepal_compliance.nepali_date_utils.date_display import DEFAULT_DATE_DISPLAY, get_date_display
from nepal_compliance.utils import get_configured_vat_accounts

def get_boot_info(bootinfo):
    if frappe.session.user == "Guest":
        return

    try:
        bootinfo["date_display"] = get_date_display()
    except Exception:
        frappe.log_error(
            "Failed to read Date Display for boot info",
            "Nepal Compliance"
        )
        bootinfo["date_display"] = DEFAULT_DATE_DISPLAY
    bootinfo["use_ad_date"] = bootinfo["date_display"] == "AD Only"

    try:
        settings = frappe.get_cached_doc("Nepal Compliance Settings")
        bootinfo["nepal_compliance_enabled"] = bool(settings.enable_nepali_date)
        bootinfo["nepal_compliance"] = {
            "date_format": settings.date_format or "YYYY-MM-DD",
            "sales_invoice_print_formats": {
                row.company: row.print_format for row in settings.get("company_print_formats") or []
            },
            # each company's VAT ledgers, so a form labels its VAT line with that tax row's rate
            "vat_accounts": get_configured_vat_accounts(),
        }
    except Exception:
        frappe.log_error(
            "Failed to retrieve Nepal Compliance Settings for boot info",
            "Nepal Compliance"
        )
        bootinfo["nepal_compliance_enabled"] = False
        bootinfo["nepal_compliance"] = {
            "date_format": "YYYY-MM-DD",
            "sales_invoice_print_formats": {},
            "vat_accounts": {},
        }