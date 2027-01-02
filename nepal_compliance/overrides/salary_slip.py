import frappe, traceback
from frappe import _
from collections import defaultdict
from hrms.payroll.doctype.salary_slip.salary_slip import SalarySlip, _safe_eval
from hrms.payroll.doctype.salary_slip.salary_slip import make_loan_repayment_entry
from frappe.utils import cint, flt
from typing import Optional
from frappe.model.document import Document
from nepal_compliance.custom_code.leave_type.leave_type import LEAVE_ENCASHMENT
from nepal_compliance.minimum_wage import get_minimum_basic, money, inform_on_payroll_entry

class CustomSalarySlip(SalarySlip):
    def validate(self):
        super().validate()
        if self.flags.basic_raised_to and not self.payroll_entry:
            frappe.msgprint(
                _("Basic Salary set to the minimum, {0}.").format(money(self.flags.basic_raised_to)),
                alert=True,
                indicator="blue",
            )

    def set_salary_structure_assignment(self):
        if not self.flags.assignment_date:
            super().set_salary_structure_assignment()
            return
        # a leave payout uses the salary on its own date, not at the start of the month
        self._salary_structure_assignment = frappe.db.get_value(
            "Salary Structure Assignment",
            {
                "employee": self.employee,
                "salary_structure": self.salary_structure,
                "from_date": ["<=", self.flags.assignment_date],
                "docstatus": 1,
            },
            "*",
            order_by="from_date desc",
            as_dict=True,
        )

    def eval_condition_and_formula(self, struct_row, data):
        amount = super().eval_condition_and_formula(struct_row, data)
        if struct_row.salary_component in ("Income Tax Married", "Income Tax Unmarried"):
            return self.add_tax_on_leave_payout(struct_row, data, amount)
        if (
            struct_row.salary_component != "Basic Salary"
            or not amount
            or not struct_row.amount_based_on_formula
            or not struct_row.formula
            or (self.payroll_frequency or "Monthly") != "Monthly"
        ):
            return amount

        minimum = get_minimum_basic(data, self.flags.assignment_date or self.end_date, self.currency)
        if amount >= minimum:
            return amount

        # a formula can lower the pay for unpaid days itself, so compare the full month and lower the minimum the same way
        full_month = frappe._dict(
            self.default_data,
            payment_days=self.total_working_days,
            leave_without_pay=0,
            absent_days=0,
            unmarked_days=0,
        )
        full_amount = flt(_safe_eval(struct_row.formula, self.whitelisted_globals, full_month))
        if 0 < full_amount < minimum:
            self.flags.basic_raised_to = minimum
            amount = data[struct_row.abbr] = flt(
                minimum * min(amount / full_amount, 1), struct_row.precision("amount")
            )
        return amount

    def add_tax_on_leave_payout(self, struct_row, data, amount):
        """The formula takes a month as 1/12 of the year, so tax this one-off payout for the year instead."""
        self.flags.payout_tax = 0
        payout = sum(flt(row.amount) for row in self.earnings if row.salary_component == LEAVE_ENCASHMENT)
        if (
            not payout
            or amount is None
            or not struct_row.amount_based_on_formula
            or not struct_row.formula
            or not self.is_taxed_by_formula()
        ):
            return amount

        with_payout = frappe._dict(data, taxable_salary=flt(data.taxable_salary) + payout / 12)
        tax = _safe_eval(struct_row.formula, self.whitelisted_globals, data)
        extra = 12 * (_safe_eval(struct_row.formula, self.whitelisted_globals, with_payout) - tax)
        # HRMS then lowers such a row for unpaid days, but the payout is paid in full
        prorated = frappe.get_cached_value("Salary Component", struct_row.salary_component, "depends_on_payment_days")
        if prorated and not self.payment_days:
            self.flags.payout_tax = flt(extra, struct_row.precision("amount"))
        elif prorated and self.total_working_days:
            extra *= flt(self.total_working_days) / flt(self.payment_days)
        amount = data[struct_row.abbr] = flt(amount + extra, struct_row.precision("amount"))
        return amount

    def get_amount_based_on_payment_days(self, row):
        # with no paid days HRMS drops the whole tax, so keep the part for the payout
        if (
            self.flags.payout_tax
            and row.salary_component in ("Income Tax Married", "Income Tax Unmarried")
            and row.depends_on_payment_days
            and not row.additional_salary
        ):
            row = frappe._dict(salary_component=row.salary_component, amount=self.flags.payout_tax, additional_amount=0)
        return super().get_amount_based_on_payment_days(row)

    def on_submit(self):
        if self.net_pay < 0:
            frappe.msgprint(_("Warning: Submitted salary slip with negative Net Pay."))

        self.set_status()
        self.update_status(self.name)

        make_loan_repayment_entry(self)

        if not frappe.flags.via_payroll_entry and not frappe.flags.in_patch:
            email_salary_slip = cint(frappe.db.get_single_value("Payroll Settings", "email_salary_slip_to_employee"))
            if email_salary_slip:
                self.email_salary_slip()

        self.update_payment_status_for_gratuity_and_leave_encashment()

    def add_tax_components(self):
        if not self.is_taxed_by_formula():
            super().add_tax_components()
            return

        # HRMS adds TDS when the structure has none, which would tax the employee twice
        self._component_based_variable_tax = {}
        self.set(
            "deductions",
            [d for d in self.deductions if not d.variable_based_on_taxable_salary or d.additional_salary],
        )

    def get_tax_paid_in_period(self, start_date, end_date, tax_component):
        """Count income tax taken by formula too, for a structure that moves to TDS during the year."""
        paid = super().get_tax_paid_in_period(start_date, end_date, tax_component)
        components = ("Income Tax Married", "Income Tax Unmarried")
        for component in components:
            paid += self.get_salary_slip_details(start_date, end_date, "deductions", component)
        if tax_component in components:
            # HRMS has already counted these rows
            paid -= self.get_salary_slip_details(
                start_date, end_date, "deductions", tax_component, variable_based_on_taxable_salary=1
            )
        return paid

    def is_taxed_by_formula(self):
        if not (self.payroll_entry or flt(self.taxable_salary)):
            return False

        rows = self._salary_structure_doc.deductions
        return any(
            d.salary_component in ("Income Tax Married", "Income Tax Unmarried") and d.amount_based_on_formula and d.formula
            for d in rows
        ) and not any(d.variable_based_on_taxable_salary for d in rows)

    def compute_taxable_earnings_for_year(self):
        """Wire up include_in_taxable_salary into the tax base.

        Components flagged with include_in_taxable_salary=1 are added to
        unclaimed_taxable_benefits and total_taxable_earnings so they flow
        into both CTC and the slab tax engine. Skipped when an active
        Employee Benefit Application exists for the period.
        """
        super().compute_taxable_earnings_for_year()

        payroll_period = getattr(self, "payroll_period", None)
        if payroll_period:
            payroll_period_name = getattr(payroll_period, "name", payroll_period)
            has_app = frappe.db.exists(
                "Employee Benefit Application",
                {
                    "employee": self.employee,
                    "payroll_period": payroll_period_name,
                    "docstatus": 1,
                },
            )
            if has_app:
                return

        candidate_components = {
             e.salary_component
             for e in self.earnings
             if e.is_tax_applicable and e.is_flexible_benefit and e.amount and e.salary_component
         }
        if not candidate_components:
            return

        included = {
            row.name
            for row in frappe.get_all(
                "Salary Component",
                filters={"name": ("in", list(candidate_components))},
                fields=["name", "include_in_taxable_salary"],
            )
            if cint(row.include_in_taxable_salary)
        }

        extra = 0.0
        for earning in self.earnings:
            if (
                earning.is_tax_applicable
                and earning.is_flexible_benefit
                and earning.salary_component in included
            ):
                extra += flt(earning.amount)

        if extra:
            self.unclaimed_taxable_benefits = flt(getattr(self, "unclaimed_taxable_benefits", 0)) + extra
            self.total_taxable_earnings = flt(getattr(self, "total_taxable_earnings", 0)) + extra
            self.total_taxable_earnings_without_full_tax_addl_components = (
                flt(getattr(self, "total_taxable_earnings_without_full_tax_addl_components", 0)) + extra
            )
    def get_taxable_earnings_for_prev_period(self, start_date, end_date, allow_tax_exemption=False):
        """Include prior-period flex-benefit earnings flagged with
        include_in_taxable_salary=1 in previous_taxable_earnings.

        Vanilla hrms's get_salary_slip_details filters previous-period
        earnings with is_flexible_benefit=0, so flex amounts paid in
        earlier slips of the same payroll period are invisible to the
        current slip's tax base. This means a festival paid in Asoj
        affects only the Asoj slip's tax; subsequent slips (Kartik
        onwards) see annual income without the festival and recompute
        tax against the pre-festival amount, clawing back the marginal
        tax that was correctly deducted in Asoj.

        This override adds prior-period flex-benefit earnings (filtered
        by include_in_taxable_salary=1 on the Salary Component) to the
        taxable_earnings figure returned by the parent. Combined with the
        compute_taxable_earnings_for_year override, the festival amount
        contributes to annual taxable across every slip in the period,
        not just the festival month.
        """
        taxable_earnings, exempted_amount = super().get_taxable_earnings_for_prev_period(
            start_date, end_date, allow_tax_exemption
        )

        # Find prior-period flex-benefit components that are flagged
        # for inclusion in taxable salary.
        flagged_components = frappe.db.sql_list("""
            SELECT name FROM `tabSalary Component`
            WHERE include_in_taxable_salary = 1
              AND is_flexible_benefit = 1
              AND is_tax_applicable = 1
        """)
        if not flagged_components:
            return taxable_earnings, exempted_amount

        flex_taxable = 0.0
        for component in flagged_components:
            flex_taxable += flt(self.get_salary_slip_details(
                start_date, end_date,
                parentfield="earnings",
                salary_component=component,
                is_tax_applicable=1,
                is_flexible_benefit=1,
            ))

        return taxable_earnings + flex_taxable, exempted_amount

