from erpnext.accounts.doctype.purchase_invoice.purchase_invoice import PurchaseInvoice
from erpnext.accounts.doctype.tax_withholding_entry.tax_withholding_entry import (
    PurchaseTaxWithholding,
)
from erpnext.controllers.taxes_and_totals import (
    calculate_taxes_and_totals as ERPNextTaxesAndTotals,
)

from nepal_compliance.utils import (
    apply_nontaxable_item_vat_override,
    apply_pan_bill_vat_override,
    apply_taxable_amount_as_tds_base,
    get_taxable_amount_tds_categories,
)


class NepalPurchaseTaxesAndTotals(ERPNextTaxesAndTotals):
    def update_item_tax_map(self):
        """Load normal item taxes, then suppress only configured VAT for PAN bills."""
        super().update_item_tax_map()
        apply_nontaxable_item_vat_override(self.doc)
        apply_pan_bill_vat_override(self.doc)


class NepalPurchaseTaxWithholding(PurchaseTaxWithholding):
    """ERPNext withholding with Taxable Amount as the base where the category asks for it."""

    def _update_amount_for_item(self):
        super()._update_amount_for_item()
        apply_taxable_amount_as_tds_base(self.doc, self.category_details)


class CustomPurchaseInvoice(PurchaseInvoice):
    def calculate_taxes_and_totals(self):
        NepalPurchaseTaxesAndTotals(self)

    def validate(self):
        super().validate()
        self.withhold_tds_on_taxable_amount()

    def withhold_tds_on_taxable_amount(self):
        """Redo ERPNext's withholding on Taxable Amount when a category is set up that way.

        ERPNext builds the Tax Withholding Entries and the TDS tax row inside
        validate, from net amounts, with its own controller. Running the
        controller again replaces both, exactly as a second save would.
        """
        if not self.get("apply_tds") or not get_taxable_amount_tds_categories(self):
            return
        NepalPurchaseTaxWithholding(self).on_validate()

    def validate_supplier_invoice(self):
        """A customs bill carries the supplier's own invoice (CI) number, already on the
        supplier's invoice, so ERPNext's unique Supplier Invoice No check is skipped for it."""
        if self.get("customs_declaration_number"):
            return
        super().validate_supplier_invoice()
