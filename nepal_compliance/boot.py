import frappe

from nepal_compliance.utils import get_configured_vat_accounts

def get_boot_info(bootinfo):
    if frappe.session.user == "Guest":
        return

    try:
        user_doc = frappe.get_cached_doc("User", frappe.session.user)
        bootinfo["use_ad_date"] = bool(user_doc.get("use_ad_date", 0))
    except Exception:
        frappe.log_error(
            "Failed to retrieve User document for boot info",
            "Nepal Compliance"
        )
        bootinfo["use_ad_date"] = False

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


def use_app_logo(logo):
    return frappe.get_hooks("app_logo_url", app_name="nepal_compliance")[0] if logo == frappe.get_hooks("app_logo_url")[0] else logo


def set_app_logo(bootinfo):
    bootinfo.app_logo_url = use_app_logo(bootinfo.get("app_logo_url"))


def set_login_logo(context):
    if context.get("logo"):
        context.logo = use_app_logo(context.logo)
