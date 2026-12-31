import frappe


def execute():
    """Leave SSF, PF and CIT contributions out of the taxable income in the tax slabs this app created."""
    slabs = frappe.get_all(
        "Income Tax Slab",
        filters={"allow_tax_exemption": 0, "docstatus": ["<", 2], "disabled": 0},
        fields=["name", "company", "standard_tax_exemption_amount"],
    )
    others = []
    for slab in slabs:
        if not slab.name.startswith(f"{slab.company} - Income Tax Slab") or slab.standard_tax_exemption_amount:
            others.append(slab.name)
            continue
        frappe.db.set_value("Income Tax Slab", slab.name, "allow_tax_exemption", 1)
        # written past the submit lock, so leave a trace on the document
        frappe.get_doc("Income Tax Slab", slab.name).add_comment(
            "Info", "Nepal Compliance update: turned on Allow Tax Exemption, so SSF, PF and CIT are not taxed."
        )
        frappe.clear_document_cache("Income Tax Slab", slab.name)
    if others:
        frappe.log_error(
            title="Allow Tax Exemption: check these tax slabs",
            message="Allow Tax Exemption is off in these slabs, so TDS also taxes the SSF, PF and CIT contributions. "
            "They were left as they are because this app did not create them or they have a standard exemption.\n\n"
            + "\n".join(sorted(others)),
        )
