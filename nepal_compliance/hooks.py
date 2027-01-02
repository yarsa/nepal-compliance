app_name = "nepal_compliance"
app_title = "Nepal Compliance"
app_publisher = "Yarsa Labs Pvt. Ltd."
app_description = "ERPNext app to comply with Nepali laws and regulations"
app_email = "support@yarsalabs.com"
app_license = "GNU General Public License (v3)"
source_link = "https://github.com/yarsa/nepal-compliance"
app_logo_url = "/assets/nepal_compliance/icon/app-icon.svg"
app_home = "/desk/nepal-compliance"
required_apps = ["frappe/erpnext", "frappe/hrms"]


# Each item in the list will be shown as an app in the apps page
add_to_apps_screen = [
	{
		"name": app_name,
		"logo": "/assets/nepal_compliance/icon/app-icon.svg",
		"title": app_title,
		"route": app_home,
		"has_permission": "nepal_compliance.utils.check_app_permission",
	}
]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
app_include_css = [
    "/assets/nepal_compliance/css/nepali_calendar.css?v=sheet-2",
    "/assets/nepal_compliance/css/date.css?v=bs-calendar-2",
    "/assets/nepal_compliance/css/navbar_nepali_date.css?v=2",
    "/assets/nepal_compliance/css/nc_workspace.css?v=2",
    "/assets/nepal_compliance/css/policy_viewer.css?v=4"]

app_include_js = [
    "/assets/nepal_compliance/js/nepali_date_lib.js",
    "/assets/nepal_compliance/js/nepali_calendar_lib.js?v=sheet-5",
    "/assets/nepal_compliance/js/nepali_date_override.js?v=popover-1",
    "/assets/nepal_compliance/js/filter_patch.js",
    "/assets/nepal_compliance/js/formatter.js",
    "/assets/nepal_compliance/js/report_filter.js?v=popover-1",
    "/assets/nepal_compliance/js/ird_bs_dates.js?v=bs-ad-switch-2",
    "/assets/nepal_compliance/js/ird_month_picker.js",
    "/assets/nepal_compliance/js/ird_register.js?v=ird-checks-1",
    "/assets/nepal_compliance/js/icon_patch.js",
    "/assets/nepal_compliance/js/employee_benefit_claim.js",
    "/assets/nepal_compliance/js/onboarding_widget.js?v=onboarding-5",
    "/assets/nepal_compliance/js/navbar_nepali_date.js?v=2",
    "/assets/nepal_compliance/js/policy_viewer.js?v=5"]

boot_session = "nepal_compliance.boot.get_boot_info"
extend_bootinfo = ["nepal_compliance.boot.set_app_logo", "nepal_compliance.whats_new.set_whats_new"]
update_website_context = "nepal_compliance.boot.set_login_logo"

# include js, css files in header of web template
# web_include_css = "/assets/nepal_compliance/css/nepal_compliance.css"
# web_include_js = "/assets/nepal_compliance/js/nepal_compliance.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "nepal_compliance/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
    "Company": "public/js/validate.js",
    "Purchase Invoice": ["public/js/validate.js", "public/js/email.js", "public/js/purchase_invoice.js", "public/js/bill_summary.js", "public/js/field_help.js"],
    "Purchase Order": "public/js/field_help.js",
    "Sales Invoice": ["public/js/validate.js", "public/js/email.js", "public/js/sales_invoice.js", "public/js/bill_summary.js"],
    "Sales Order": ["public/js/sales_order.js", "public/js/bill_summary.js"],
    "Supplier": "public/js/validate.js",
    "Customer": "public/js/validate.js",
    "Salary Slip": "public/js/salary_slip.js",
    "Payroll Entry": "public/js/payroll_entry.js",
    "Payment Entry": "public/js/payment_entry.js",
    "Leave Application": "public/js/leave_application.js",
    "Leave Policy": "public/js/leave_policy.js"
}

doctype_list_js = {
    "Salary Component": "public/js/custom_button.js",
    "Leave Allocation": "public/js/utils.js",
    "Sales Invoice" : ["public/js/bulk_update_nepali_date.js", "public/js/sales_invoice_list.js"]
}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
doctype_calendar_js = {
    "Attendance": "public/js/bs_calendar_view.js",
    "Leave Application": "public/js/bs_calendar_view.js",
}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "nepal_compliance/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
jinja = {
    "methods": ["nepal_compliance.nepali_date_utils.nepali_date.format_bs",
                "nepal_compliance.nepali_date_utils.nepali_date.format_bs_datetime",
                "nepal_compliance.nepali_date_utils.utils.bs_date",
                "nepal_compliance.amount_in_words.nepali_money_in_words",
                "nepal_compliance.print_seal.get_print_seal",
                "nepal_compliance.invoice_pdf.get_print_count",
                "nepal_compliance.utils.vat_free_item_keys",
                ]
}

