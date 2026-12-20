"""Phase 3 deterministic multi-timeframe analysis roles.

Consumes only the already-validated shadow snapshot. It never creates trade
signals, orders, alerts, or production writes. Missing inputs remain UNKNOWN.
"""
import argparse
import json
import math
from pathlib import Path

ASSETS = ("BTC", "ETH", "SOL")
TIMEFRAMES = ("Daily", "4H", "1H")
VALID_EVENTS = {"BOS", "CHoCH"}


def _load(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def smc_agent(asset_doc):
    """Summarize recorded BOS/CHoCH; do not fabricate OB/FVG/liquidity data."""
    if asset_doc.get("status") != "READY" or not isinstance(asset_doc.get("frames"), dict):
        return {"status": "UNAVAILABLE", "timeframes": {}, "limitations": ["validated frames missing"]}
    result = {}
    for tf in TIMEFRAMES:
        frame = asset_doc["frames"].get(tf)
        if not isinstance(frame, dict):
            result[tf] = {"status": "UNAVAILABLE"}
            continue
        events = frame.get("structureEvents")
        if not isinstance(events, list):
            result[tf] = {"status": "UNAVAILABLE"}
            continue
        close = frame.get("closeUTC")
        eligible = []
        for event in events:
            if not isinstance(event, dict) or event.get("event") not in VALID_EVENTS:
                continue
            if event.get("direction") not in ("bullish", "bearish"):
                continue
            if not _finite(event.get("at")) or not _finite(event.get("brokenLevel")):
                continue
            eligible.append(event)
        eligible.sort(key=lambda x: x["at"])
        latest = eligible[-1] if eligible else None
        result[tf] = {
            "status": "RECORDED_EVENTS_ONLY",
            "latestEvent": ({k: latest.get(k) for k in ("event", "direction", "at", "brokenLevel")}
                            if latest else None),
            "recordedEventCount": len(eligible),
            "orderBlocks": "NOT_PROVIDED_BY_VALIDATED_INPUT",
            "fairValueGaps": "NOT_PROVIDED_BY_VALIDATED_INPUT",
            "liquidityMap": "NOT_PROVIDED_BY_VALIDATED_INPUT",
        }
    available = [v for v in result.values() if v.get("status") == "RECORDED_EVENTS_ONLY"]
    return {
        "status": "PARTIAL" if len(available) != len(TIMEFRAMES) else "READY",
        "timeframes": result,
        "crossTimeframeStructure": "INSUFFICIENT" if len(available) != len(TIMEFRAMES) else
            ("ALIGNED" if len({v["latestEvent"]["direction"] for v in available if v["latestEvent"]}) == 1
             and all(v["latestEvent"] for v in available) else "MIXED_OR_NO_EVENT"),
        "limitations": ["No OB/FVG/liquidity inference without source fields"],
    }


def trend_agent(asset_doc):
    """Explain EMA/RSI/MACD alignment; this is context, not an entry signal."""
    if asset_doc.get("status") != "READY" or not isinstance(asset_doc.get("frames"), dict):
        return {"status": "UNAVAILABLE", "timeframes": {}, "alignment": "UNKNOWN"}
    rows = {}
    for tf in TIMEFRAMES:
        frame = asset_doc["frames"].get(tf)
        ind = frame.get("indicators") if isinstance(frame, dict) else None
        if not isinstance(ind, dict) or not all(_finite(ind.get(k)) for k in
                ("EMA20", "EMA50", "EMA200", "RSI14", "MACDHistogram")):
            rows[tf] = {"status": "UNAVAILABLE", "bias": "UNKNOWN"}
            continue
        bullish = ind["EMA20"] > ind["EMA50"] > ind["EMA200"] and ind["MACDHistogram"] > 0
        bearish = ind["EMA20"] < ind["EMA50"] < ind["EMA200"] and ind["MACDHistogram"] < 0
        bias = "BULLISH" if bullish else "BEARISH" if bearish else "MIXED"
        rows[tf] = {
            "status": "READY", "bias": bias,
            "rsi14": ind["RSI14"], "macdHistogram": ind["MACDHistogram"],
            "emaStack": "20>50>200" if ind["EMA20"] > ind["EMA50"] > ind["EMA200"]
                        else "20<50<200" if ind["EMA20"] < ind["EMA50"] < ind["EMA200"] else "MIXED",
        }
    ready = [rows[tf]["bias"] for tf in TIMEFRAMES if rows[tf]["status"] == "READY"]
    complete = len(ready) == len(TIMEFRAMES)
    return {
        "status": "READY" if complete else "PARTIAL",
        "timeframes": rows,
        "alignment": ready[0] if complete and len(set(ready)) == 1 else
                     "CONFLICT" if len(set(ready)) > 1 else "UNKNOWN",
        "tradeSignal": False,
    }


def macro_agent(dest, target_utc):
    """Use only a timestamped, source-attributed macro_context.json, if supplied."""
    doc = _load(dest / "macro_context.json")
    if not doc:
        return {
            "status": "UNAVAILABLE", "bias": "UNKNOWN",
            "reason": "No verified macro_context.json supplied",
            "tradeSignal": False,
        }
    if type(doc.get("asOfUTC")) is not int or doc["asOfUTC"] > target_utc:
        return {"status": "REJECTED", "bias": "UNKNOWN", "reason": "invalid or future macro timestamp",
                "tradeSignal": False}
    sources = doc.get("sources")
    observations = doc.get("observations")
    if not isinstance(sources, list) or not sources or not all(isinstance(x, str) and x.strip() for x in sources):
        return {"status": "REJECTED", "bias": "UNKNOWN", "reason": "source attribution missing",
                "tradeSignal": False}
    if not isinstance(observations, list) or not observations:
        return {"status": "REJECTED", "bias": "UNKNOWN", "reason": "macro observations missing",
                "tradeSignal": False}
    return {
        "status": "CONTEXT_ONLY", "bias": "UNKNOWN",
        "asOfUTC": doc["asOfUTC"], "sources": sources,
        "sourceStatus": doc.get("sourceStatus", {}),
        "observations": observations, "limitations": doc.get("limitations", []),
        "tradeSignal": False,
    }


def run(dest):
    health = _load(dest / "health.json")
    target = health.get("targetUTC")
    if type(target) is not int:
        raise ValueError("health targetUTC must be an integer")
    assets = {a: _load(dest / (a + ".json")) for a in ASSETS}
    result = {
        "schemaVersion": 1,
        "mode": "PHASE3_READ_ONLY_ANALYSIS",
        "targetUTC": target,
        "smcAgent": {a: smc_agent(assets[a]) for a in ASSETS},
        "trendAgent": {a: trend_agent(assets[a]) for a in ASSETS},
        "macroAgent": macro_agent(dest, target),
        "decisionAuthority": {
            "createsTradeSignals": False, "executesOrders": False,
            "sendsAlerts": False, "canOverrideRisk": False,
            "productionChanged": False,
        },
    }
    (dest / "analysis_agents.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "mode": result["mode"], "targetUTC": target,
        "smc": {a: result["smcAgent"][a]["status"] for a in ASSETS},
        "trend": {a: result["trendAgent"][a]["alignment"] for a in ASSETS},
        "macro": result["macroAgent"]["status"],
        "tradeSignals": False,
    }))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dest", type=Path, required=True)
    args = parser.parse_args()
    run(args.dest)
