import math
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lib"), str(ROOT / "tests")]
import engine  # noqa: E402
import frozen_eth_v4_reference as frozen  # noqa: E402
import near_entry  # noqa: E402
import patterns  # noqa: E402
import run  # noqa: E402

H, D = 3600, 86400
T0 = 1661990400


def market(seed, days=900):
    """Trending random market: regimes plus volume bursts so V4 really trades."""
    r = random.Random(seed)
    p, drift, out = 1500., 0, []
    for i in range(days * 24):
        if i % 160 == 0:
            drift = r.choice((-1, 1)) * r.uniform(.0003, .0016)
        burst = 2.5 if r.random() < .08 else 1
        c = p * math.exp(drift * burst + r.gauss(0, .004) * burst)
        hi, lo = max(p, c) * (1 + r.random() * .003), min(p, c) * (1 - r.random() * .003)
        out.append(dict(t=T0 + i * H, o=p, h=hi, l=lo, c=c, v=1000 * burst * r.uniform(.6, 1.4)))
        p = c
    return out


class V4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.markets = [market(s) for s in range(4)]

    def test_trade_for_trade_parity_with_frozen_model(self):
        total = 0
        for h in self.markets:
            old = frozen.Study(h, start=0).run("V4")
            new = engine.Engine("X", h, 0).replay()
            self.assertEqual(len(old["records"]), len(new["records"]))
            for a, b in zip(old["records"], new["records"]):
                for k in set(a) - {"asset"}:
                    self.assertEqual(a[k], b[k], k)
            total += len(new["records"])
        self.assertGreater(total, 10)

    def test_no_lookahead_past_trades_never_change(self):
        h = self.markets[1]
        full = engine.Engine("X", h, 0).replay()["records"]
        for r in full[:: max(1, len(full) // 6)]:
            n = (r["t"] - h[0]["t"]) // H + 1
            part = engine.Engine("X", h[:n], 0).replay()
            self.assertEqual(part["open"]["t"], r["t"])
            self.assertEqual(part["open"]["score"], r["score"])
            pending = engine.Engine("X", h[:n - 1], 0).replay()["setup"]
            self.assertEqual(pending["state"], "CONFIRMED_WAITING_NEXT_OPEN")
            self.assertEqual(pending["score"], r["score"])
            self.assertEqual(pending["stop"], r["stop"])

    def test_points_sum_to_100_and_bad_history_refuses(self):
        self.assertEqual(sum(engine.POINTS.values()), 100)
        h = self.markets[0]
        with self.assertRaisesRegex(ValueError, "gap"):
            engine.Engine("X", h[:50] + h[51:], 0)
        with self.assertRaisesRegex(ValueError, "INSUFFICIENT"):
            engine.Engine("X", h[:24 * 260], 0)

    def test_one_asset_missing_does_not_stop_others(self):
        h = self.markets[2]
        end = h[-1]["t"] + H

        def histories(symbol):
            if symbol == "ETHUSDT":
                raise ValueError("LATEST_HOUR_MISSING")
            return h, None
        s = run.build(end + 900, histories)
        self.assertEqual(s["assets"]["ETHUSDT"]["status"], "DATA_MISSING")
        self.assertIsNone(s["assets"]["ETHUSDT"]["stage"])
        self.assertNotIn("setup", s["assets"]["ETHUSDT"])
        self.assertEqual(s["assets"]["BTCUSDT"]["status"], "READY")
        btc = s["assets"]["BTCUSDT"]
        self.assertEqual(btc["context"]["1H"]["close"], h[-1]["c"])
        self.assertEqual(btc["context"]["1H"]["closeUTC"], btc["closeUTC"])
        self.assertEqual(len(btc["candles4H"]), 30)
        for tf in ("daily", "4H", "1H"):
            for kind in ("FVG", "OB"):
                low = btc["levels"][tf][kind + "_support"]
                self.assertTrue(low is None or low[0] <= h[-1]["c"])
        ids = [e["id"] for e in s["assets"]["BTCUSDT"]["events"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_zone_book_uses_only_past_bars_for_both_sides(self):
        sides, checked = set(), 0
        for h in self.markets:
            e = engine.Engine("X", h, 0)
            for kind in ("FVG", "OB"):
                records = near_entry.book(e, kind, 0)["records"]
                sides |= {r["side"] for r in records}
                for r in records[:2]:
                    n = (r["t"] - h[0]["t"]) // H
                    part = engine.Engine("X", h[:n], 0)
                    now = near_entry.book(part, kind, 0)
                    got = now["open"] or now["records"][-1]
                    self.assertEqual([got[k] for k in ("t", "entry", "stop", "side")],
                                     [r[k] for k in ("t", "entry", "stop", "side")])
                    s = 1 if r["side"] == "LONG" else -1
                    self.assertGreater(s * (r["entry"] - r["stop"]), 0)
                    self.assertGreater(s * (r["target"] - r["entry"]), 0)
                    checked += 1
        self.assertEqual(sides, {"LONG", "SHORT"})
        self.assertGreater(checked, 4)

    def test_rounded_shapes(self):
        n = 30
        bottom = [100 + .05 * (i - 15) ** 2 for i in range(n)]
        self.assertEqual(patterns.rounded(bottom, 1), 1)
        self.assertEqual(patterns.rounded([200 - x for x in bottom], 1), -1)
        self.assertIsNone(patterns.rounded([100 + i for i in range(n)], 1))

    def test_merge_rejects_conflict_and_stale_source(self):
        h = self.markets[3][:240]
        now = h[-1]["t"] + H + 600
        forming = {**h[-1], "t": h[-1]["t"] + H, "o": 7.}
        out, opening, q = run.merge(h[:200], h[150:] + [forming], now)
        self.assertEqual((out, opening, q["overlapHours"]), (h, 7., 50))
        one = [dict(b) for b in h[150:]]
        one[3]["v"] *= .9
        out, _, q = run.merge(h[:200], one, now)
        self.assertEqual(out, h)  # the archived volume wins
        self.assertEqual(len(q["volumeConflictHoursUTC"]), 1)
        with self.assertRaisesRegex(ValueError, "VOLUME_CONFLICT"):
            run.merge(h[:200], [{**b, "v": b["v"] * .9} for b in h[150:]], now)
        bad = [dict(b) for b in h[150:]]
        bad[3]["c"] *= 1.01
        with self.assertRaisesRegex(ValueError, "PRICE_CONFLICT"):
            run.merge(h[:200], bad, now)
        with self.assertRaisesRegex(ValueError, "LATEST_HOUR_MISSING"):
            run.merge(h[:200], h[150:239], now)


if __name__ == "__main__":
    unittest.main()
