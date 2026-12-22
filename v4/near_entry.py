"""Second paper book: after a filtered 4H BOS, enter when price comes back NEAR an
FVG or order block (within 1 ATR of it). LONG and SHORT. Paper only.

The order is fixed at the BOS close and waits 48 hours. Stop is 0.1 ATR beyond the
zone, target 3R, exits as in V4. A fill hour that also reaches the stop is a loss.
"""
from engine import F, FEE, H, average_true_range

WAIT, REACH, MARGIN = 48, 3, 1
REQUIRED = ("daily", "volume4H", "momentum4H")


def zone_list(e, i, s, atr):
    z, side = e.structure(i), "bullish" if s == 1 else "bearish"
    fvg = [(q["low"], q["high"], q["low"], q["high"]) for q in z["fvg"]
           if q["side"] == side and q["state"] != "filled"]
    ob = [(q["body"]["low"], q["body"]["high"], q["wick"]["low"], q["wick"]["high"])
          for q in z["orderBlocks"] if q["side"] == side and q["state"] != "invalidated"]
    both = [(max(a[0], b[0]), min(a[1], b[1]), min(a[2], b[2]), max(a[3], b[3]))
            for a in fvg for b in ob if max(a[0], b[0]) < min(a[1], b[1])]
    close = e.f[i]["c"]

    def nearest(zs):
        near = (lambda q: q[1]) if s == 1 else (lambda q: q[0])
        zs = [q for q in zs if 0 < s * (close - near(q)) <= REACH * atr]
        return min(zs, key=lambda q: s * (close - near(q))) if zs else None
    return {"FVG": nearest(fvg), "OB": nearest(ob), "FVG veya OB": nearest(fvg + ob),
            "FVG+OB ust uste": nearest(both)}


def levels(s, zone, atr, margin):
    edge = (zone[1] if s == 1 else zone[0]) + s * margin * atr
    return edge, (zone[2] - .1 * atr if s == 1 else zone[3] + .1 * atr)


def enter(e, k, s, zone, atr, how, margin=0):
    """Returns entry, stop, first hour held, lost in the fill hour."""
    edge, stop = levels(s, zone, atr, margin)
    touched = False
    for u in range(k, min(k + WAIT, len(e.h))):
        b = e.h[u]
        reach = b["l"] <= edge if s == 1 else b["h"] >= edge
        if how == "touch":
            if reach:
                price = min(edge, b["o"]) if s == 1 else max(edge, b["o"])
                return price, stop, u + 1, (b["l"] <= stop if s == 1 else b["h"] >= stop)
            continue
        touched = touched or reach
        if s * (b["c"] - stop) <= 0 or u + 1 >= len(e.h):
            return None
        if touched and s * (b["c"] - b["o"]) > 0 and s * (b["c"] - edge) > 0:
            return e.h[u + 1]["o"], stop, u + 1, False
    return None


def book(e, kind, start):
    records, opened, waiting, busy = [], None, None, 0
    first = max(249, (max(start, e.start) - e.f[0]["t"]) // F - 1)
    for i in range(first, len(e.f)):
        t = e.f[i]["t"] + F
        found = e.bos(i)
        if t < start or t < busy or not found:
            continue
        ev, s = found
        parts = e.score(i, s, ev)[1]
        atr = average_true_range(e.f, i)
        zone = zone_list(e, i, s, atr)[kind]
        if not zone or not all(parts[x] for x in REQUIRED):
            continue
        k = (t - e.h[0]["t"]) // H
        base = {"asset": e.symbol, "zone": kind, "side": "LONG" if s == 1 else "SHORT",
                "zoneLow": zone[0], "zoneHigh": zone[1], "bosClose": t}
        got = enter(e, k, s, zone, atr, "touch", MARGIN)
        if not got:
            edge, stop = levels(s, zone, atr, MARGIN)
            risk = s * (edge - stop)
            if k + WAIT > len(e.h) and .001 <= risk / edge <= .04:
                waiting = {**base, "entry": edge, "stop": stop, "target": edge + 3 * s * risk,
                           "expires": t + WAIT * H}
            continue
        entry, stop, k, lost = got
        risk = s * (entry - stop)
        if not .001 <= risk / entry <= .04:
            continue
        p = {"s": s, "entry": entry, "stop": stop, "risk": risk, "target": entry + 3 * s * risk}
        rec = {**base, "t": e.h[k - 1]["t"] + H, "entry": entry, "stop": stop, "target": p["target"]}
        r = ({"net": -1 - FEE * (entry + stop) / risk, "hours": 0, "reason": "SL", "exit": stop}
             if lost else e.exit(p, k))
        if r is None:
            opened, waiting = rec, None
            break
        records.append({**rec, **r})
        busy = rec["t"] + r["hours"] * H
        if waiting and waiting["bosClose"] < busy:
            waiting = None
    return {"records": records, "open": opened, "waiting": waiting}