# Installation
# ------------
after_install = "nepal_compliance.install.install"
after_migrate = [
    "nepal_compliance.biometric_attendance.ensure_sync_role",
    "nepal_compliance.form_layout.apply_form_layout",
    "nepal_compliance.onboarding.sync_all",
    "nepal_compliance.home.ensure_home_block",
    "nepal_compliance.asset_chart.use_date_range",
    "nepal_compliance.certification_files.make_certification_files_private",
]
after_sync = ["nepal_compliance.custom_code.payroll.salary_structure.create_salary_structures",
              "nepal_compliance.custom_code.leave_type.leave_type.setup_default_leave_types"]

# Uninstallation
# ------------

before_uninstall = "nepal_compliance.uninstall.cleanup_salary_structures"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "nepal_compliance.utils.before_app_install"
# after_app_install = "nepal_compliance.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "nepal_compliance.utils.before_app_uninstall"
# after_app_uninstall = "nepal_compliance.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "nepal_compliance.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

has_permission = {
    "Policy Document": "nepal_compliance.policy_documents.has_permission",
}
permission_query_conditions = {
    "Policy Document": "nepal_compliance.policy_documents.get_query_conditions",
    "File": "nepal_compliance.policy_documents.get_file_query_conditions",
}

# DocType Class
# ---------------
# Override standard doctype classes
# `extend_doctype_class` does not exist in v15. `override_doctype_class` is only available mechanism
override_doctype_class = {  # nosemgrep: frappe-semgrep-rules.rules.override-doctype-class
    "Sales Invoice": "nepal_compliance.overrides.custom_sales_invoice.CustomSalesInvoice",
    "Salary Structure": "nepal_compliance.overrides.salary_structure.CustomSalaryStructure",
    "Employee Benefit Claim": "nepal_compliance.overrides.employee_benefit_claim.CustomEmployeeBenefitClaim",
    "Salary Slip": "nepal_compliance.overrides.salary_slip.CustomSalarySlip",
    "Payroll Entry": "nepal_compliance.overrides.salary_slip.CustomPayrollEntry",
    "Leave Policy Assignment": "nepal_compliance.custom_code.leave_allocation.monthly_leave_bs.LeavePolicyAssignment",
    "Leave Encashment": "nepal_compliance.overrides.leave_encashment.CustomLeaveEncashment",
    "Asset Depreciation Schedule": "nepal_compliance.overrides.asset_depreciation_schedule.CustomAssetDepreciationSchedule",
    "Purchase Invoice": "nepal_compliance.overrides.purchase_invoice.CustomPurchaseInvoice",
}

