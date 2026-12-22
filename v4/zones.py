"""BOS, then a return into an FVG or order block as the ENTRY area. Research only.

Rules fixed before looking at results:
- zones known at the 4H BOS close, same direction, behind price, within 3 ATR
- price has 48 hours to come back; nearest zone is used
- "touch": limit at the near edge. "confirm": after the touch, a 1H candle closes
  back out of the zone in trade direction, entry at the next open
- stop 0.1 ATR beyond the far edge, risk 0.1-4%, target 3R, V4 exits
- a limit filled in an hour that also reaches the stop counts as a loss, and no
  profit is credited inside the fill hour
"""
import json
import time

import run
from combos import SPLIT, history, line, pick
from engine import F, FEE, H, Engine, average_true_range
from near_entry import enter, zone_list

FILTERS = {"filtresiz": (), "gunluk": ("daily",),
           "gunluk+hacim+RSI/MACD": ("daily", "volume4H", "momentum4H")}


def trades(e):
    out = {}
    first = max(249, (e.start - e.f[0]["t"]) // F - 1)
    for i in range(first, len(e.f)):
        t = e.f[i]["t"] + F
        found = e.bos(i)
        if not found or t < e.start:
            continue
        ev, s = found
        ok = {n: v > 0 for n, v in e.score(i, s, ev)[1].items()}
        atr = average_true_range(e.f, i)
        for name, zone in zone_list(e, i, s, atr).items():
            for how in ("touch", "confirm"):
                rows = out.setdefault((name, how), [])
                got = zone and enter(e, (t - e.h[0]["t"]) // H, s, zone, atr, how)
                if not got:
                    continue
                entry, stop, k, lost = got
                risk = s * (entry - stop)
                if not .001 <= risk / entry <= .04:
                    continue
                p = {"s": s, "entry": entry, "stop": stop, "risk": risk,
                     "target": entry + 3 * s * risk}
                r = ({"net": -1 - FEE * (entry + stop) / risk, "hours": 0, "reason": "SL"}
                     if lost else e.exit(p, k))
                if r:
                    out[name, how].append(
                        {"known": t, "t": e.h[k]["t"], "asset": e.symbol, "ok": ok,
                         "side": "LONG" if s == 1 else "SHORT", **r,
                         "stress": r["net"] - 2 * (.0025 - FEE) * entry / risk})
    return out


def main():
    now, data = int(time.time()), {}
    for s in run.ASSETS:
        data[s] = trades(Engine(s, history(s, now), 0))
    for (name, how) in data[run.ASSETS[0]]:
        for label, combo in FILTERS.items():
            each = {s: pick(data[s][name, how], combo) for s in run.ASSETS}
            rows = [r for v in each.values() for r in v]

            def cut(v):
                return [line([r for r in v if r["t"] < SPLIT]), line([r for r in v if r["t"] >= SPLIT])]
            print("ZONE", name, "|", how, "|", label, json.dumps(cut(rows)))
            print("  SIDE", json.dumps({x: cut([r for r in rows if r["side"] == x])
                                        for x in ("LONG", "SHORT")}))
            print("  COIN", json.dumps({s: cut(v) for s, v in each.items()}))


if __name__ == "__main__":
    main()
