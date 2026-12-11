import frappe
from frappe import _
from frappe.utils import cint, flt
from frappe.utils.data import get_number_format_info

from nepal_compliance.nepali_num2words import _nepali_in_words

INDIAN_NUMBER_FORMAT = "#,##,###.##"

# spellings from omniglot.com/language/numbers/nepali.htm
NEPALI_WORDS = (
    "",
    "एक", "दुई", "तीन", "चार", "पाँच", "छ", "सात", "आठ", "नौ", "दस",
    "एघार", "बाह्र", "तेह्र", "चौध", "पन्ध्र", "सोह्र", "सत्र", "अठार", "उन्नाइस", "बिस",
    "एक्काइस", "बाइस", "तेइस", "चौबिस", "पच्चिस", "छब्बिस", "सत्ताइस", "अट्ठाइस", "उनन्तिस", "तिस",
    "एकतिस", "बत्तिस", "तेत्तिस", "चौतिस", "पैँतिस", "छत्तिस", "सैँतिस", "अठतिस", "उनन्चालिस", "चालिस",
    "एकचालिस", "बयालिस", "त्रिचालिस", "चवालिस", "पैँतालिस", "छयालिस", "सतचालिस", "अठचालिस", "उनन्चास", "पचास",
    "एकाउन्न", "बाउन्न", "त्रिपन्न", "चवन्न", "पचपन्न", "छपन्न", "सन्ताउन्न", "अन्ठाउन्न", "उनसट्ठी", "साठी",
    "एकसट्ठी", "बयसट्ठी", "त्रिसट्ठी", "चौसट्ठी", "पैँसट्ठी", "छयसट्ठी", "सतसट्ठी", "अठसट्ठी", "उनन्सत्तरी", "सत्तरी",
    "एकहत्तर", "बहत्तर", "त्रिहत्तर", "चौहत्तर", "पचहत्तर", "छयहत्तर", "सतहत्तर", "अठहत्तर", "उनासी", "असी",
    "एकासी", "बयासी", "त्रियासी", "चौरासी", "पचासी", "छयासी", "सतासी", "अठासी", "उनान्नब्बे", "नब्बे",
    "एकान्नब्बे", "बयान्नब्बे", "त्रियान्नब्बे", "चौरान्नब्बे", "पन्चान्नब्बे", "छयान्नब्बे", "सन्तान्नब्बे", "अन्ठान्नब्बे", "उनान्सय",
)

# (size, word), largest first; kharba takes whatever is left above it
NEPALI_UNITS = ((10**11, "खर्ब"), (10**9, "अर्ब"), (10**7, "करोड"), (10**5, "लाख"), (1000, "हजार"), (100, "सय"))


def nepali_script_words(integer):
    """Whole number in Nepali words, e.g. 52003000 -> पाँच करोड बिस लाख तीन हजार."""
    integer = int(integer)
    if integer == 0:
        return "शून्य"
    parts = []
    for size, word in NEPALI_UNITS:
        count, integer = divmod(integer, size)
        if count:
            # past 99 kharba the count itself is spelt out, e.g. एक सय खर्ब
            parts.append(f"{nepali_script_words(count) if count > 99 else NEPALI_WORDS[count]} {word}")
    if integer:
        parts.append(NEPALI_WORDS[integer])
    return " ".join(parts)


def amount_in_words_language():
    return frappe.db.get_single_value("Nepal Compliance Settings", "amount_in_words_language") or "English"


def uses_nepali_numbering(currency):
    """NPR always; other currencies only when shown in lakh/crore grouping."""
    if currency == "NPR":
        return True
    number_format = frappe.db.get_value("Currency", currency, "number_format", cache=True) or frappe.db.get_default("number_format")
    return number_format == INDIAN_NUMBER_FORMAT


def _split(amount, currency):
    number_format = (
        frappe.db.get_value("Currency", currency, "number_format", cache=True)
        or frappe.db.get_default("number_format")
        or INDIAN_NUMBER_FORMAT
    )
    fraction_length = get_number_format_info(number_format)[2]
    main, _dot, fraction = (f"%.{fraction_length}f" % abs(flt(amount))).partition(".")
    return int(main), cint(fraction)


