import unittest
from unittest.mock import patch

import frappe

from nepal_compliance import amount_in_words as aiw


class TestNepaliScriptWords(unittest.TestCase):
    def test_known_numbers(self):
        cases = {
            0: "शून्य",
            10: "दस",
            21: "एक्काइस",
            28: "अट्ठाइस",
            54: "चवन्न",
            59: "उनसट्ठी",
            95: "पन्चान्नब्बे",
            99: "उनान्सय",
            100: "एक सय",
            1000: "एक हजार",
            100000: "एक लाख",
            52003000: "पाँच करोड बिस लाख तीन हजार",
            1000000000: "एक अर्ब",
            123456789012: "एक खर्ब तेइस अर्ब पैँतालिस करोड सतसट्ठी लाख उनान्नब्बे हजार बाह्र",
            10**13: "एक सय खर्ब",
        }
        for number, words in cases.items():
            with self.subTest(number=number):
                self.assertEqual(aiw.nepali_script_words(number), words)

    def test_every_word_is_distinct(self):
        self.assertEqual(len(aiw.NEPALI_WORDS), 100)
        self.assertEqual(len(set(aiw.NEPALI_WORDS[1:])), 99)


class TestNepaliMoneyInWords(unittest.TestCase):
    def test_english(self):
        self.assertEqual(aiw.nepali_money_in_words(52003000, "NPR", "English"), "NPR Five Crore Twenty Lakh Three Thousand only.")
        self.assertEqual(aiw.nepali_money_in_words(1000000000, "NPR", "English"), "NPR One Arba only.")
        self.assertEqual(aiw.nepali_money_in_words(1500.5, "NPR", "English"), "NPR One Thousand Five Hundred and Fifty Paisa only.")
        self.assertEqual(aiw.nepali_money_in_words(0.25, "NPR", "English"), "Twenty Five Paisa only.")
        self.assertEqual(aiw.nepali_money_in_words(0, "NPR", "English"), "NPR Zero only.")
        self.assertEqual(aiw.nepali_money_in_words(0, "NPR", "Nepali"), "रुपैयाँ शून्य मात्र")

    def test_nepali(self):
        self.assertEqual(aiw.nepali_money_in_words(52003000, "NPR", "Nepali"), "रुपैयाँ पाँच करोड बिस लाख तीन हजार मात्र")
        self.assertEqual(aiw.nepali_money_in_words(1500.5, "NPR", "Nepali"), "रुपैयाँ एक हजार पाँच सय र पचास पैसा मात्र")

    def test_nepali_script_is_only_for_rupees(self):
        with patch.object(aiw, "uses_nepali_numbering", return_value=True):
            self.assertTrue(aiw.nepali_money_in_words(100000, "INR", "Nepali").startswith("INR One Lakh"))

    @patch("frappe.utils.money_in_words", return_value="erpnext words")
    @patch.object(aiw, "uses_nepali_numbering", return_value=False)
    def test_other_currencies_get_erpnext_words(self, _numbering, money_in_words):
        self.assertEqual(aiw.nepali_money_in_words(1000000, "USD", "Nepali"), "erpnext words")
        money_in_words.assert_called_once_with(1000000.0, "USD")

    def test_npr_uses_nepali_numbering_whatever_the_number_format(self):
        self.assertTrue(aiw.uses_nepali_numbering("NPR"))


