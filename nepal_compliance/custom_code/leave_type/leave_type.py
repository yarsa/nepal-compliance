import frappe

HOME_LEAVE = "Annual Home Leave"
HOME_LEAVE_DAYS = 18
LEAVE_ENCASHMENT = "Leave Encashment"
HOME_LEAVE_SETTINGS = {
    # HRMS counts carried-forward days in this maximum too; the leave policy sets the days a year
    "max_leaves_allowed": 0,
    "is_carry_forward": 1,
    "maximum_carry_forwarded_leaves": 90,
    "allow_encashment": 1,
    "max_encashable_leaves": 0,
    "earning_component": LEAVE_ENCASHMENT,
}


def set_up_leave_encashment():
    """Make sure the payout has its own salary component and is paid in full, even in a month with unpaid days."""
    if frappe.db.exists("Salary Component", LEAVE_ENCASHMENT):
        frappe.db.set_value("Salary Component", LEAVE_ENCASHMENT, "depends_on_payment_days", 0)
        return
    frappe.get_doc(
        {
            "doctype": "Salary Component",
            "salary_component": LEAVE_ENCASHMENT,
            "salary_component_abbr": "LE",
            "type": "Earning",
            "is_tax_applicable": 1,
            "depends_on_payment_days": 0,
        }
    ).insert(ignore_permissions=True)


def check_if_leave_type_exists(leave_type_name):
    return frappe.db.exists("Leave Type", {"leave_type_name": leave_type_name})

def create_leave_type(leave_type_name, max_leaves_allowed, applicable_after, 
                     max_continuous_days_allowed=None, is_earned_leave=1,
                     earned_leave_frequency="Monthly", allocate_on_day="First Day",
                     rounding="0.5", is_carry_forward=0, include_holiday=1,
                     allow_encashment=0, maximum_carry_forwarded_leaves=None,
                     max_encashable_leaves=None, earning_component=None,
                     medical_certificate_required_after=0):

    doc = frappe.new_doc("Leave Type")
    doc.leave_type_name = leave_type_name
    doc.max_leaves_allowed = max_leaves_allowed
    doc.applicable_after = applicable_after
    doc.max_continuous_days_allowed = max_continuous_days_allowed
    doc.medical_certificate_required_after = medical_certificate_required_after
    doc.is_earned_leave = is_earned_leave
    doc.earned_leave_frequency = earned_leave_frequency
    doc.allocate_on_day = allocate_on_day
    doc.rounding = rounding
    doc.include_holiday = include_holiday
    doc.is_carry_forward = is_carry_forward

    if is_carry_forward:
        doc.maximum_carry_forwarded_leaves = maximum_carry_forwarded_leaves
    
    if allow_encashment:
        doc.allow_encashment = allow_encashment
        doc.max_encashable_leaves = max_encashable_leaves
    
    if earning_component:
        if earning_component == LEAVE_ENCASHMENT:
            set_up_leave_encashment()
        doc.earning_component = earning_component
    
    doc.save()
    return doc

def setup_default_leave_types():
    leave_types = [
        {
            # Home Leave
            "leave_type_name": HOME_LEAVE,
            "applicable_after": "20",
            "allocate_on_day": "First Day",
            **HOME_LEAVE_SETTINGS
        },
        {
            # Sick Leave
            "leave_type_name": "Annual Sick Leave",
            "max_leaves_allowed": "12",
            "applicable_after": "0",
            "medical_certificate_required_after": "3",
            "is_carry_forward": 1,
            "maximum_carry_forwarded_leaves": "45",
            "allow_encashment": 1,
            "max_encashable_leaves": "45",
            "earning_component": LEAVE_ENCASHMENT,
            "allocate_on_day": "Last Day"
        }
    ]

    for leave_type in leave_types:
        if not check_if_leave_type_exists(leave_type["leave_type_name"]):
            create_leave_type(**leave_type)
            frappe.msgprint(f"Created new leave type: {leave_type['leave_type_name']}")
        else:
            frappe.msgprint(f"Leave type {leave_type['leave_type_name']} already exists, skipping creation")