def nepali_money_in_words(amount, currency="NPR", language=None):
    """Amount in words with lakh, crore, arba and kharba; Nepali script for NPR when asked."""
    if amount is None or amount == "":
        return ""
    currency = currency or "NPR"
    if not uses_nepali_numbering(currency):
        from frappe.utils import money_in_words

        return money_in_words(abs(flt(amount)), currency)
    language = language or amount_in_words_language()
    main, fraction = _split(amount, currency)

    if language == "Nepali" and currency == "NPR":
        out = f"रुपैयाँ {nepali_script_words(main)}"
        if fraction:
            out += f" र {nepali_script_words(fraction)} पैसा"
        return f"{out} मात्र"

    fraction_currency = frappe.db.get_value("Currency", currency, "fraction", cache=True) or _("Cent")
    if main == 0 and fraction == 0:
        out = f"{_(currency, context='Currency')} {_('Zero')}"
    elif main == 0:
        out = f"{_nepali_in_words(fraction)} {_(fraction_currency, context='Currency')}"
    else:
        out = f"{_(currency, context='Currency')} {_nepali_in_words(main)}"
        if fraction:
            out += f" {_('and')} {_nepali_in_words(fraction)} {_(fraction_currency, context='Currency')}"
    return f"{out} {_('only.')}"


def _rounded(doc, rounded_field, total_field):
    disabled = doc.get("disable_rounded_total") or not doc.meta.get_field(rounded_field)
    if hasattr(doc, "is_rounded_total_disabled"):
        disabled = disabled or doc.is_rounded_total_disabled()
    return doc.get(total_field) if disabled else doc.get(rounded_field)


def _transaction_amounts(doc):
    company_currency = frappe.get_cached_value("Company", doc.company, "default_currency") if doc.get("company") else None
    return {
        "base_in_words": (_rounded(doc, "base_rounded_total", "base_grand_total"), company_currency),
        "in_words": (_rounded(doc, "rounded_total", "grand_total"), doc.get("currency")),
    }


def _payment_entry_amounts(doc):
    if doc.payment_type == "Receive":
        base, amount, currency = doc.base_received_amount, doc.received_amount, doc.paid_to_account_currency
    else:
        base, amount, currency = doc.base_paid_amount, doc.paid_amount, doc.paid_from_account_currency
    company_currency = frappe.get_cached_value("Company", doc.company, "default_currency")
    return {"base_in_words": (base, company_currency), "in_words": (amount, currency)}


def _journal_entry_amounts(doc):
    return {"total_amount_in_words": (doc.total_amount, doc.total_amount_currency)}


def _subcontracting_receipt_amounts(doc):
    # ERPNext leaves in_words blank here; total is in company currency
    company_currency = frappe.get_cached_value("Company", doc.company, "default_currency")
    return {"in_words": (doc.total, company_currency)}


def _salary_slip_amounts(doc):
    rounding_off = doc.is_rounding_total_disabled() if hasattr(doc, "is_rounding_total_disabled") else False
    company_currency = frappe.get_cached_value("Company", doc.company, "default_currency")
    return {
        "total_in_words": (doc.net_pay if rounding_off else doc.rounded_total, doc.currency),
        "base_total_in_words": (doc.base_net_pay if rounding_off else doc.base_rounded_total, company_currency),
    }


AMOUNTS = {
    "Payment Entry": _payment_entry_amounts,
    "Journal Entry": _journal_entry_amounts,
    "Salary Slip": _salary_slip_amounts,
    "Subcontracting Receipt": _subcontracting_receipt_amounts,
}


def set_amount_in_words(doc, method=None):
    """Rewrite ERPNext's amount in words with Nepali numbering, after ERPNext has set it."""
    # words are locked after submit; only ERPNext's Update Items lifts that lock
    after_submit = method == "before_update_after_submit"
    if after_submit and not doc.flags.ignore_validate_update_after_submit:
        return
    get_amounts = AMOUNTS.get(doc.doctype, _transaction_amounts)
    amounts = get_amounts(doc)
    before = doc.get_doc_before_save() if after_submit else None
    # other after-submit saves (e.g. Payment Reconciliation) keep the words of an unchanged amount
    before_amounts = get_amounts(before) if before else {}
    language = amount_in_words_language()
    for fieldname, (amount, currency) in amounts.items():
        if not doc.meta.get_field(fieldname) or amount is None or not currency:
            continue
        if not uses_nepali_numbering(currency):
            continue
        # HRMS leaves negative net pay without words
        if doc.doctype == "Salary Slip" and flt(amount) < 0:
            continue
        old_amount, old_currency = before_amounts.get(fieldname, (None, None))
        if old_amount is not None and flt(old_amount) == flt(amount) and old_currency == currency:
            # ERPNext's Update Items may have rewritten them in English
            doc.set(fieldname, before.get(fieldname))
            continue
        doc.set(fieldname, nepali_money_in_words(abs(flt(amount)), currency, language))
