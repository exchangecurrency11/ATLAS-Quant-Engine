"""Build a deduplicated, point-in-time review of hypothetical paper outcomes.

Features are read only from the verified signal/watch snapshot, never from
post-entry candles. This is an exploratory learning artifact, not a backtest
dataset and not evidence of executable fills.
"""
import argparse
import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from paper_exit_inventory import epoch, _valid_snapshot

ASSETS=("BTC","ETH","SOL")
VARIANTS=("V4_baseline","V7_signal_filter","V7_signal_plus_retest")
FRAMES=("1hour","4hour","daily")


def _snapshot_path(root, asset, ts):
    name=datetime.fromtimestamp(ts,timezone.utc).strftime("%Y-%m-%dT%H-00Z.json")
    sub="eth/snapshots" if asset=="ETH" else "snapshots"
    return Path(root)/"forward"/sub/name


def _watch_features(root, record):
    asset=record["asset"]
    raw=record["rawExitRecord"]
    try:
        watch=raw["watchKnownUTC"]
        if type(watch) is not int:
            return {"status":"UNAVAILABLE","reason":"watch timestamp missing"}
        path=_snapshot_path(root,asset,watch)
        payload=path.read_bytes()
        doc=json.loads(payload)
        valid,reason=_valid_snapshot(doc,asset)
        if not valid or epoch(doc["targetClosed1HUTC"])!=watch:
            return {"status":"REJECTED","reason":reason or "watch snapshot target mismatch"}
        symbol=asset+"USDT_PERP.A"
        market=doc.get("marketContext",{}).get(symbol,{})
        frames=market.get("timeframes",{})
        labels={}
        for frame in FRAMES:
            vote=frames.get(frame,{}).get("directionVotes",{}).get("label")
            labels[frame]=vote if vote in ("bullish","bearish","mixed") else "UNKNOWN"
        desired="bullish" if raw.get("side")=="bullish" else "bearish" if raw.get("side")=="bearish" else None
        score=sum(labels[f]==desired for f in FRAMES) if desired else None
        variant_events={}
        for variant in VARIANTS:
            rows=doc.get("results",{}).get(symbol,{}).get(variant,{})
            events=rows.get("newWatchAtThisClose",[])
            event=next((e for e in events if isinstance(e,dict) and e.get("knownUTC")==watch and e.get("side")==raw.get("side")),None)
            if event is not None:
                variant_events[variant]=event
        event=variant_events.get(record["variant"])
        if event is None and variant_events:
            event=next(iter(variant_events.values()))
        return {
            "status":"VERIFIED_POINT_IN_TIME" if event else "PARTIAL_MARKET_CONTEXT_ONLY",
            "watchKnownUTC":watch,"directionVotes":labels,"trendAgreementScore":score,
            "watchEvent":event,"variantWatchEvents":variant_events,
            "snapshotPath":path.as_posix(),"snapshotSha256":hashlib.sha256(payload).hexdigest(),
        }
    except (OSError,ValueError,TypeError,KeyError,OverflowError):
        return {"status":"UNAVAILABLE","reason":"watch-time snapshot absent or invalid"}