from hrms.payroll.doctype.payroll_entry.payroll_entry import PayrollEntry
from hrms.payroll.doctype.payroll_entry.payroll_entry import (
    log_payroll_failure,
    show_payroll_submission_status
)
from hrms.payroll.doctype.salary_withholding.salary_withholding import link_bank_entry_in_salary_withholdings

class CustomPayrollEntry(PayrollEntry):
    def validate(self):
        super().validate()
        inform_on_payroll_entry(self)

    @frappe.whitelist(methods=["POST"])
    def submit_salary_slips(self):
        self.check_permission("write")
        salary_slips = self.get_sal_slip_list(ss_status=0)

        if len(salary_slips) > 30 or frappe.flags.enqueue_payroll_entry:
            self.db_set("status", "Queued")
            frappe.enqueue(
                submit_salary_slips_for_employees,
                timeout=3000,
                payroll_entry=self,
                salary_slips=salary_slips,
                publish_progress=False,
                enqueue_after_commit=True,
                )
            frappe.msgprint(
                _("Salary Slip submission is queued. It may take a few minutes"),
                alert=True,
                indicator="blue",
                )
        else:
            self.submit_salary_slips_for_employees(salary_slips, publish_progress=False)

    def submit_salary_slips_for_employees(self, salary_slips, publish_progress=True):
        """Submit salary slips and post their accrual entry atomically, matching HRMS.

        If posting the accrual entry fails, all slips are rolled back to draft so
        the Payroll Entry can be retried after fixing the underlying issue.
        """
        submitted = []
        unsubmitted = []
        frappe.flags.via_payroll_entry = True

        try:
            for count, entry in enumerate(salary_slips, start=1):
                frappe.db.savepoint("submit_salary_slip")
                try:
                    salary_slip = frappe.get_doc("Salary Slip", entry[0])
                    salary_slip.submit()
                    submitted.append(salary_slip)
                except frappe.QueryDeadlockError:
                    # The database has already rolled back every slip submitted so far
                    raise
                except Exception:
                    # A slip that fails during on_submit is already saved as submitted
                    frappe.db.rollback(save_point="submit_salary_slip")
                    frappe.log_error(
                        title=f"Failed to submit {entry[0]}",
                        message=traceback.format_exc(),
                    )
                    unsubmitted.append(entry[0])

                if publish_progress:
                    frappe.publish_progress(
                        count * 100 / len(salary_slips),
                        title=_("Submitting Salary Slips..."),
                    )

            if submitted:
                self.make_accrual_jv_entry(submitted)
                self.db_set({
                    "salary_slips_submitted": 1,
                    "status": "Submitted",
                    "error_message": "",
                })
            elif unsubmitted:
                # The locking read also sees slips a concurrent run has just posted. Always set a
                # status, so that a queued run does not stay Queued (which hides the retry button).
                if frappe.db.get_value("Payroll Entry", self.name, "salary_slips_submitted", for_update=True):
                    self.db_set({"status": "Submitted", "error_message": ""})
                else:
                    self.db_set({
                        "status": "Failed",
                        "error_message": _("No Salary Slip could be submitted. Check the Error Log for details."),
                    })

            show_payroll_submission_status(submitted, unsubmitted, self)
        except Exception as e:
            frappe.db.rollback()
            log_payroll_failure("submission", self, e)
            submitted = []
        finally:
            frappe.flags.via_payroll_entry = False
            # Persist the Failed status and error log even when the request ends in an error
            frappe.db.commit()  # nosemgrep: frappe-semgrep-rules.rules.frappe-manual-commit
            frappe.publish_realtime("completed_salary_slip_submission", user=frappe.session.user)

        # Send emails after commit so a mail failure cannot roll back the posted payroll
        for salary_slip in submitted:
            try:
                self.email_salary_slip([salary_slip])
            except Exception:
                frappe.log_error(
                    title=f"Failed to email {salary_slip.name}",
                    message=traceback.format_exc(),
                )

    @frappe.whitelist()
    def make_bank_entry(self, for_withheld_salaries: bool = False) -> Optional[Document]:
        self.check_permission("write")
        self.employee_based_payroll_payable_entries = {}
        employee_wise_accounting_enabled = cint(frappe.db.get_single_value(
            "Payroll Settings", "process_payroll_accounting_entry_based_on_employee"
        ))

        salary_slip_total = 0
        salary_details = self.get_salary_slip_details(for_withheld_salaries)

        # Accumulator for flex-benefit components paid via separate JE.
        # Keyed by salary_component, value is list of
        # (employee, amount, salary_structure) tuples for every claimant.
        # Emitted as one consolidated JE per component AFTER the main
        # bank entry, with employee-wise rows so each claim is traceable.
        flex_benefit_claims = defaultdict(list)

        for sd in salary_details:
            if not sd.salary_component:
                continue

            if sd.parentfield == "earnings":
                result = frappe.db.get_value(
                    "Salary Component",
                    sd.salary_component,
                    (
                        "is_flexible_benefit",
                        "only_tax_impact",
                        "create_separate_payment_entry_against_benefit_claim",
                        "statistical_component",
                    ),
                    cache=True,
                )

                if result:
                    is_flexible_benefit, only_tax_impact, create_separate_je, statistical_component = result
                else:
                    is_flexible_benefit = only_tax_impact = create_separate_je = statistical_component = 0

                if only_tax_impact != 1 and statistical_component != 1:
                    if is_flexible_benefit == 1 and create_separate_je == 1:
                        # Defer: don't create a JE inside the loop. Collect
                        # every (employee, amount) so we can produce ONE
                        # consolidated JE per component after the main run.
                        flex_benefit_claims[sd.salary_component].append(
                            (sd.employee, sd.amount, sd.salary_structure)
                        )
                    else:
                        if employee_wise_accounting_enabled:
                            self.set_employee_based_payroll_payable_entries(
                                "earnings",
                                sd.employee,
                                sd.amount,
                                sd.salary_structure,
                            )
                        salary_slip_total += sd.amount

            elif sd.parentfield == "deductions":
                statistical_component = frappe.db.get_value(
                    "Salary Component",
                    sd.salary_component,
                    "statistical_component",
                    cache=True,
                ) or 0

                if not statistical_component:
                    if employee_wise_accounting_enabled:
                        self.set_employee_based_payroll_payable_entries(
                            "deductions",
                            sd.employee,
                            sd.amount,
                            sd.salary_structure,
                        )
                    salary_slip_total -= sd.amount

        total_loan_repayment = self.process_loan_repayments_for_bank_entry(salary_details) or 0
        salary_slip_total -= total_loan_repayment

        # ---- 1. Main consolidated bank entry for regular salary ----
        bank_entry = None
        if salary_slip_total != 0:
            remark = "withheld salaries" if for_withheld_salaries else "salaries"
            bank_entry = self.set_accounting_entries_for_bank_entry(
                salary_slip_total, remark, employee_wise_accounting_enabled
            )
            if for_withheld_salaries:
                link_bank_entry_in_salary_withholdings(salary_details, bank_entry.name)
        elif not flex_benefit_claims:
            frappe.msgprint(_("Total Net Pay is zero; Bank Entry will not be created."))

        # ---- 2. One consolidated JE per flex-benefit component ----
        # Each component gets its own JE so multi-component runs stay
        # readable in the GL. Within each JE, every claimant is a separate
        # party-tagged debit row when employee-wise accounting is enabled.
        for component, claimants in flex_benefit_claims.items():
            saved_entries = self.employee_based_payroll_payable_entries
            component_total = sum(amount for _emp, amount, _ss in claimants)

            if employee_wise_accounting_enabled:
                # Aggregate per employee in case a claimant appears more
                # than once for the same component (e.g. two Festival
                # Allowance Benefit Claims by the same employee in one
                # payroll run). Without this, the dict comprehension
                # silently overwrites earlier rows while component_total
                # has already summed both, producing an unbalanced JE.
                per_employee_earnings = defaultdict(float)
                per_employee_structure = {}
                for employee, amount, salary_structure in claimants:
                    per_employee_earnings[employee] += amount
                    per_employee_structure[employee] = salary_structure

                self.employee_based_payroll_payable_entries = {
                    employee: {
                        "earnings": total,
                        "deductions": 0,
                        "total_loan_repayment": 0,
                        "salary_structure": per_employee_structure[employee],
                    }
                    for employee, total in per_employee_earnings.items()
                }
            else:
                self.employee_based_payroll_payable_entries = {}

            try:
                self.set_accounting_entries_for_bank_entry(
                    component_total,
                    component,
                    employee_wise_accounting_enabled,
                )
            finally:
                self.employee_based_payroll_payable_entries = saved_entries

        return bank_entry


def submit_salary_slips_for_employees(payroll_entry, salary_slips, publish_progress=False):
    payroll_entry.submit_salary_slips_for_employees(
        salary_slips, publish_progress=publish_progress
    )
