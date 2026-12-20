"""Read-only hybrid data comparison. No signals, writes to GitHub or orders."""
import argparse
import json
import math
import os
import re
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path
from urllib.request import Request, urlopen

ASSETS = ("BTC", "ETH", "SOL")
PERIODS = {"1hour": ("1H", 3600), "4hour": ("4H", 14400), "daily": ("Daily", 86400)}
FIELDS = ("open", "high", "low", "close", "volume")
BRANCHES = {"main": "main", "experiment": "experiment/v7-signal-quality-20261103",
            "research": "research/v9-prestart-live-data-compatibility-20261111"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def epoch(value):
    if type(value) is int:
        return value
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(dt.tzinfo is not None, "timezone missing")
    return dt.timestamp()


def get(path):
    repo = os.environ.get("GITHUB_REPOSITORY", "exchangecurrency11/ATLAS-Quant-Engine")
    headers = {"Accept": "application/vnd.github.raw+json"}
    if os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    with urlopen(Request("https://api.github.com/repos/"+repo+"/"+path, headers=headers), timeout=12) as r:
        return json.load(r)


def sources(target, folder=None):
    files = {"prices": ("main", "market_data.json"), "structures": ("main", "market_structure_data.json"),
             "eth": ("experiment", target.strftime("forward/eth/snapshots/%Y-%m-%dT%H-00Z.json")),
             "v9": ("research", "forward/v9_next_4h_color/hourly/latest.json")}
    refs, data, errors = {}, {}, {}
    if folder:
        refs = json.loads((folder/"refs.json").read_text())
    else:
        for key, branch in BRANCHES.items():
            try:
                refs[key] = get("git/ref/heads/"+branch)["object"]["sha"]
            except Exception as exc:
                errors[key] = type(exc).__name__
    for name, (key, path) in files.items():
        try:
            require(re.fullmatch("[a-f0-9]{40}", refs[key]), "invalid commit")
            data[name] = json.loads((folder/(name+".json")).read_text()) if folder else get(
                "contents/"+path+"?ref="+refs[key])
        except Exception as exc:
            errors[name] = type(exc).__name__
    return data, refs, errors


def one(doc, symbol, tf):
    rows = [r for r in doc["results"] if isinstance(r, dict) and
            r.get("symbol") == symbol and r.get("interval") == tf]
    require(len(rows) == 1 and rows[0]["status"] == "READY", "missing/duplicate/unready "+tf)
    return rows[0]


def candle(c):
    o,h,l,p,v = (c[k] for k in FIELDS)
    require(all(type(x) in (int,float) and math.isfinite(x) for x in (o,h,l,p,v))
            and 0 < l <= min(o,p) <= max(o,p) <= h and v >= 0, "invalid OHLCV")
    return {k:c[k] for k in FIELDS}


def read_asset(data, asset, t):
    symbol = asset+"USDT_PERP.A"
    result = {}
    if asset == "ETH":
        d = data["eth"]
        require(d["symbol"] == symbol and d["status"] == "VERIFIED_PAPER_OBSERVATION"
                and d["paperForwardObservation"] is True and epoch(d["targetClosed1HUTC"]) == t
                and t <= epoch(d["observedAtUTC"]) < t+3600, "unverified ETH observation")
        require(all(d["crossTimeframeOHLCVVerifiedLast5"][k] == 5 for k in
                    ("1H_matches_4H","1H_matches_daily")) and
                all(re.fullmatch("[0-9a-f]{64}",d["sourceSHA256"][tf]) for tf in PERIODS), "ETH evidence")
    else:
        require(t <= epoch(data["prices"]["checkedAtUTC"]) < t+3600, "stale price feed")
    for tf,(label,seconds) in PERIODS.items():
        if asset == "ETH":
            row = d["marketContext"][symbol]["timeframes"][tf]
            structure = row["structureData"]
            require(structure["status"] == "READY" and structure["interval"] == tf, "ETH structure")
        else:
            row = one(data["prices"], symbol, tf)
            structure = one(data["structures"], symbol, tf)
        end = t//seconds*seconds
        require(epoch(row["closeTimeUTC"]) == epoch(structure["lastCloseTimeUTC"]) == end, "stale "+tf)
        indicators = {k:row["indicators"][k] for k in ("RSI14","EMA20","EMA50","EMA200","MACDHistogram")}
        require(all(math.isfinite(x) for x in indicators.values()) and 0 <= indicators["RSI14"] <= 100,
                "invalid indicators")
        result[label] = dict(closeUTC=row["closeTimeUTC"], OHLCV=candle(row["candle"]),
                             indicators=indicators, structureEvents=structure["structure"])
    return result


def compare(data, asset, rows, t):
    v = data["v9"]
    require(v["status"] == "V9_HOURLY_OBSERVATION_VERIFIED_PAPER_CONTEXT_ONLY"
            and epoch(v["closed1HUTC"]) == t, "stale reference")
    diffs = {}
    for label,row in rows.items():
        ref = v["assets"][asset+"USDT"][label]
        require(epoch(ref["closedAtUTC"]) == epoch(row["closeUTC"]), "reference time")
        other = candle(ref["OHLCV"])
        diffs[label] = [k for k in FIELDS if not math.isclose(row["OHLCV"][k],other[k],
                         rel_tol=0, abs_tol=1e-6 if k=="volume" else 0)]
    return diffs


def indicator_compare(data, asset, rows, t):
    # V9 may seed EMA with different history. Report numeric deltas;
    # no indicator or signal equivalence is assumed.
    if epoch(data["v9"]["closed1HUTC"]) != t:
        raise ValueError("stale reference")
    result = {}
    for label, row in rows.items():
        ref = data["v9"]["assets"][asset+"USDT"][label]
        require(epoch(ref["closedAtUTC"]) == epoch(row["closeUTC"]), "reference time")
        result[label] = {}
        for key,value in row["indicators"].items():
            other = ref.get(key)
            result[label][key] = (value-other if type(other) in (int,float)
                                  and math.isfinite(other) else None)
    return result


def build(data,t):
    require(t%3600 == 0, "hour boundary required")
    assets,health,comparison,indicator_deltas = {},{},{},{}
    for a in ASSETS:
        try:
            assets[a] = read_asset(data,a,t)
            health[a] = "READY"
        except (LookupError,TypeError,ValueError,AttributeError,OverflowError) as exc:
            health[a] = "UNAVAILABLE "+str(exc)[:100]
            continue
        try:
            comparison[a] = compare(data,a,assets[a],t)
            indicator_deltas[a] = indicator_compare(data,a,assets[a],t)
        except (LookupError,TypeError,ValueError,AttributeError,OverflowError):
            comparison[a] = None
            indicator_deltas[a] = None
    return dict(mode="SHADOW_ONLY",targetUTC=t,health=health,
                availablePairs=list(combinations(assets,2)),v9OhlcvDifferences=comparison, v9IndicatorDeltas=indicator_deltas),assets


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input",type=Path)
    parser.add_argument("--target",help="UTC ISO hour for replay")
    parser.add_argument("--out",type=Path,default=Path("out"))
    args = parser.parse_args()
    stamp = epoch(args.target) if args.target else int(datetime.now(timezone.utc).timestamp())//3600*3600
    require(stamp%3600 == 0, "invalid hour")
    target = datetime.fromtimestamp(stamp,timezone.utc)
    data,refs,errors = sources(target,args.input)
    summary,assets = build(data,int(stamp))
    summary.update(refs=refs,sourceErrors=errors)
    dest=args.out/target.strftime("%Y%m%dT%HZ")
    dest.mkdir(parents=True,exist_ok=True)
    for a in ASSETS:
        doc = dict(asset=a,targetUTC=int(stamp),status=summary["health"][a],frames=assets.get(a))
        (dest/(a+".json")).write_text(json.dumps(doc,indent=2,allow_nan=False)+"\n")
    (dest/"health.json").write_text(json.dumps(summary,indent=2)+"\n")
    print(json.dumps(summary))
