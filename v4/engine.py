"""ATLAS V4 Adaptive Momentum: one engine, each asset evaluated on its own bars.

Same rules as the frozen ETH V4 model (tests prove trade-for-trade parity).
Input is closed 1H OHLCV only. Paper research: no orders, funding excluded.
"""
import bisect
import functools
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from backtest_retest_long_v4 import earliest_stop, reaction_confirmed  # noqa: E402
from download_binance_um_history import aggregate  # noqa: E402
from market_structure import analyze, average_true_range  # noqa: E402
from signal_quality_v7 import evaluate_bos_quality  # noqa: E402

H, F, D, W = 3600, 14400, 86400, 604800
MONDAY = 4 * D
MIN_SCORE = 75
FEE = .0009
POINTS = {"weekly": 10, "daily": 15, "trend4H": 15, "bos": 20, "volume4H": 15,
          "momentum4H": 10, "fvg": 5, "orderBlock": 5, "pullback": 5}

# Early-warning (A1) thresholds: PROPOSED starting values, not validated.
EARLY = {"minRelativeVolume20": 1.2, "minBodyShare": .5, "minMoveATR": .5}


def check_bars(h):
    for i, x in enumerate(h):
        if x["t"] != h[0]["t"] + i * H:
            raise ValueError("1H gap or duplicate at %s" % x["t"])
        if not (all(math.isfinite(x[k]) for k in "ohlcv") and x["v"] >= 0 and
                0 < x["l"] <= min(x["o"], x["c"]) <= max(x["o"], x["c"]) <= x["h"]):
            raise ValueError("Invalid 1H candle at %s" % x["t"])
    if h[0]["t"] % D:
        raise ValueError("History must start at a UTC day boundary")