# Document Events
# ---------------
# Hook on document methods and events
doc_events = {
    "*": {
        "validate": "nepal_compliance.backdated_doctype_restriction.validate_backdate_and_sequence",
        "on_change": "nepal_compliance.onboarding.on_change",
    },
    "File": {
        "before_validate": [
            "nepal_compliance.nepal_compliance.doctype.ird_certification.ird_certification.require_private_file",
            "nepal_compliance.medical_certificate.require_private_certificate",
            "nepal_compliance.policy_documents.require_private_policy",
        ],
        "after_insert": "nepal_compliance.policy_documents.on_file_added",
    },
    "Leave Application": {
        "validate": "nepal_compliance.medical_certificate.check_medical_certificate",
        "on_update": "nepal_compliance.medical_certificate.record_paper_certificate",
    },
    "Employee": {
        "validate": "nepal_compliance.minimum_wage.inform_on_employee",
        "on_update": "nepal_compliance.biometric_attendance.on_employee_update",
    },
    "Item": {
        "validate": "nepal_compliance.utils.ensure_side_specific_item_tax_mappings",
    },
    "Item Group": {
        "validate": "nepal_compliance.utils.ensure_side_specific_item_tax_mappings",
    },
    "Company": {
        "validate": "nepal_compliance.print_seal.secure_company_stamp",
        "on_change": "nepal_compliance.print_seal.detach_company_stamp",
    },
    "User": {
        "validate": "nepal_compliance.print_seal.secure_user_signature",
    },
    "Purchase Invoice" : {
        "on_trash": "nepal_compliance.utils.prevent_invoice_deletion",
        "before_insert": "nepal_compliance.utils.set_vat_numbers",
        "before_validate": [
            "nepal_compliance.pan_supplier.set_pan_bill_from_supplier",
            "nepal_compliance.excise.fold_excise_into_item_rate",
            "nepal_compliance.utils.apply_side_specific_vat_template",
            "nepal_compliance.utils.apply_vat_exemption_for_nontaxable_items",
        ],
        "validate": [
            "nepal_compliance.ird_country.set_invoice_party_country",
            "nepal_compliance.utils.set_taxable_amounts",
            "nepal_compliance.utils.validate_duplicate_bill_no",
        ],
        "on_submit": "nepal_compliance.qr_code.create_qr_code",
        "before_submit": ["nepal_compliance.utils.bill_no_required", "nepal_compliance.utils.require_purchase_invoice_attachment"]
    },
    "Sales Invoice" : {
        "autoname": "nepal_compliance.utils.custom_autoname",
        "before_insert": [
            "nepal_compliance.utils.set_manual_sales_invoice_name",
            "nepal_compliance.utils.set_vat_numbers",
        ],
        "before_validate": [
            "nepal_compliance.excise.fold_excise_into_item_rate",
            "nepal_compliance.utils.apply_side_specific_vat_template",
            "nepal_compliance.utils.apply_vat_exemption_for_nontaxable_items",
        ],
        "before_submit": [
            "nepal_compliance.utils.require_manual_sales_invoice_attachment",
            "nepal_compliance.cbms_api.check_before_submit",
            "nepal_compliance.utils.set_signed_by",
        ],
        "on_submit": "nepal_compliance.cbms_api.post_sales_invoice_or_return_to_cbms",
        "onload": "nepal_compliance.cbms_api.set_cbms_onload",
        "before_cancel": "nepal_compliance.cbms_api.block_cancel_after_cbms",
        # on_change runs after every app's on_submit
        "on_change": "nepal_compliance.invoice_pdf.attach_invoice_pdf",
        "before_update_after_submit": "nepal_compliance.cbms_api.keep_what_ird_has",
        "on_update_after_submit": "nepal_compliance.invoice_pdf.clear_not_attached_tag",
        "validate": [
            "nepal_compliance.ird_country.set_invoice_party_country",
            "nepal_compliance.qr_code.create_qr_code",
            "nepal_compliance.utils.load_nepali_date",
            "nepal_compliance.utils.set_taxable_amounts",
            "nepal_compliance.utils.validate_manual_sales_invoice_name",
        ]
    },
    "Sales Order" : {
        "validate": [
            "nepal_compliance.utils.load_nepali_date",
            "nepal_compliance.utils.set_taxable_amounts",
        ]
    },
    "Purchase Order": {
        "before_validate": "nepal_compliance.pan_supplier.set_pan_bill_from_supplier",
    },
    "Payment Entry": {
        "before_validate": "nepal_compliance.customer_tds.apply_customer_tds",
    },
    "Supplier": {
        "validate": "nepal_compliance.pan_supplier.validate_non_vat_supplier",
    },
    "Salary Slip": {
        "after_insert": "nepal_compliance.patches.payroll_entry.execute",
    }
}
# Scheduled Tasks
# ---------------
scheduler_events = {
    "daily": [
        "nepal_compliance.custom_code.leave_allocation.scheduled_tasks.run_daily_bs_tasks",
        "nepal_compliance.biometric_attendance.delete_old_logs",
        "nepal_compliance.cbms_api.notify_failed_invoices",
        "nepal_compliance.policy_documents.notify_started_policies",
    ],
    "hourly": [
        "nepal_compliance.biometric_attendance.retry_mapped_logs",
        "nepal_compliance.patches.add_bill_discount_fields.resume",
        "nepal_compliance.cbms_api.fail_stuck_invoices",
    ],
    "hourly_long": [
        "nepal_compliance.cbms_api.retry_failed_invoices",
    ],
    "cron": {
        "*/15 * * * *": ["nepal_compliance.biometric_attendance.check_device_sync"],
    },
}

# Testing
# -------

before_tests = "nepal_compliance.install.before_tests"

# Overriding Methods
# ------------------------------

override_whitelisted_methods = {
    "frappe.desk.desktop.update_onboarding_step": "nepal_compliance.onboarding.update_onboarding_step",
    "frappe.utils.change_log.get_versions": "nepal_compliance.app_versions.get_versions",
    "hrms.payroll.doctype.payroll_entry.payroll_entry.get_end_date": "nepal_compliance.overrides.payroll_dates.get_end_date",
}

# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "nepal_compliance.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["nepal_compliance.utils.before_request"]
# after_request = ["nepal_compliance.utils.after_request"]

# Job Events
# ----------
# before_job = ["nepal_compliance.utils.before_job"]
# after_job = ["nepal_compliance.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"nepal_compliance.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

purchase_sales = ["Purchase Invoice", "Sales Invoice"]

doctype_lists = ["Asset","Asset Capitalization","Asset Repair","Dunning","Invoice Discounting","Journal Entry",
                 "Landed Cost Voucher","Payment Entry","Period Closing Voucher","Process Deferred Accounting","Purchase Invoice",
                 "Purchase Receipt","POS Invoice","Sales Invoice","Stock Entry","Stock Reconciliation"]

# amount in words with lakh, crore, arba and kharba, after ERPNext sets it
AMOUNT_IN_WORDS_DOCTYPES = (
    "Quotation", "Sales Order", "Delivery Note", "Sales Invoice", "POS Invoice",
    "Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice", "Subcontracting Receipt",
    "Payment Entry", "Journal Entry", "Salary Slip",
)
for _doctype in AMOUNT_IN_WORDS_DOCTYPES:
    _events = doc_events.setdefault(_doctype, {})
    for _event in ("validate", "before_update_after_submit"):
        _existing = _events.get(_event) or []
        _events[_event] = ([_existing] if isinstance(_existing, str) else list(_existing)) + [
            "nepal_compliance.amount_in_words.set_amount_in_words"
        ]
