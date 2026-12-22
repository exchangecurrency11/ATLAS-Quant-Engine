"""Every 1-4 way filter combination on top of a 4H BOS, judged on two periods.

Selection uses ONLY the first period; the second period is the check.
Same entry, stop, 3R target and exits as V4. Research only, no orders.
"""
import itertools
import json
import statistics
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import run
from engine import D, F, FEE, H, Engine, average_true_range, earliest_stop, stats

run.FIRST_MONTH = "2020-10"
SPLIT = int(datetime(2024, 1, 1, tzinfo=timezone.utc).timestamp())
NAMES = {"weekly": "haftalik", "daily": "gunluk", "trend4H": "4Strend", "volume4H": "hacim",
         "momentum4H": "RSI+MACD", "fvg": "FVG", "orderBlock": "OB", "choch": "CHoCH"}
MIN_TRADES = 20


def setups(e):
    """One independent candidate per qualified BOS, with its features and outcome."""
    out, flips = [], []
    first = max(249, (e.start - e.f[0]["t"]) // F - 1)
    for i in range(first, len(e.f)):
        a, t = e.f[i], e.f[i]["t"] + F
        c = e.choch(i)
        if c:
            flips.append((i, c))
        found = e.bos(i)
        if not found or t < e.start:
            continue
        ev, s = found
        _, parts = e.score(i, s, ev)
        ok = {k: parts[k] > 0 for k in NAMES if k != "choch"}
        ok["choch"] = any(i - j <= 30 and d == ev["direction"] for j, d in flips[-1:])
        stop = earliest_stop(ev["direction"], a, a, average_true_range(e.f, i))
        if not .001 <= s * (a["c"] - stop) / a["c"] <= .04:
            continue
        k = (t - e.h[0]["t"]) // H
        u = next((u for u in range(k, min(k + 4, len(e.h) - 1)) if e.confirms(u, s, ev)), None)
        if u is None:
            continue
        k, entry = u + 1, e.h[u + 1]["o"]
        risk = s * (entry - stop)
        if not .001 <= risk / entry <= .04:
            continue
        r = e.exit({"s": s, "entry": entry, "stop": stop, "risk": risk,
                    "target": entry + 3 * s * risk}, k)
        if r:
            out.append({"known": t, "t": e.h[k]["t"], "asset": e.symbol, "ok": ok, **r,
                        "stress": r["net"] - 2 * (.0025 - FEE) * entry / risk})
    return out


def pick(rows, combo):
    chosen, busy = [], 0
    for r in rows:
        if r["known"] >= busy and all(r["ok"][k] for k in combo):
            chosen.append(r)
            busy = r["t"] + r["hours"] * H
    return chosen


def line(records):
    s = stats(records)
    return {"n": s["trades"], "win%": round(100 * s["wins"] / s["trades"]) if s["trades"] else None,
            "R": round(s["netR"], 1), "R25": round(sum(r["stress"] for r in records), 1),
            "dd": round(s["maxDD_R"], 1)}


def history(symbol, now):
    """Official archive; a broken month is rebuilt from daily files or skipped, never filled in."""
    cache = Path(".v4_cache")
    monthly = run.download_month

    def month(sym, ym):
        try:
            return monthly(sym, ym)
        except ValueError as broken:
            print("BROKEN", broken)
            day = datetime.strptime(ym + "-01", "%Y-%m-%d").date()
            rows = []
            while day.strftime("%Y-%m") == ym:
                rows += run.archive_day(sym, day.isoformat())
                day += timedelta(days=1)
            print("REBUILT", sym, ym, len(rows))
            return sym, ym, rows, {}
    run.download_month, first = month, run.FIRST_MONTH
    try:
        return run.archive(symbol, now, cache)
    except (ValueError, RuntimeError) as gap:
        print("RESTART", symbol, "2022-03:", str(gap)[:120])
        run.FIRST_MONTH = "2022-03"
        return run.archive(symbol, now, cache)
    finally:
        run.download_month, run.FIRST_MONTH = monthly, first


def ranks(v):
    order = sorted(range(len(v)), key=v.__getitem__)
    out = [0] * len(v)
    for n, i in enumerate(order):
        out[i] = n
    return out


def main():
    now, rows, v4 = int(time.time()), {}, {}
    for s in run.ASSETS:
        h = history(s, now)
        e = Engine(s, h, 0)
        rows[s] = setups(e)
        v4[s] = e.replay()["records"]
        print("DATA", s, run.iso(h[0]["t"]), run.iso(e.start), "setups", len(rows[s]))
        for name, test in (("P1", lambda t: t < SPLIT), ("P2", lambda t: t >= SPLIT)):
            x = [r for r in v4[s] if test(r["t"])]
            z = stats(x)
            print("V4SCORE", s, name, z["trades"], z["wins"], round(z["netR"], 1), round(z["maxDD_R"], 1))
    table = []
    for size in range(5):
        for combo in itertools.combinations(NAMES, size):
            each = {s: pick(rows[s], combo) for s in run.ASSETS}
            allr = [r for v in each.values() for r in v]
            p1 = [r for r in allr if r["t"] < SPLIT]
            p2 = [r for r in allr if r["t"] >= SPLIT]
            table.append({"combo": "+".join(NAMES[k] for k in combo) or "sadece BOS", "size": size,
                          "p1": line(p1), "p2": line(p2),
                          "assets": {s: [line([r for r in v if r["t"] < SPLIT]),
                                         line([r for r in v if r["t"] >= SPLIT])]
                                     for s, v in each.items()}})
    Path("v4_combos.json").write_text(json.dumps(table, indent=1))
    print("BASE", json.dumps(table[0]))
    good = [x for x in table if x["p1"]["n"] >= MIN_TRADES]
    avg = lambda x, p: x[p]["R"] / x[p]["n"] if x[p]["n"] else 0
    for size in range(1, 5):
        group = sorted((x for x in good if x["size"] == size), key=lambda x: -avg(x, "p1"))
        for x in group[:4]:
            print("TOP%d" % size, json.dumps({k: x[k] for k in ("combo", "p1", "p2")}))
        if group:
            print("SIZE%d" % size, "combos", len(group), "p1>0", sum(x["p1"]["R"] > 0 for x in group),
                  "both>0", sum(x["p1"]["R"] > 0 and x["p2"]["R"] > 0 for x in group),
                  "both25>0", sum(x["p1"]["R25"] > 0 and x["p2"]["R25"] > 0 for x in group))
    a, b = ranks([avg(x, "p1") for x in good]), ranks([avg(x, "p2") for x in good])
    print("RANKCORR", round(statistics.correlation(a, b), 3), "over", len(good))
    for x in sorted((x for x in good if x["p2"]["n"] >= MIN_TRADES),
                    key=lambda x: -min(avg(x, "p1"), avg(x, "p2")))[:10]:
        print("ROBUST", json.dumps(x))
    for k, name in NAMES.items():
        gain = []
        for p in ("p1", "p2"):
            t = [r for v in rows.values() for r in v if (r["t"] < SPLIT) == (p == "p1")]
            yes, no = [r["net"] for r in t if r["ok"][k]], [r["net"] for r in t if not r["ok"][k]]
            gain.append([len(yes), round(statistics.mean(yes), 2) if yes else None,
                         len(no), round(statistics.mean(no), 2) if no else None])
        print("SINGLE", name, gain)


if __name__ == "__main__":
    main()
