import frappe
from frappe.utils import cint, getdate
from hrms.payroll.doctype.payroll_entry.payroll_entry import get_end_date as hrms_get_end_date

from nepal_compliance.nepali_date_utils.bs_periods import end_of
from nepal_compliance.nepali_date_utils.nepali_date import ad_to_bs


@frappe.whitelist()
def get_end_date(start_date: str | None = None, frequency: str | None = None):
    if (frequency or "Monthly").lower() != "monthly" or not start_date or uses_ad_date():
        return hrms_get_end_date(start_date, frequency)

    bs = ad_to_bs(getdate(start_date))
    return {"end_date": str(end_of(bs["year"], bs["month"]))}


def uses_ad_date():
    return cint(frappe.db.get_value("User", frappe.session.user, "use_ad_date"))