class TestSetAmountInWords(unittest.TestCase):
    def _invoice(self, **values):
        doc = frappe.new_doc("Sales Invoice")
        doc.update({"currency": "NPR", "grand_total": 1000000000.4, "rounded_total": 1000000000, **values})
        return doc

    @patch.object(aiw, "amount_in_words_language", return_value="English")
    def test_rounded_total_in_words(self, _language):
        doc = self._invoice(in_words="NPR One Hundred Crore only.")
        aiw.set_amount_in_words(doc)
        self.assertEqual(doc.in_words, "NPR One Arba only.")

    @patch.object(aiw, "amount_in_words_language", return_value="Nepali")
    def test_grand_total_when_rounding_is_off(self, _language):
        doc = self._invoice(disable_rounded_total=1, grand_total=100000.5)
        aiw.set_amount_in_words(doc)
        self.assertEqual(doc.in_words, "रुपैयाँ एक लाख र पचास पैसा मात्र")

    @patch.object(aiw, "uses_nepali_numbering", return_value=False)
    def test_other_currencies_keep_erpnext_words(self, _numbering):
        doc = self._invoice(currency="USD", in_words="USD One Billion only.")
        aiw.set_amount_in_words(doc)
        self.assertEqual(doc.in_words, "USD One Billion only.")

    @patch.object(aiw, "amount_in_words_language", return_value="English")
    def test_journal_entry(self, _language):
        doc = frappe.new_doc("Journal Entry")
        doc.update({"total_amount": 250000, "total_amount_currency": "NPR"})
        aiw.set_amount_in_words(doc)
        self.assertEqual(doc.total_amount_in_words, "NPR Two Lakh Fifty Thousand only.")

    @patch.object(aiw, "amount_in_words_language", return_value="Nepali")
    def test_submitted_documents_keep_their_words(self, _language):
        doc = self._invoice(in_words="NPR One Arba only.")
        aiw.set_amount_in_words(doc, "before_update_after_submit")
        self.assertEqual(doc.in_words, "NPR One Arba only.")

    @patch.object(aiw, "amount_in_words_language", return_value="Nepali")
    def test_update_items_rewrites_words(self, _language):
        doc = self._invoice(in_words="NPR One Hundred Crore only.")
        doc.flags.ignore_validate_update_after_submit = True
        aiw.set_amount_in_words(doc, "before_update_after_submit")
        self.assertEqual(doc.in_words, "रुपैयाँ एक अर्ब मात्र")

    @patch.object(aiw, "amount_in_words_language", return_value="Nepali")
    def test_after_submit_save_keeps_words_of_unchanged_amount(self, _language):
        doc = self._invoice(in_words="NPR One Billion only.")
        doc._doc_before_save = self._invoice(in_words="रुपैयाँ एक अर्ब मात्र")
        doc.flags.ignore_validate_update_after_submit = True
        aiw.set_amount_in_words(doc, "before_update_after_submit")
        self.assertEqual(doc.in_words, "रुपैयाँ एक अर्ब मात्र")

    @patch.object(aiw, "amount_in_words_language", return_value="Nepali")
    def test_update_items_rewrites_words_of_changed_amount(self, _language):
        doc = self._invoice(in_words="NPR One Arba only.", rounded_total=2000)
        doc._doc_before_save = self._invoice()
        doc.flags.ignore_validate_update_after_submit = True
        aiw.set_amount_in_words(doc, "before_update_after_submit")
        self.assertEqual(doc.in_words, "रुपैयाँ दुई हजार मात्र")

    @patch.object(aiw.frappe, "get_cached_value", return_value="NPR")
    @patch.object(aiw, "amount_in_words_language", return_value="English")
    def test_negative_salary_slip_keeps_hrms_blank(self, _language, _currency):
        doc = frappe.new_doc("Salary Slip")
        doc.update({"company": "Any", "currency": "NPR", "net_pay": -500, "rounded_total": -500,
                    "base_net_pay": -500, "base_rounded_total": -500, "total_in_words": "", "base_total_in_words": ""})
        aiw.set_amount_in_words(doc)
        self.assertEqual((doc.total_in_words, doc.base_total_in_words), ("", ""))

    @patch.object(aiw.frappe, "get_cached_value", return_value="NPR")
    @patch.object(aiw, "amount_in_words_language", return_value="English")
    def test_subcontracting_receipt(self, _language, _currency):
        doc = frappe.new_doc("Subcontracting Receipt")
        doc.update({"company": "Any", "total": 150000})
        aiw.set_amount_in_words(doc)
        self.assertEqual(doc.in_words, "NPR One Lakh Fifty Thousand only.")

    def test_hooked_after_erpnext_on_all_doctypes(self):
        events = frappe.get_hooks("doc_events")
        for doctype in ("Sales Invoice", "Purchase Order", "Payment Entry", "Journal Entry", "Salary Slip"):
            for event in ("validate", "before_update_after_submit"):
                with self.subTest(doctype=doctype, event=event):
                    self.assertIn("nepal_compliance.amount_in_words.set_amount_in_words", events[doctype][event])

    def test_frappe_is_not_patched(self):
        import frappe.utils.data

        self.assertEqual(frappe.utils.data.in_words.__module__, "frappe.utils.data")


if __name__ == "__main__":
    unittest.main()
