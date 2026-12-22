"""Hourly V4 state for BTC, ETH and SOL. One asset failing never stops the others.

Closed history: checksummed Binance USD-M archives (cached on disk).
Newest hours not archived yet: Coinalyze 1H, cross-checked where they overlap.
"""
import argparse
import csv
import hashlib
import io
import json
import os
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zipfile import ZipFile

import near_entry
import patterns
from engine import D, EARLY, F, H, MIN_SCORE, POINTS, Engine, stats
from market_structure import analyze
from download_binance_um_history import BASE, download_month, get, months_inclusive

ASSETS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
FIRST_MONTH = "2022-09"
FORWARD_START = int(datetime(2026, 12, 23, tzinfo=timezone.utc).timestamp())
# Measured 2026-12-13..21: prices agree within 0.01%; the live source under-reports
# volume by 5-11% in about 1% of hours. Archived hours always use the archive value.
PRICE_TOLERANCE, VOLUME_TOLERANCE, MAX_VOLUME_CONFLICT_SHARE = .001, .05, .05
DAILY = BASE.replace("/monthly/", "/daily/")


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def archive_day(symbol, day):
    url = f"{DAILY}/{symbol}/1h/{symbol}-1h-{day}.zip"
    blob = get(url)
    declared = get(url + ".CHECKSUM", max_size=2000).decode("utf-8-sig").split()[0].lower()
    if hashlib.sha256(blob).hexdigest() != declared:
        raise ValueError("CHECKSUM mismatch " + url)
    rows = []
    with ZipFile(io.BytesIO(blob)) as z:
        name, = [n for n in z.namelist() if n.endswith(".csv")]
        for a in csv.reader(io.StringIO(z.read(name).decode("utf-8-sig"))):
            if a and a[0].isdigit():
                t = int(a[0])
                rows.append({"t": t // 1000000 if t >= 10 ** 15 else t // 1000,
                             **dict(zip("ohlcv", map(float, a[1:6])))})
    if len(rows) != 24:
        raise ValueError("Incomplete archive day " + day)
    return rows


def cached(path, load):
    if path.exists():
        return json.loads(path.read_text())
    rows = [{k: r[k] for k in ("t", "o", "h", "l", "c", "v")} for r in load()]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, separators=(",", ":")))
    return rows


