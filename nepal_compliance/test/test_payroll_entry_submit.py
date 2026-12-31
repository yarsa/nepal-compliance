from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_years, get_first_day, get_last_day, today
from erpnext.accounts.utils import FiscalYearError, get_fiscal_year

from nepal_compliance.overrides.salary_slip import CustomPayrollEntry, CustomSalarySlip

COMPANY = "_Test Payroll Submit"
COMPONENT = "_Test Submit Basic"


def make(doctype, **values):
    doc = frappe.get_doc({"doctype": doctype, **values})
    doc.flags.ignore_mandatory = True
    return doc.insert(ignore_permissions=True)


class TestSubmitSalarySlips(FrappeTestCase):
    """Salary Slips and their accrual Journal Entry are posted together or not at all."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # everything here is rolled back at the end, so nothing may be committed on the way
        commit = patch.object(frappe.db, "commit")
        commit.start()
        cls.addClassCleanup(commit.stop)

        make("Company", company_name=COMPANY, abbr="_TPS", default_currency="NPR", country="Nepal")
        try:
            get_fiscal_year(today(), company=COMPANY)
        except FiscalYearError:
            make(
                "Fiscal Year", year="_Test Payroll Submit", year_start_date=today(),
                year_end_date=add_days(add_years(today(), 1), -1), companies=[{"company": COMPANY}],
            )
        cls.payable = make(
            "Account", account_name="_Test Salary Payable", company=COMPANY,
            parent_account="Accounts Payable - _TPS",
        ).name
        cls.expense = frappe.db.get_value("Account", {"company": COMPANY, "root_type": "Expense", "is_group": 0})
        make(
            "Holiday List", holiday_list_name=COMPANY, from_date=add_days(today(), -400), to_date=add_days(today(), 400)
        )
        make("Salary Component", salary_component=COMPONENT, salary_component_abbr="_TSB", type="Earning")
        cls.structure = make(
            "Salary Structure", __newname=COMPANY, company=COMPANY, currency="NPR", payroll_frequency="Monthly",
            is_active="Yes", earnings=[{"salary_component": COMPONENT, "amount": 1000}],
        )
        cls.structure.submit()

    def setUp(self):
        frappe.db.savepoint("before_test")
        self.set_account(self.expense)
        self.entry = frappe.new_doc("Payroll Entry")
        self.entry.update(
            {
                "company": COMPANY, "currency": "NPR", "exchange_rate": 1, "payroll_frequency": "Monthly",
                "start_date": get_first_day(today()), "end_date": get_last_day(today()), "posting_date": today(),
                "payroll_payable_account": self.payable,
                "cost_center": frappe.db.get_value("Cost Center", {"company": COMPANY, "is_group": 0}),
            }
        )
        for name in ("One", "Two"):
            employee = make(
                "Employee", first_name=name, company=COMPANY, status="Active", holiday_list=COMPANY,
                gender=frappe.db.get_value("Gender", {}), date_of_birth="1995-01-01", date_of_joining="2020-01-01",
            )
            make(
                "Salary Structure Assignment", employee=employee.name, salary_structure=self.structure.name,
                company=COMPANY, currency="NPR", base=1000, from_date="2020-01-01",
                payroll_payable_account=self.payable,
            ).submit()
            self.entry.append("employees", {"employee": employee.name})
        self.entry.insert()
        self.entry.submit()
        self.employees = [row.employee for row in self.entry.employees]

    def tearDown(self):
        frappe.db.rollback(save_point="before_test")
        frappe.clear_cache()

    def set_account(self, account):
        component = frappe.get_doc("Salary Component", COMPONENT)
        component.accounts = []
        if account:
            component.append("accounts", {"company": COMPANY, "account": account})
        component.save()
        frappe.db.value_cache.clear()

    def press_button(self):
        """Submit Salary Slips. A full rollback goes back to here and not to before the test's own records."""
        rollback = frappe.db.rollback
        frappe.db.savepoint("before_button")
        with patch.object(
            frappe.db, "rollback", lambda *, save_point=None: rollback(save_point=save_point or "before_button")
        ):
            frappe.get_doc("Payroll Entry", self.entry.name).submit_salary_slips()
        self.entry.reload()

    def slips(self):
        """{employee: (docstatus, has a Journal Entry)}"""
        rows = frappe.get_all(
            "Salary Slip", {"payroll_entry": self.entry.name}, ["employee", "docstatus", "journal_entry"]
        )
        return {row.employee: (row.docstatus, bool(row.journal_entry)) for row in rows}

    def test_missing_account_rolls_back_slips_and_allows_retry(self):
        self.set_account(None)
        self.press_button()
        self.assertEqual(self.slips(), dict.fromkeys(self.employees, (0, False)))
        self.assertEqual(self.entry.status, "Failed")
        self.assertIn(COMPONENT, self.entry.error_message)

        self.set_account(self.expense)
        self.press_button()
        self.assertEqual(self.slips(), dict.fromkeys(self.employees, (1, True)))
        self.assertEqual(self.entry.status, "Submitted")
        self.assertFalse(self.entry.error_message)

    def test_on_submit_failure_rolls_back_only_failing_slip(self):
        def on_submit(slip):
            if slip.employee == self.employees[0]:
                raise frappe.ValidationError("on_submit failed")

        with patch.object(CustomSalarySlip, "on_submit", on_submit):
            self.press_button()
        self.assertEqual(self.slips(), {self.employees[0]: (0, False), self.employees[1]: (1, True)})

    def test_all_slips_failing_marks_payroll_entry_failed(self):
        self.entry.db_set("status", "Queued")
        with patch.object(CustomSalarySlip, "on_submit", side_effect=frappe.ValidationError):
            self.press_button()
        self.assertEqual(self.slips(), dict.fromkeys(self.employees, (0, False)))
        self.assertEqual(self.entry.status, "Failed")

    def test_failed_retry_does_not_overwrite_submitted_entry(self):
        first_slip = frappe.db.get_value(
            "Salary Slip", {"payroll_entry": self.entry.name, "employee": self.employees[0]}
        )
        frappe.db.set_value("Salary Slip", first_slip, "docstatus", 1)
        # as a background retry finds an entry that is already partly posted
        self.entry.db_set({"salary_slips_submitted": 1, "status": "Queued"})
        with patch.object(CustomSalarySlip, "on_submit", side_effect=frappe.ValidationError):
            self.press_button()
        self.assertEqual(self.entry.status, "Submitted")

    def test_email_failure_does_not_roll_back_payroll(self):
        calls = []

        def email(*args):
            calls.append("email")
            raise OSError

        with patch.object(frappe.db, "commit", side_effect=lambda: calls.append("commit")), patch.object(
            CustomPayrollEntry, "email_salary_slip", side_effect=email
        ):
            self.press_button()
        self.assertEqual(self.slips(), dict.fromkeys(self.employees, (1, True)))
        self.assertEqual(calls, ["commit", "email", "email"])
