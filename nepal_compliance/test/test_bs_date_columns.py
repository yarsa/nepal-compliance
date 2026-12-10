import unittest
from datetime import date
from unittest.mock import patch

from nepal_compliance.nepali_date_utils import utils

BS = "nepal_compliance.nepali_date_utils.utils.bs_date"


def fake_bs(value):
    return {date(2026, 12, 10): "2083-08-24", "2026-12-10": "2083-08-24"}.get(value, value)


@patch(BS, side_effect=fake_bs)
class TestAddBSDateColumns(unittest.TestCase):
    def test_dict_columns_and_dict_rows(self, _bs):
        columns = [
            {"label": "मिति", "fieldname": "posting_date", "fieldtype": "Date"},
            {"label": "Invoice", "fieldname": "name", "fieldtype": "Data"},
        ]
        data = [{"posting_date": date(2026, 12, 10), "name": "SINV-1"}, {"name": "Total"}]

        columns, data = utils.add_bs_date_columns(columns, data)

        self.assertEqual([c["fieldname"] for c in columns], ["posting_date", "posting_date_bs", "name"])
        self.assertEqual(columns[1]["label"], "मिति (BS)")
        self.assertEqual(columns[1]["fieldtype"], "Data")
        self.assertEqual(data[0]["posting_date"], date(2026, 12, 10))
        self.assertEqual(data[0]["posting_date_bs"], "2083-08-24")
        self.assertEqual(data[1]["posting_date_bs"], "")

    def test_string_columns_and_list_rows(self, _bs):
        columns = ["Invoice:Text:200", "Date:Date:150", "Bill Date:Date:120", "Amount:Currency:150"]
        data = [["SINV-1", "2026-12-10", date(2099, 12, 31), 100], ["", "", "", 100]]

        columns, data = utils.add_bs_date_columns(columns, data)

        self.assertEqual(
            columns,
            ["Invoice:Text:200", "Date:Date:150", "Date (BS):Data:130", "Bill Date:Date:120", "Bill Date (BS):Data:130", "Amount:Currency:150"],
        )
        # a date outside the BS calendar gets an empty BS cell, the AD date stays
        self.assertEqual(data[0], ["SINV-1", "2026-12-10", "2083-08-24", date(2099, 12, 31), "", 100])
        self.assertEqual(data[1], ["", "", "", "", "", 100])

    def test_tuple_rows_stay_aligned(self, _bs):
        columns, data = utils.add_bs_date_columns(["Date:Date:150", "Amount:Currency:150"], [("2026-12-10", 100)])
        self.assertEqual(data, [["2026-12-10", "2083-08-24", 100]])


if __name__ == "__main__":
    unittest.main()