def archive(symbol, now, cache):
    today = datetime.fromtimestamp(now, timezone.utc).date()
    previous = (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    months = months_inclusive(FIRST_MONTH, previous)

    def month(ym):
        return cached(cache / symbol / (ym + ".json"),
                      lambda: download_month(symbol, ym)[2])
    out = []
    with ThreadPoolExecutor(6) as pool:
        jobs = [pool.submit(month, ym) for ym in months]
        for i, job in enumerate(jobs):
            try:
                out += job.result()
            except RuntimeError:
                # The newest monthly file appears a few days late: use its days.
                if i != len(jobs) - 1:
                    raise
    day = datetime.fromtimestamp(out[-1]["t"] + H, timezone.utc).date()
    while day < today:
        key = day.isoformat()
        try:
            out += cached(cache / symbol / (key + ".json"),
                          lambda: archive_day(symbol, key))
        except RuntimeError:
            break  # not published yet; the live source covers it
        day += timedelta(days=1)
    return out


def live(now, key, days=9):
    query = ("symbols=%s&interval=1hour&from=%d&to=%d" %
             (",".join(a + "_PERP.A" for a in ASSETS), now - days * D, now))
    request = urllib.request.Request("https://api.coinalyze.net/v1/ohlcv-history?" + query,
                                     headers={"api_key": key, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.load(response)
    return {x["symbol"].split("_")[0]: sorted(
        ({"t": int(b["t"]), **{k: float(b[k]) for k in "ohlcv"}} for b in x["history"]),
        key=lambda b: b["t"]) for x in data}


def merge(old, new, now):
    """Closed bars only. Returns bars, the forming bar's open, and overlap count."""
    target = now // H * H
    known = {b["t"]: b for b in old[-240:]}
    checked, conflicts = 0, []
    for b in new:
        a = known.get(b["t"])
        if a:
            for k in "ohlc":
                if abs(a[k] - b[k]) > PRICE_TOLERANCE * a[k]:
                    raise ValueError("SOURCE_PRICE_CONFLICT %s %s" % (iso(b["t"]), k))
            if abs(a["v"] - b["v"]) > VOLUME_TOLERANCE * max(a["v"], 1e-9):
                conflicts.append(iso(b["t"]))
            checked += 1
    if not checked:
        raise ValueError("SOURCES_DO_NOT_OVERLAP")
    if len(conflicts) > max(1, MAX_VOLUME_CONFLICT_SHARE * checked):
        raise ValueError("SOURCE_VOLUME_CONFLICT in %d of %d hours" % (len(conflicts), checked))
    last = old[-1]["t"]
    out = old + [b for b in new if last < b["t"] < target]
    if out[-1]["t"] + H != target:
        raise ValueError("LATEST_HOUR_MISSING: last close " + iso(out[-1]["t"] + H))
    quality = {"overlapHours": checked, "volumeConflictHoursUTC": conflicts,
               "liveHoursNotYetArchived": len(out) - len(old)}
    return out, next((b["o"] for b in new if b["t"] == target), None), quality


def clean(setup):
    return {k: iso(v) if k in ("bosClose", "confirmedAt") else v for k, v in setup.items()}


def trade(r, e):
    side = 1 if r["side"] == "LONG" else -1
    out = {"id": "|".join((r["asset"], r.get("zone", "V4"), r["side"], iso(r["t"]))),
           "entryUTC": iso(r["t"]), **{k: r[k] for k in ("side", "entry", "stop", "target")},
           "supportingPattern": recent_pattern(e, r["t"], side)}
    out.update({k: r[k] for k in ("score", "zone", "zoneLow", "zoneHigh") if k in r})
    if "net" in r:
        out.update(exitUTC=iso(r["t"] + r["hours"] * H), exit=r["exit"],
                   reason=r["reason"], netR=round(r["net"], 4))
    return out


def recent_pattern(e, t, side):
    """Same-direction top/bottom formation in the last 48 hours. A note, not a rule."""
    last = (t - e.f[0]["t"]) // F - 1
    for i in range(last, last - 13, -1):
        for name, s, _ in patterns.detect(e.f, i):
            if s == side:
                return name
    return None


def zone_books(e, start, end):
    out, events = {}, []
    for kind in ("FVG", "OB"):
        b = near_entry.book(e, kind, start)
        w = b["waiting"]
        out[kind] = {
            "waitingOrder": {**{k: v for k, v in w.items() if k not in ("asset", "zone")},
                             "bosClose": iso(w["bosClose"]), "expires": iso(w["expires"])} if w else None,
            "openPaperTrade": trade(b["open"], e) if b["open"] else None,
            "forward": {"since": iso(start), **stats(b["records"]),
                        "trades_list": [trade(r, e) for r in b["records"]]}}
        if w:
            events.append({"stage": "ZONE_WAIT", "event": kind, "level": w["entry"],
                           "side": w["side"], "close": w["bosClose"]})
        for r in b["records"] + ([b["open"]] if b["open"] else []):
            events.append({"stage": "ZONE_ENTRY", "event": kind, "level": r["entry"],
                           "side": r["side"], "close": r["t"]})
            if "net" in r:
                events.append({"stage": "ZONE_EXIT", "event": kind + "_" + r["reason"],
                               "level": r["exit"], "side": r["side"],
                               "close": r["t"] + r["hours"] * H, "netR": round(r["net"], 4)})
    return out, [x for x in events if x["close"] > end - D]


def zones_now(bars, name, seconds):
    """Latest structure events and the nearest still-valid zone on each side of price."""
    z = analyze(bars[-250:], name, as_of=bars[-1]["t"] + seconds)
    price, out = bars[-1]["c"], {}
    for kind in ("BOS", "CHoCH"):
        hit = [q for q in z["structure"] if q["event"] == kind]
        out["last" + kind] = {"side": hit[-1]["direction"], "level": hit[-1]["brokenLevel"],
                              "closeUTC": iso(hit[-1]["at"] + seconds),
                              "new": hit[-1]["at"] == bars[-1]["t"]} if hit else None
    pools = {"FVG": [(q["low"], q["high"], q["side"]) for q in z["fvg"] if q["state"] != "filled"],
             "OB": [(q["body"]["low"], q["body"]["high"], q["side"]) for q in z["orderBlocks"]
                    if q["state"] != "invalidated"]}
    for kind, pool in pools.items():
        for where, inside in (("support", [q for q in pool if q[2] == "bullish" and q[0] <= price]),
                              ("resistance", [q for q in pool if q[2] == "bearish" and q[1] >= price])):
            best = min(inside, key=lambda q: abs(price - (q[1] if where == "support" else q[0])),
                       default=None)
            out[kind + "_" + where] = [best[0], best[1]] if best else None
    return out


def evaluate(symbol, h, next_open, quality=None, start=FORWARD_START):
    e = Engine(symbol, h, start=0)
    end = e.end
    e.start = max(start, e.start)
    now = e.replay()
    x4, xd, x1 = e.fi[-1], e.higher(end)[0], e.hi[-1]
    xw = e.higher(end)[1]
    events = []
    for u in range(len(h) - 24, len(h)):
        for ev in e.early(u):
            events.append({"stage": "A1", **ev, "close": ev["close"]})
    for i in range(len(e.f) - 6, len(e.f)):
        found = e.bos(i)
        if found and e.higher(e.f[i]["t"] + F)[0]["bias"] != -found[1]:
            events.append({"stage": "A2", "event": "BOS_4H", "level": found[0]["brokenLevel"],
                           "side": "LONG" if found[1] == 1 else "SHORT",
                           "close": e.f[i]["t"] + F})
    entries = now["records"] + ([now["open"]] if now["open"] else [])
    for r in entries:
        if r["t"] > end - D:
            events.append({"stage": "A3", "event": "PAPER_ENTRY", "level": r["entry"],
                           "side": r["side"], "close": r["t"]})
    for r in now["records"]:
        closed = r["t"] + r["hours"] * H
        if closed > end - D:
            events.append({"stage": "EXIT", "event": r["reason"], "level": r["exit"],
                           "side": r["side"], "close": closed, "netR": round(r["net"], 4)})
    books, more = zone_books(e, max(start, e.start), end)
    events += more
    shapes = [{"name": z["name"], "side": "LONG" if z["s"] == 1 else "SHORT", "closeUTC": iso(z["t"]),
               "new": z["t"] == end} for z in patterns.signals(e, len(e.f) - 40)
              if z["t"] > end - 2 * D]
    setup = now["setup"]
    if now["open"] or (setup and setup["state"] == "CONFIRMED_WAITING_NEXT_OPEN"):
        stage = "A3"
    elif setup and xd["bias"] != (-1 if setup["side"] == "LONG" else 1):
        stage = "A2"
    elif any(ev["stage"] == "A1" and ev["close"] == end for ev in events):
        stage = "A1"
    else:
        stage = "WAIT"
    seen, unique = set(), []
    for ev in sorted(events, key=lambda ev: ev["close"]):
        isnew, ev = ev["close"] == end, {**ev, "close": iso(ev["close"])}
        ev["id"] = "|".join((symbol, ev["stage"], ev["event"], ev["side"], ev["close"]))
        if ev["id"] not in seen:
            seen.add(ev["id"])
            unique.append({**ev, "new": isnew})

    def show(x, bars=None, seconds=0):
        extra = {}
        if bars:
            b, prev = bars[-1], bars[-2]
            base = sum(q["v"] for q in bars[-21:-1]) / 20
            extra = {"closeUTC": iso(b["t"] + seconds), "open": b["o"], "high": b["h"],
                     "low": b["l"], "close": b["c"],
                     "changePct": round(100 * (b["c"] / prev["c"] - 1), 3),
                     "volumeChangePct": round(100 * (b["v"] / prev["v"] - 1), 1) if prev["v"] else None,
                     "relativeVolume20": round(b["v"] / base, 2) if base else None}
        return {**extra, "EMA20": x["EMA20"], "EMA50": x["EMA50"], "RSI14": round(x["RSI14"], 2),
                "MACDHistogram": x["hist"], "bias": x["bias"], "trend": x["trend"]}
    out = {"status": "READY", "closeUTC": iso(end), "close": h[-1]["c"], "stage": stage,
           "sourceQuality": quality,
           "setup": clean(setup) if setup else None,
           "openPaperTrade": trade(now["open"], e) if now["open"] else None,
           "context": {"weekly": show(xw), "daily": show(xd, e.d, D),
                       "4H": show(x4, e.f, F), "1H": show(x1, h, H)},
           "levels": {"daily": zones_now(e.d, "daily", D), "4H": zones_now(e.f, "4hour", F),
                      "1H": zones_now(h, "1hour", H)},
           "candles4H": [[iso(b["t"]), b["o"], b["h"], b["l"], b["c"], round(b["v"], 1)]
                         for b in e.f[-30:]],
           "events": unique,
           "forward": {"since": iso(e.start), **stats(now["records"]),
                       "trades_list": [trade(r, e) for r in now["records"]]},
           "zoneEntries": books, "patterns": shapes}
    if setup and setup["state"] == "CONFIRMED_WAITING_NEXT_OPEN" and next_open:
        out["setup"]["provisionalEntry"] = next_open
    return out


def build(now, histories):
    assets = {}
    for symbol in ASSETS:
        try:
            assets[symbol] = evaluate(symbol, *histories(symbol))
        except Exception as exc:  # isolate: report the gap, never guess a score
            assets[symbol] = {"status": "DATA_MISSING", "stage": None,
                              "reason": (type(exc).__name__ + ": " + str(exc))[:200]}
    return {"schemaVersion": 1, "engine": "ATLAS V4 Adaptive Momentum",
            "generatedAtUTC": iso(now), "targetCloseUTC": iso(now // H * H),
            "minimumScore": MIN_SCORE, "maximumPoints": POINTS,
            "earlyWarningThresholds": {**EARLY, "validated": False},
            "stages": {"A1": "early warning, not an entry", "A2": "setup developing, not an entry",
                       "A3": "paper entry confirmed", "WAIT": "nothing active",
                       "ZONE_WAIT": "paper order near FVG/OB waiting", "ZONE_ENTRY": "paper zone entry filled",
                       "ZONE_EXIT": "paper zone trade closed", "EXIT": "V4 paper trade closed"},
            "patternsAreContextOnly": True, "zoneEntriesValidated": False,
            "candleColumns": ["openUTC", "open", "high", "low", "close", "volume"],
            "paperOnly": True, "brokerOrders": False, "fundingIncluded": False,
            "scoreIsNotWinProbability": True, "assets": assets}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", default=".v4_cache")
    p.add_argument("--out", default="v4_state.json")
    p.add_argument("--backtest", help="also write full-history results here")
    a = p.parse_args()
    now, cache = int(time.time()), Path(a.cache)
    recent = live(now, os.environ["COINALYZE_API_KEY"].strip())
    loaded = {}

    def histories(symbol):
        h, opening, quality = merge(archive(symbol, now, cache), recent[symbol], now)
        loaded[symbol] = h
        print(symbol, "bars", len(h), "quality", json.dumps(quality))
        return h, opening, quality
    state = build(now, histories)
    Path(a.out).write_text(json.dumps(state, separators=(",", ":")) + "\n")
    for s, x in state["assets"].items():
        print(s, x["status"], x["stage"], x.get("reason", ""), json.dumps(x.get("setup")))
    if a.backtest:
        report = {}
        for s, h in loaded.items():
            e = Engine(s, h, 0)
            records = e.replay()["records"]
            weeks = 52
            early = [ev for u in range(len(h) - weeks * 168, len(h)) for ev in e.early(u)[:1]]
            years = sorted({iso(r["t"])[:4] for r in records})
            report[s] = {"from": iso(e.start), "all": stats(records),
                         "byYear": {y: stats([r for r in records if iso(r["t"])[:4] == y])
                                    for y in years},
                         "earlyWarningsPerWeek": round(len(early) / weeks, 2),
                         "trades": [trade(r, e) for r in records]}
            print("BACKTEST", s, json.dumps({k: v for k, v in report[s].items() if k != "trades"}))
        Path(a.backtest).write_text(json.dumps(report, indent=1) + "\n")
    if all(x["status"] != "READY" for x in state["assets"].values()):
        raise SystemExit("No asset had verified data")


if __name__ == "__main__":
    main()
