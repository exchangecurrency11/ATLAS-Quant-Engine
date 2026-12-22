"""Does coming NEAR an FVG/OB (not touching it) make a better entry? Research only.

Margins fixed in advance: 0, 0.25, 0.5 and 1 ATR(4H) short of the zone.
"""
import json
import time

import run
from combos import SPLIT, history, line, pick
from engine import F, FEE, H, Engine, average_true_range
from near_entry import WAIT, enter, zone_list
from zones import FILTERS

MARGINS = (0, .25, .5, 1)


def collect(e):
    out, reach = {}, []
    first = max(249, (e.start - e.f[0]["t"]) // F - 1)
    for i in range(first, len(e.f)):
        t = e.f[i]["t"] + F
        found = e.bos(i)
        if not found or t < e.start:
            continue
        ev, s = found
        ok = {n: v > 0 for n, v in e.score(i, s, ev)[1].items()}
        atr, k = average_true_range(e.f, i), (t - e.h[0]["t"]) // H
        for name, zone in zone_list(e, i, s, atr).items():
            if not zone or name == "FVG+OB ust uste":
                continue
            window = e.h[k:k + WAIT]
            if len(window) == WAIT:
                edge = zone[1] if s == 1 else zone[0]
                gap = min(s * ((b["l"] if s == 1 else b["h"]) - edge) for b in window) / atr
                run_ = s * (window[-1]["c"] - e.f[i]["c"]) / atr
                reach.append({"zone": name, "ok": ok, "gap": gap, "run": run_})
            for how in ("touch", "confirm"):
                for m in MARGINS:
                    got = enter(e, k, s, zone, atr, how, m)
                    if not got:
                        continue
                    entry, stop, u, lost = got
                    risk = s * (entry - stop)
                    if not .001 <= risk / entry <= .04:
                        continue
                    r = ({"net": -1 - FEE * (entry + stop) / risk, "hours": 0, "reason": "SL"}
                         if lost else e.exit({"s": s, "entry": entry, "stop": stop, "risk": risk,
                                              "target": entry + 3 * s * risk}, u))
                    if r:
                        out.setdefault((name, how, m), []).append(
                            {"known": t, "t": e.h[u]["t"], "asset": e.symbol, "ok": ok,
                             "side": "LONG" if s == 1 else "SHORT", **r,
                             "stress": r["net"] - 2 * (.0025 - FEE) * entry / risk})
    return out, reach


def main():
    now, data, reach = int(time.time()), {}, []
    for s in run.ASSETS:
        data[s], r = collect(Engine(s, history(s, now), 0))
        reach += r

    def cut(v):
        return [line([r for r in v if r["t"] < SPLIT]), line([r for r in v if r["t"] >= SPLIT])]
    for label, combo in FILTERS.items():
        for name in ("FVG", "OB", "FVG veya OB"):
            x = [r for r in reach if r["zone"] == name and all(r["ok"][c] for c in combo)]
            if not x:
                continue
            groups = {"degdi": [r for r in x if r["gap"] <= 0],
                      "0-0.5ATR yaklasti": [r for r in x if 0 < r["gap"] <= .5],
                      "0.5-1ATR": [r for r in x if .5 < r["gap"] <= 1],
                      "hic gelmedi": [r for r in x if r["gap"] > 1]}
            print("REACH", label, name, len(x), json.dumps(
                {g: [len(v), round(sum(r["run"] for r in v) / len(v), 2) if v else None]
                 for g, v in groups.items()}))
    for name in ("FVG", "OB", "FVG veya OB"):
        for how in ("touch", "confirm"):
            for m in MARGINS:
                for label, combo in FILTERS.items():
                    rows = [r for s in run.ASSETS
                            for r in pick(data[s].get((name, how, m), []), combo)]
                    print("NEAR", name, how, m, label, json.dumps(cut(rows)))
                    if label != "filtresiz":
                        print("  SIDE", name, how, m, label, json.dumps(
                            {x: cut([r for r in rows if r["side"] == x]) for x in ("LONG", "SHORT")}))


if __name__ == "__main__":
    main()