def review(history_root, inventory_path, dest):
    inv=json.loads(Path(inventory_path).read_text(encoding="utf-8"))
    if inv.get("mode")!="IMMUTABLE_PAPER_EXIT_INVENTORY":
        raise ValueError("unexpected paper exit inventory schema")
    if inv.get("sourceRevision") in (None,"UNAVAILABLE"):
        raise ValueError("inventory source revision is not immutable")
    grouped=defaultdict(list)
    for item in inv.get("records",[]):
        raw=item.get("rawExitRecord",{})
        key=(item.get("asset"),raw.get("watchKnownUTC"),raw.get("retestKnownUTC"),
             raw.get("entryOpenUTC"),raw.get("side"))
        grouped[key].append(item)
    outcomes=[]
    conflicts=[]
    for key,items in sorted(grouped.items(),key=lambda kv:(kv[0][1] or 0,kv[0][0] or "")):
        outcomes_seen={(x["rawExitRecord"].get("realizedR"),x["rawExitRecord"].get("netRIllustrative"),
                        x["rawExitRecord"].get("exitReason")) for x in items}
        if len(outcomes_seen)!=1:
            conflicts.append({"tradeKey":list(key),"variants":[x["variant"] for x in items]})
            continue
        exemplar=items[0]
        raw=exemplar["rawExitRecord"]
        watch=raw.get("watchKnownUTC"); retest=raw.get("retestKnownUTC")
        entry=raw.get("entryOpenUTC"); closed=raw.get("exitKnownUTC")
        if not all(type(x) is int for x in (watch,retest,entry,closed)) or not watch<=retest<=entry<closed:
            conflicts.append({"tradeKey":list(key),"reason":"invalid watch/retest/entry/exit chronology"})
            continue
        features=_watch_features(history_root,exemplar)
        outcomes.append({
            "asset":exemplar["asset"],"side":raw.get("side"),
            "watchKnownUTC":raw.get("watchKnownUTC"),"retestKnownUTC":raw.get("retestKnownUTC"),
            "entryOpenUTC":raw.get("entryOpenUTC"),"exitKnownUTC":raw.get("exitKnownUTC"),
            "exitReason":raw.get("exitReason"),"realizedR":raw.get("realizedR"),
            "netRIllustrative":raw.get("netRIllustrative"),
            "feeSlippageAssumptionBpsPerSide":raw.get("feeSlippageAssumptionBpsPerSide"),
            "variants":sorted({x["variant"] for x in items}),
            "watchFeatures":features,
            "sourceExitSnapshots":sorted({x["snapshotPath"] for x in items}),
            "classification":"DEDUPLICATED_HYPOTHETICAL_PAPER_OUTCOME",
        })
    valid=[x for x in outcomes if type(x.get("netRIllustrative")) in (int,float) and math.isfinite(x["netRIllustrative"])]
    wins=sum(x["netRIllustrative"]>0 for x in valid)
    losses=sum(x["netRIllustrative"]<0 for x in valid)
    by_asset={}
    for asset in ASSETS:
        rows=[x for x in valid if x["asset"]==asset]
        by_asset[asset]={"uniqueOutcomes":len(rows),
            "positiveIllustrativeR":sum(x["netRIllustrative"]>0 for x in rows),
            "negativeIllustrativeR":sum(x["netRIllustrative"]<0 for x in rows),
            "sumIllustrativeR":sum(x["netRIllustrative"] for x in rows)}
    result={
        "schemaVersion":1,"mode":"EXPLORATORY_PAPER_OUTCOME_LEARNING",
        "sourceRevision":inv["sourceRevision"],
        "rawVariantExitRecords":len(inv.get("records",[])),
        "uniqueHypotheticalOutcomes":len(valid),
        "positiveIllustrativeR":wins,"negativeIllustrativeR":losses,
        "sumIllustrativeR":sum(x["netRIllustrative"] for x in valid),
        "byAsset":by_asset,"outcomes":outcomes,"conflicts":conflicts,
        "learningStatus":"INSUFFICIENT_SAMPLE_FOR_PATTERN_CLAIMS" if len(valid)<30 else "READY_FOR_EXPLORATORY_RESEARCH",
        "minimumUniqueOutcomesForExploratoryResearch":30,
        "limitations":[
            "R outcomes are hypothetical paper reconstructions, not exchange fills.",
            "Repeated strategy variants are deduplicated by underlying watch/retest/entry identity.",
            "Watch-time features are read only from the verified watch snapshot; no post-entry features are used.",
            "Illustrative net R embeds an assumed fee/slippage allowance; funding and execution quality are not verified.",
            "No strategy changes or production recommendations are generated by this review."
        ],
        "productionChange":False,"livePermission":False,
    }
    Path(dest).write_text(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({"mode":result["mode"],"rawVariantExitRecords":result["rawVariantExitRecords"],
        "uniqueHypotheticalOutcomes":result["uniqueHypotheticalOutcomes"],
        "learningStatus":result["learningStatus"],"conflicts":len(conflicts),
        "productionChange":False}))
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--history",type=Path,required=True)
    p.add_argument("--inventory",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    review(args.history,args.inventory,args.out)
