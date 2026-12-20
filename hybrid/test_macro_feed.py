import unittest
from datetime import datetime, timezone

from macro_feed import parse_fred_csv


class MacroFeedTests(unittest.TestCase):
    def test_parses_latest_and_previous_fred_values(self):
        today=datetime.now(timezone.utc).strftime("%Y-%m-%d")
        csv_text=f"observation_date,VIXCLS\n{today},18.5\n"
        result=parse_fred_csv(csv_text,"VIXCLS")
        self.assertEqual(result["value"],18.5)
        self.assertEqual(result["status"],"FRESH")

    def test_rejects_empty_series(self):
        with self.assertRaises(ValueError):
            parse_fred_csv("observation_date,VIXCLS\n2026-01-01,.\n","VIXCLS")

    def test_rejects_stale_series(self):
        with self.assertRaises(ValueError):
            parse_fred_csv("observation_date,VIXCLS\n2020-01-01,12.0\n","VIXCLS")


if __name__=="__main__":
    unittest.main()
