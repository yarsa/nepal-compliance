import ast

import frappe

from nepal_compliance.custom_code.payroll.income_tax_slab import not_in_ssf
from nepal_compliance.custom_code.payroll.salary_component import SSF_INCOME_TAX_FORMULA, is_default_tax_formula

NOTE = "Nepal Compliance update: SSF contributors no longer pay the 1% Social Security Tax."


def execute():
    """Stop charging the 1% Social Security Tax to SSF contributors in existing salary structures and tax slabs."""
    update_structures()
    update_slabs()


def update_structures():
    structures = frappe.get_all(
        "Salary Detail",
        filters={"parenttype": "Salary Structure", "parentfield": "deductions", "salary_component": "Employee's Contribution SSF", "docstatus": ["<", 2]},
        pluck="parent",
    )
    rows = frappe.get_all(
        "Salary Detail",
        filters={"parenttype": "Salary Structure", "parent": ["in", structures], "salary_component": ["in", ["Income Tax Married", "Income Tax Unmarried"]]},
        fields=["name", "parent", "formula"],
    )
    edited = set()
    for row in rows:
        if is_default_tax_formula(row.formula):
            frappe.db.set_value("Salary Detail", row.name, "formula", SSF_INCOME_TAX_FORMULA)
            add_note("Salary Structure", row.parent)
        elif row.formula and row.formula != SSF_INCOME_TAX_FORMULA:
            edited.add(row.parent)
    if edited:
        frappe.log_error(
            title="SSF income tax: check these salary structures",
            message="Their income tax formula is not the current default, so it was left as it is. "
            "SSF contributors don't pay the 1% on the first slab.\n\n" + "\n".join(sorted(edited)),
        )


def update_slabs():
    condition = not_in_ssf()
    if not condition:
        return
    for row in frappe.get_all(
        "Taxable Salary Slab",
        filters={"parenttype": "Income Tax Slab", "from_amount": 0, "percent_deduction": 1, "docstatus": ["<", 2]},
        fields=["name", "parent", "condition"],
    ):
        if row.condition and is_required(condition, row.condition):
            continue
        combined = f"({row.condition}) and {condition}" if row.condition else condition
        frappe.db.set_value("Taxable Salary Slab", row.name, "condition", combined)
        add_note("Income Tax Slab", row.parent)


def is_required(term, condition):
    """Whether the condition can only be true when the term is."""
    try:
        node = ast.parse(f"({condition})", mode="eval").body
    except SyntaxError:
        return False
    terms = node.values if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And) else [node]
    return any(ast.unparse(part) == term for part in terms)


def add_note(doctype, name):
    # written past the submit lock, so leave a trace on the document
    frappe.get_doc(doctype, name).add_comment("Info", NOTE)
    frappe.clear_document_cache(doctype, name)
