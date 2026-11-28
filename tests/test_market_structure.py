"""Regression tests for market_structure.py (no network calls, no credentials)."""
import math
import unittest

from market_structure import analyze, candles_from_history

START = 1735689600  # 2025-01-01 00:00:00 UTC
HOUR = 3600


def fixture():
    rows = []
    for i in range(80):
        close = 100 + 2 * math.sin(i * .45)
        op = close - .1
        if i == 77:
            op = close + .6  # last down candle before breakout
        if i == 78:
            op, close = 105.5, 107.5  # large displacement / BOS
        if i == 79:
            op, close = 107.5, 107.2
        high = max(op, close) + .25
        low = min(op, close) - .25
        rows.append({"t": START + i * HOUR, "o": op, "h": high,
                     "l": low, "c": close, "v": 3000 if i == 78 else 1000})
    return rows


class TestClosedBarMarketStructure(unittest.TestCase):
    def test_rejects_high_precision_in_each_analysis_price(self):
        for key, price in zip(("o", "h", "l", "c"), (
            "100.00000000000000001", "101.00000000000000001",
            "99.00000000000000001", "100.00000000000000001",
        )):
            row = dict(t=START, o=100, h=101, l=99, c=100, v=1)
            row[key] = price
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, f"precision.*for {key}"):
                candles_from_history([row], "1hour", START + HOUR)

    def test_ordinary_btc_and_sol_decimal_prices_are_accepted(self):
        for prices in (("97435.10", "97436.23", "97430.01", "97433.75"),
                       ("162.115", "162.125", "162.101", "162.110")):
            fields = ("o", "h", "l", "c")
            row = dict(zip(fields, prices), t=START, v="1.234567890123456789")
            with self.subTest(prices=prices):
                bar, = candles_from_history([row], "1hour", START + HOUR)
                self.assertEqual(tuple(bar[key] for key in fields), tuple(map(float, prices)))

    def test_rejects_current_open_candle(self):
        rows = fixture()
        close_of_last = rows[-1]["t"] + HOUR
        base = analyze(rows, "1hour", close_of_last)
        future = rows[-1].copy()
        future["t"] += HOUR
        future["o"] = 500
        future["h"] = 600
        future["l"] = 400
        future["c"] = 550
        after = analyze(rows + [future], "1hour", close_of_last)
        self.assertEqual(base, after)
        self.assertEqual(after["closedCandles"], 80)

    def test_structural_break_and_ob(self):
        rows = fixture()
        result = analyze(rows, "1hour", rows[-1]["t"] + HOUR)
        self.assertEqual(result["status"], "READY")
        bullish_breaks = [x for x in result["structure"]
                          if x["direction"] == "bullish" and x["at"] == rows[78]["t"]]
        self.assertTrue(bullish_breaks, result["structure"])
        candidates = [x for x in result["orderBlocks"]
                      if x["side"] == "bullish" and x["breakAt"] == rows[78]["t"]]
        self.assertTrue(candidates, result["orderBlocks"])
        self.assertEqual(candidates[-1]["originAt"], rows[77]["t"])
        self.assertIn(candidates[-1]["state"], ("fresh", "retested", "invalidated"))

    def test_fvg_uses_three_closed_bars(self):
        rows = fixture()
        result = analyze(rows, "1hour", rows[-1]["t"] + HOUR)
        gaps = [x for x in result["fvg"]
                if x["side"] == "bullish" and x["formedAt"] == rows[78]["t"]]
        self.assertTrue(gaps)
        self.assertGreater(gaps[-1]["high"], gaps[-1]["low"])

    def test_short_history_stays_non_signaling(self):
        rows = fixture()[:20]
        result = analyze(rows, "1hour", rows[-1]["t"] + HOUR)
        self.assertEqual(result["status"], "INSUFFICIENT_HISTORY")
        self.assertEqual(result["orderBlocks"], [])

    def test_bad_prices_and_duplicates_fail(self):
        rows = fixture()
        with self.assertRaises(ValueError):
            candles_from_history(rows + [rows[-1]], "1hour", rows[-1]["t"] + HOUR)
        bad = [r.copy() for r in rows]
        bad[3]["h"] = bad[3]["l"] - 1
        with self.assertRaises(ValueError):
            candles_from_history(bad, "1hour", rows[-1]["t"] + HOUR)
        bad[3]["h"] = float("nan")
        with self.assertRaises(ValueError):
            candles_from_history(bad, "1hour", rows[-1]["t"] + HOUR)

    def test_missing_closed_bar_and_misaligned_timestamp_fail(self):
        rows = fixture()
        as_of = rows[-1]["t"] + HOUR
        with self.assertRaisesRegex(ValueError, "Missing closed"):
            candles_from_history(rows[:3] + rows[4:], "1hour", as_of)
        rows[3]["t"] += 1
        with self.assertRaisesRegex(ValueError, "Misaligned"):
            candles_from_history(rows, "1hour", as_of)

    def test_duplicate_open_bar_fails_but_open_bars_do_not_extend_history(self):
        rows = fixture()
        as_of = rows[-2]["t"] + HOUR
        self.assertEqual(len(candles_from_history(rows, "1hour", as_of)), 79)
        with self.assertRaisesRegex(ValueError, "Duplicate OHLCV"):
            candles_from_history(rows + [rows[-1]], "1hour", as_of)

    def test_malformed_candle_numbers_fail(self):
        for field, values in {
            "t": (True, START + 0.1, f"{START}.00000000000001", float("inf"), -3600),
            "o": (True, None, [], " 100 ", "1_00", "NaN", float("inf"), "1e400"),
            "l": (0, -1), "v": (False, -1, "1e-400"),
        }.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    candles_from_history([{**fixture()[0], field: value}], "1hour", START + HOUR)


if __name__ == "__main__":
    unittest.main()
