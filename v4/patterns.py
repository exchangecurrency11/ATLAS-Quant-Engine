"""Rounded and double tops/bottoms on closed 4H candles. No future candles used.

Definitions fixed before testing:
- rounded: a parabola fits the last 20, 30 or 40 closes (R2 >= 0.7), its turning
  point lies 35-75% into the window and both sides rise/fall at least 1.5 ATR
- double: two confirmed swing points within 0.5 ATR, 5-40 candles apart, with a
  move of at least 2 ATR between them, and a close beyond that middle point
"""
from engine import F, average_true_range


def rounded(closes, atr):
    n = len(closes)
    xs = [i - (n - 1) / 2 for i in range(n)]
    s2, s4 = sum(x * x for x in xs), sum(x ** 4 for x in xs)
    mean = sum(closes) / n
    b = sum(x * y for x, y in zip(xs, closes)) / s2
    a = (sum(x * x * y for x, y in zip(xs, closes)) - s2 * mean) / (s4 - s2 * s2 / n)
    if not a:
        return None
    c = mean - a * s2 / n
    total = sum((y - mean) ** 2 for y in closes)
    left = sum((y - (a * x * x + b * x + c)) ** 2 for x, y in zip(xs, closes))
    turn = -b / (2 * a)
    if (not total or 1 - left / total < .7 or
            not .35 <= (turn + (n - 1) / 2) / (n - 1) <= .75):
        return None
    if min(abs(a) * (xs[0] - turn) ** 2, abs(a) * (xs[-1] - turn) ** 2) < 1.5 * atr:
        return None
    return 1 if a > 0 else -1


def pivots(bars, key, sign, span=3):
    out = []
    for i in range(span, len(bars) - span):
        w = [sign * x[key] for x in bars[i - span:i + span + 1]]
        if w[span] == max(w) and w.count(w[span]) == 1:
            out.append(i)
    return out


def detect(f, i):
    """Patterns completed by the close of 4H candle i: (name, side, extreme price)."""
    if i < 60:
        return []
    atr, out = average_true_range(f, i), []
    for n in (20, 30, 40):
        w = f[i - n + 1:i + 1]
        s = rounded([x["c"] for x in w], atr)
        if s:
            out.append(("ROUNDED_BOTTOM" if s == 1 else "ROUNDED_TOP", s,
                        min(x["l"] for x in w) if s == 1 else max(x["h"] for x in w)))
            break
    w = f[i - 59:i + 1]
    for s, key, other in ((1, "l", "h"), (-1, "h", "l")):
        p = pivots(w, key, -s)
        if len(p) < 2:
            continue
        a, b = p[-2:]
        if not 5 <= b - a <= 40 or abs(w[a][key] - w[b][key]) > .5 * atr:
            continue
        middle = (max if s == 1 else min)(x[other] for x in w[a:b + 1])
        edge = (min if s == 1 else max)(w[a][key], w[b][key])
        if s * (middle - edge) >= 2 * atr and s * (w[-2]["c"] - middle) <= 0 < s * (w[-1]["c"] - middle):
            out.append(("DOUBLE_BOTTOM" if s == 1 else "DOUBLE_TOP", s, edge))
    return out


def signals(e, first):
    """New patterns only: the same pattern is not repeated for 20 candles."""
    last, out = {}, []
    for i in range(first, len(e.f)):
        for name, s, extreme in detect(e.f, i):
            if i - last.get(name, -99) >= 20:
                out.append({"i": i, "t": e.f[i]["t"] + F, "name": name, "s": s, "extreme": extreme})
            last[name] = i
    return out