def whole(h, seconds):
    n = seconds // H
    return aggregate(h[:len(h) // n * n], seconds)


def weeks(h):
    first = next(i for i, x in enumerate(h) if (x["t"] - MONDAY) % W == 0)
    h = h[first:]
    return [{**z, "t": z["t"] + MONDAY} for z in
            whole([{**x, "t": x["t"] - MONDAY} for x in h], W)]


def indicators(rows):
    fast = slow = e20 = e50 = rows[0]["c"]
    sig = g = l = 0
    out = []
    for i, x in enumerate(rows):
        p = x["c"]
        fast = 2 / 13 * p + (1 - 2 / 13) * fast
        slow = 2 / 27 * p + (1 - 2 / 27) * slow
        e20 = 2 / 21 * p + (1 - 2 / 21) * e20
        e50 = 2 / 51 * p + (1 - 2 / 51) * e50
        if i:
            sig = .2 * (fast - slow) + .8 * sig
            diff = p - rows[i - 1]["c"]
            if i <= 14:
                g += max(0, diff)
                l += max(0, -diff)
                if i == 14:
                    g /= 14
                    l /= 14
            else:
                g = (g * 13 + max(0, diff)) / 14
                l = (l * 13 + max(0, -diff)) / 14
        rsi = 100 - 100 / (1 + g / l) if l else (100 if g else 50)
        hist = fast - slow - sig
        votes = sum((z > 0) - (z < 0) for z in (p - e20, p - e50, hist, rsi - 50))
        out.append({"EMA20": e20, "EMA50": e50, "RSI14": rsi, "hist": hist,
                    "bias": 1 if votes >= 3 else -1 if votes <= -3 else 0,
                    "trend": 1 if p > e20 > e50 else -1 if p < e20 < e50 else 0})
    return out


class Engine:
    def __init__(self, symbol, h, start):
        check_bars(h)
        self.symbol, self.h = symbol, h
        self.f, self.d, self.w = whole(h, F), whole(h, D), weeks(h)
        if len(self.w) < 55 or len(self.f) < 270:
            raise ValueError("INSUFFICIENT_HISTORY: V4 needs 55 closed weeks")
        self.hi, self.fi = indicators(h), indicators(self.f)
        self.di, self.wi = indicators(self.d), indicators(self.w)
        self.wclose = [x["t"] + W for x in self.w]
        self.start = max(start, self.w[54]["t"] + W)
        self.end = h[-1]["t"] + H

    @functools.lru_cache(maxsize=None)
    def structure(self, i):
        return analyze(self.f[max(0, i - 249):i + 1], "4hour", as_of=self.f[i]["t"] + F)

    @functools.lru_cache(maxsize=None)
    def bos(self, i):
        a = self.f[i]
        for e in self.structure(i)["structure"]:
            if e["at"] == a["t"] and e["event"] == "BOS":
                q = evaluate_bos_quality(self.f[i - 249:i + 1], e, self.fi[i],
                                         min_rvol20=0, max_extension_atr=float("inf"))
                if q["passed"]:
                    return e, 1 if e["direction"] == "bullish" else -1
        return None

    def choch(self, i):
        out = None
        for e in self.structure(i)["structure"]:
            if e["at"] == self.f[i]["t"] and e["event"] == "CHoCH":
                out = e["direction"]
        return out

    def higher(self, t):
        return (self.di[(t - self.d[0]["t"]) // D - 1],
                self.wi[bisect.bisect_right(self.wclose, t) - 1])

    def volume(self, i):
        w = self.f[i - 20:i]
        return (self.f[i]["v"] / (sum(z["v"] for z in w) / 20),
                self.f[i]["v"] / self.f[i - 1]["v"] if self.f[i - 1]["v"] else 0)

    def score(self, i, s, e, pullback=False):
        """Point by point, so nobody has to re-derive (or guess) the total."""
        a, x = self.f[i], self.fi[i]
        di, wi = self.higher(a["t"] + F)
        rv, prev = self.volume(i)
        z, side = self.structure(i - 1), e["direction"]

        def touch(q):
            return a["l"] <= q["high"] and a["h"] >= q["low"]
        ok = {"weekly": wi["trend"] == s and wi["bias"] == s,
              "daily": di["trend"] == s and di["bias"] == s,
              "trend4H": x["trend"] == s, "bos": True,
              "volume4H": rv >= 1.2 and prev >= 1.2,
              "momentum4H": (x["RSI14"] - 50) * s > 0 and x["hist"] * s > 0,
              "fvg": any(q["state"] != "filled" and q["side"] == side and touch(q)
                         for q in z["fvg"]),
              "orderBlock": any(q["state"] != "invalidated" and q["side"] == side
                                and touch(q["body"]) for q in z["orderBlocks"]),
              "pullback": pullback}
        parts = {k: POINTS[k] if v else 0 for k, v in ok.items()}
        return sum(parts.values()), parts

    def exit(self, p, k):
        s, entry, stop, target = p["s"], p["entry"], p["stop"], p["target"]
        for j, b in enumerate(self.h[k:k + 72]):
            if (b["l"] <= stop if s == 1 else b["h"] >= stop):
                price, reason = (min if s == 1 else max)(stop, b["o"]), "SL"
                break
            if (b["h"] >= target if s == 1 else b["l"] <= target):
                price, reason = target, "TP"
                break
            if j == 71:
                price, reason = b["c"], "TIME"
                break
            if j + 1 >= 24 and (j + 1 == 24 or (k + j + 1) % 4 == 0):
                t = b["t"] + H
                i = (t - self.f[0]["t"]) // F - 1
                a, x, di = self.f[i], self.fi[i], self.higher(t)[0]
                rv = self.volume(i)[0]
                adverse = s * (a["c"] - self.f[i - 1]["c"]) < 0
                broken = ((rv >= 1.2 and adverse and s * (a["c"] - a["o"]) < 0) or
                          (rv <= .8 and adverse and a["v"] < self.f[i - 1]["v"]))
                if (x["trend"] != s or di["bias"] != s or broken or
                        self.choch(i) == ("bearish" if s == 1 else "bullish")):
                    if k + j + 1 >= len(self.h):
                        return None
                    price, reason = self.h[k + j + 1]["o"], "DYN"
                    break
        else:
            return None
        return {"net": (s * (price - entry) - FEE * (entry + price)) / p["risk"],
                "hours": j + 1, "reason": reason, "exit": price}

    def replay(self):
        """Closed paper trades, the open one, and the live setup if any."""
        active, busy, records, opened, setup = None, 0, [], None, None
        first = max(249, (self.start - self.f[0]["t"]) // F - 1)
        for i in range(first, len(self.f)):
            a = self.f[i]
            t = a["t"] + F
            if t < self.start:
                continue
            setup = None
            if t < busy:
                active = None
                continue
            if active and i - active[0] > 3:
                active = None
            candidate = None
            if active:
                j, e, s = active
                if reaction_confirmed(e["direction"], a, self.f[i - 1], e["brokenLevel"]):
                    if self.score(i, s, e, True)[0] >= MIN_SCORE:
                        candidate = (j, e, s, True)
                    active = None
            event = self.bos(i)
            if not candidate and event:
                e, s = event
                if self.score(i, s, e)[0] >= MIN_SCORE:
                    candidate = (i, e, s, False)
                else:
                    active = (i, e, s)
            if active:
                j, e, s = active
                setup = self.describe(j, j, e, s, False, "WAITING_4H_PULLBACK")
                setup["barsLeft4H"] = 3 - (i - j)
            if not candidate:
                continue
            j, e, s, pb = candidate
            stop = earliest_stop(e["direction"], self.f[j], a, average_true_range(self.f, i))
            if not .001 <= s * (a["c"] - stop) / a["c"] <= .04:
                continue
            k = (t - self.h[0]["t"]) // H
            found = next((u for u in range(k, min(k + 4, len(self.h)))
                          if self.confirms(u, s, e)), None)
            live = self.describe(i, j, e, s, pb, "WAITING_1H_CONFIRMATION")
            live["stop"] = stop
            if found is None:
                if k + 4 > len(self.h):
                    setup = live
                    setup["barsLeft1H"] = k + 4 - len(self.h)
                continue
            if found + 1 >= len(self.h):
                setup = {**live, "state": "CONFIRMED_WAITING_NEXT_OPEN",
                         "confirmedAt": self.h[found]["t"] + H}
                continue
            k = found + 1
            entry = self.h[k]["o"]
            risk = s * (entry - stop)
            if not .001 <= risk / entry <= .04:
                continue
            p = {"s": s, "entry": entry, "stop": stop, "risk": risk,
                 "target": entry + 3 * s * risk}
            rec = {"t": self.h[k]["t"], "asset": self.symbol,
                   "side": "LONG" if s == 1 else "SHORT", "entry": entry,
                   "stop": stop, "target": p["target"], "score": live["score"]}
            active, setup, result = None, None, self.exit(p, k)
            if result is None:
                opened = rec
                break
            records.append({**rec, **result})
            busy = rec["t"] + result["hours"] * H
        return {"records": records, "open": opened, "setup": setup}

    def confirms(self, u, s, e):
        b = self.h[u]
        return (s * (b["c"] - b["o"]) > 0 and s * (b["c"] - self.h[u - 1]["c"]) > 0 and
                s * (b["c"] - e["brokenLevel"]) > 0 and self.hi[u]["trend"] == s)

    def describe(self, i, j, e, s, pullback, state):
        total, parts = self.score(i, s, e, pullback)
        return {"state": state, "side": "LONG" if s == 1 else "SHORT",
                "bosClose": self.f[j]["t"] + F, "bosLevel": e["brokenLevel"],
                "score": total, "points": parts}

    def early(self, u):
        """A1 candidates on the 1H bar u. Never an entry signal."""
        b, prev = self.h[u], self.h[u - 1]
        bars = self.h[u - 249:u + 1]
        base = sum(x["v"] for x in self.h[u - 20:u]) / 20
        atr = average_true_range(bars, 249)
        spread = b["h"] - b["l"]
        if not (base and atr and spread):
            return []
        s = 1 if b["c"] > b["o"] else -1
        side = "bullish" if s == 1 else "bearish"
        if (b["v"] / base < EARLY["minRelativeVolume20"] or
                abs(b["c"] - b["o"]) / spread < EARLY["minBodyShare"] or
                s * (b["c"] - prev["c"]) < EARLY["minMoveATR"] * atr):
            return []
        t = b["t"] + H
        i = (t - self.f[0]["t"]) // F - 1
        if self.fi[i]["bias"] != s or self.higher(t)[0]["bias"] == -s:
            return []
        now = analyze(bars, "1hour", as_of=t)
        before = analyze(bars[:-1], "1hour", as_of=b["t"])
        found = [(x["event"], x["brokenLevel"]) for x in now["structure"]
                 if x["at"] == b["t"] and x["direction"] == side]
        for kind, zones in (("OB_REACTION", [(z["body"], z["state"] != "invalidated", z["side"])
                                             for z in before["orderBlocks"]]),
                            ("FVG_REACTION", [(z, z["state"] != "filled", z["side"])
                                              for z in before["fvg"]])):
            for z, valid, zside in zones:
                edge = z["high"] if s == 1 else z["low"]
                if (valid and zside == side and b["l"] <= z["high"] and
                        b["h"] >= z["low"] and s * (b["c"] - edge) > 0):
                    found.append((kind, edge))
                    break
        return [{"event": k, "level": lv, "side": "LONG" if s == 1 else "SHORT",
                 "close": t, "relativeVolume20": round(b["v"] / base, 2)}
                for k, lv in found]


def stats(records):
    r = sorted(records, key=lambda x: x["t"] + x["hours"] * H)
    gain = sum(max(0, x["net"]) for x in r)
    loss = -sum(min(0, x["net"]) for x in r)
    total = peak = dd = 0
    for x in r:
        total += x["net"]
        peak = max(peak, total)
        dd = max(dd, peak - total)
    return {"trades": len(r), "wins": sum(x["net"] > 0 for x in r), "netR": total,
            "maxDD_R": dd, "profitFactor": gain / loss if loss else None}
