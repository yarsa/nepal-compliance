import re
import unittest
from datetime import date, timedelta
from pathlib import Path

from nepal_compliance.nepali_date_utils import nepali_date

APP = Path(__file__).resolve().parents[1]
JS_LIB = APP / "public/js/nepali_date_lib.js"


def js_calendar():
    source = JS_LIB.read_text(encoding="utf-8")
    table = re.search(r"var c = \{([^}]*)\}, E = ", source).group(1)
    years = {
        int(float(year)): [int(m) for m in months.split(",")]
        for year, months in re.findall(r"([\d.e]+): \[([^\]]*)\]", table)
    }
    ref = re.search(r"var N = \{ year: (\d+), monthIndex: 0, day: 1 \}, B = new Date\(Date\.UTC\((\d+), (\d+), (\d+)\)\)", source)
    ref_ad = date(int(ref.group(2)), int(ref.group(3)) + 1, int(ref.group(4)))
    return years, int(ref.group(1)), ref_ad


class TestBSCalendarData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = nepali_date.read_calendar_file()

    def test_js_library_matches_the_data_file(self):
        # run scripts/sync_bs_calendar.py after editing bs_calendar.json
        years, ref_year, ref_ad = js_calendar()
        expected = {int(y): months for y, months in self.data["years"].items()}
        self.assertEqual(years, expected)
        self.assertEqual(f"{ref_year}-01-01", self.data["reference"]["bs"])
        self.assertEqual(ref_ad.isoformat(), self.data["reference"]["ad"])

    def test_english_month_names_match_the_js_library(self):
        source = JS_LIB.read_text(encoding="utf-8")
        names = re.search(r'P = \[([^\]]*)\]', source).group(1)
        self.assertEqual(re.findall(r'"([^"]+)"', names), nepali_date.ENGLISH_MONTHS[1:])

    def test_english_month_formats(self):
        self.assertEqual(nepali_date.format_bs("2026-12-10", "MMMM D, YYYY"), "Mangsir 24, 2083")
        self.assertEqual(nepali_date.format_bs("2027-01-15", "D MMMM YYYY"), "1 Magh 2083")
        self.assertEqual(nepali_date.format_bs_datetime("2027-01-15 09:05:00", "MMMM D, YYYY HH:mm"), "Magh 1, 2083 09:05")

    def test_every_supported_day_converts_both_ways(self):
        first, last = nepali_date.bs_calendar_range()
        day = first
        while day <= last:
            bs = nepali_date.ad_to_bs(day)
            self.assertEqual(nepali_date.bs_to_ad(bs["year"], bs["month"], bs["day"]), day)
            day += timedelta(days=1)

    def test_known_dates(self):
        cases = {
            date(1913, 4, 13): (1970, 1, 1),
            date(1943, 4, 14): (2000, 1, 1),
            date(1948, 1, 14): (2004, 10, 1),
            date(2026, 12, 10): (2083, 8, 24),
        }
        for ad, (y, m, d) in cases.items():
            self.assertEqual(nepali_date.ad_to_bs(ad), {"year": y, "month": m, "day": d})
            self.assertEqual(nepali_date.bs_to_ad(y, m, d), ad)


if __name__ == "__main__":
    unittest.main()
