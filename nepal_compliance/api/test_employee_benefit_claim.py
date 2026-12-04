from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe import _
from frappe.utils import add_months, today, flt, add_years
from nepal_compliance.api.employee_benefit_claim import get_max_amount_eligible


class TestEmployeeBenefitClaim(FrappeTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        company = frappe.get_all("Company", limit=1)
        if not company:
            frappe.throw(_("No Company found. ERPNext must be installed."))

        cls.company = company[0].name

    # Helper Factory Method to create Employee with specified parameters
    def create_employee(self, months_back=12, revised_salary=1000000, ctc=1200000):
        emp = frappe.get_doc({
            "doctype": "Employee",
            "first_name": "Test",
            "last_name": "Employee",
            "gender": "Male",
            "date_of_birth": add_years(today(), -30),
            "company": self.company,
            "date_of_joining": add_months(today(), -months_back),
            "revised_salary": revised_salary,
            "ctc": ctc,
        }).insert(ignore_permissions=True)
        self.addCleanup(frappe.delete_doc, "Employee", emp.name, ignore_permissions=True, force=True)
        return emp

    def eligible_amount(self, emp, assignment_base=0):
        """Run get_max_amount_eligible as if emp has one submitted Salary Structure
        Assignment with the given base. Only that lookup is faked; every other
        frappe.db.get_all call goes to the database."""
        real_get_all = frappe.db.get_all

        def get_all(doctype, *args, **kwargs):
            if doctype == "Salary Structure Assignment":
                return [frappe._dict(salary_structure="_Test Structure", from_date=emp.date_of_joining,
                                     base=assignment_base)]
            return real_get_all(doctype, *args, **kwargs)

        with patch.object(frappe.db, "get_all", side_effect=get_all):
            return get_max_amount_eligible(emp.name, today())

    # TEST CASES
    def test_employee_completed_12_months(self):
        #Employee >= 12 months should get 60% of base salary
        emp = self.create_employee(months_back=12)

        amount = self.eligible_amount(emp)
        expected = flt(1000000 * 0.6)

        self.assertEqual(amount, expected)

    def test_employee_less_than_12_months(self):
        #Employee with 6 months should get prorated amount
        emp = self.create_employee(months_back=6)

        amount = self.eligible_amount(emp)
        expected = flt((1000000 * 0.6 / 12) * 6)

        self.assertEqual(amount, expected)

    def test_employee_without_salary(self):
        #Employee without salary should return 0
        emp = self.create_employee(
            months_back=12,
            revised_salary=0,
            ctc=0
        )

        amount = get_max_amount_eligible(emp.name, today())
        self.assertEqual(amount, 0.0)

    def test_future_joining_date(self):
        #Future joining date should return 0
        emp = self.create_employee(
            months_back=-2,
            revised_salary=1000000
        )

        amount = get_max_amount_eligible(emp.name, today())
        self.assertEqual(amount, 0.0)

    def test_no_salary_structure_assignment_returns_zero(self):
        #Without a submitted Salary Structure Assignment the employee is not eligible
        emp = self.create_employee(months_back=12)

        amount = get_max_amount_eligible(emp.name, today())
        self.assertEqual(amount, 0.0)

    def test_assignment_base_is_the_floor(self):
        #A Salary Structure Assignment base above 60% of salary is used instead
        emp = self.create_employee(months_back=12)

        amount = self.eligible_amount(emp, assignment_base=700000)
        self.assertEqual(amount, flt(700000))
