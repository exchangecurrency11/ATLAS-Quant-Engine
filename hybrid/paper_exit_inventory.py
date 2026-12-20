"""Inventory validated hypothetical paper exits without mislabelling them as fills.

Scans immutable V7 paper-observation snapshots and retains raw exit evidence,
source hashes and provenance. It deliberately does not synthesize prices,
funding, fills or a Research Engine dataset.
"""
import argparse
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

VARIANTS=("V4_baseline","V7_signal_filter","V7_signal_plus_retest")
ASSETS=("BTC","ETH","SOL")
HASH=re.compile(r"^[0-9a-f]{64}$")


def epoch(value):
    if type(value) is int:
        return value
    if not isinstance(value,str):
        raise ValueError("timestamp must be ISO-8601 string")
    dt=datetime.fromisoformat(value.replace("Z","+00:00"))
    if dt.tzinfo is None:
        raise ValueError("timestamp must include timezone")
    return int(dt.timestamp())


def _valid_snapshot(doc, asset):
    if doc.get("status")!="VERIFIED_PAPER_OBSERVATION":
        return False,"status_not_verified"
    if doc.get("brokerOrders") is not False or doc.get("productionSystemModified") is not False:
        return False,"live_side_effect_flags_not_false"
    try:
        target=epoch(doc["targetClosed1HUTC"])
        observed=epoch(doc["observedAtUTC"])
    except (KeyError,TypeError,ValueError,OverflowError):
        return False,"invalid_observation_timestamps"
    if not target+600<=observed<target+3600:
        return False,"observation_outside_close_window"
    if asset=="ETH":
        hashes=doc.get("sourceSHA256")
        cross=doc.get("crossTimeframeOHLCVVerifiedLast5",{})
        if doc.get("paperForwardObservation") is not True:
            return False,"eth_paper_forward_flag_missing"
        if not isinstance(cross,dict) or cross.get("1H_matches_4H")!=5 or cross.get("1H_matches_daily")!=5:
            return False,"eth_cross_timeframe_reconciliation_missing"
        required=("1hour","4hour","daily")
    else:
        hashes=doc.get("inputSHA256")
        required=("main","1hour","4hour","daily")
    if not isinstance(hashes,dict) or any(not isinstance(hashes.get(k),str) or not HASH.fullmatch(hashes[k]) for k in required):
        return False,"source_hashes_missing"
    return True,None


def inventory(history_root, dest, revision):
    root=Path(history_root)
    files=[]
    for subdir in ("snapshots","eth/snapshots"):
        folder=root/"forward"/subdir
        if folder.exists():
            files.extend(sorted(folder.glob("*.json")))
    records=[]
    rejected={}
    snapshot_count=0
    for path in files:
        try:
            raw=path.read_bytes()
            doc=json.loads(raw)
            snapshot_count+=1
        except (OSError,ValueError,UnicodeDecodeError):
            rejected["unreadable_snapshot"]=rejected.get("unreadable_snapshot",0)+1
            continue
        is_eth="/eth/" in path.as_posix()
        asset="ETH" if is_eth else None
        targets=("ETH",) if is_eth else ("BTC","SOL")
        for current_asset in targets:
            ok,reason=_valid_snapshot(doc,current_asset)
            if not ok:
                rejected[reason]=rejected.get(reason,0)+1
                continue
            target=epoch(doc["targetClosed1HUTC"])
            results=doc.get("results",{})
            symbol=current_asset+"USDT_PERP.A"
            variants=results.get(symbol,{})
            for variant in VARIANTS:
                row=variants.get(variant,{})
                exits=row.get("paperTradeExitsObservedAtThisClose",[])
                if not isinstance(exits,list):
                    rejected["exit_list_malformed"]=rejected.get("exit_list_malformed",0)+1
                    continue
                for index,exit_record in enumerate(exits):
                    if not isinstance(exit_record,dict):
                        rejected["exit_record_malformed"]=rejected.get("exit_record_malformed",0)+1
                        continue
                    try:
                        known=epoch(exit_record.get("exitKnownUTC"))
                    except (TypeError,ValueError,OverflowError):
                        rejected["exit_timestamp_missing_or_invalid"]=rejected.get("exit_timestamp_missing_or_invalid",0)+1
                        continue
                    if known!=target:
                        rejected["exit_timestamp_does_not_match_snapshot"]=rejected.get("exit_timestamp_does_not_match_snapshot",0)+1
                        continue
                    net=exit_record.get("netRIllustrative")
                    if type(net) not in (int,float) or not math.isfinite(net):
                        rejected["net_r_illustrative_missing_or_invalid"]=rejected.get("net_r_illustrative_missing_or_invalid",0)+1
                        continue
                    records.append({
                        "asset":current_asset,"variant":variant,"targetClosed1HUTC":target,
                        "exitIndex":index,"side":exit_record.get("side"),
                        "netRIllustrative":net,"rawExitRecord":exit_record,
                        "snapshotPath":path.relative_to(root).as_posix(),
                        "snapshotSha256":hashlib.sha256(raw).hexdigest(),
                        "observedAtUTC":doc["observedAtUTC"],
                        "sourceRevision":revision,
                        "classification":"HYPOTHETICAL_PAPER_EXIT_NOT_EXECUTED_FILL",
                        "researchDatasetEligible":False,
                        "eligibilityReason":"No verified entry/exit execution prices and decomposed fee, slippage and funding evidence have been established by this inventory.",
                    })
    counts={a:{v:sum(x["asset"]==a and x["variant"]==v for x in records) for v in VARIANTS} for a in ASSETS}
    result={
        "schemaVersion":1,"mode":"IMMUTABLE_PAPER_EXIT_INVENTORY",
        "sourceRevision":revision,"snapshotsScanned":snapshot_count,
        "validatedHypotheticalExitCount":len(records),"countsByAssetAndVariant":counts,
        "records":records,"rejectedEvidenceCounts":rejected,
        "researchDatasetCreated":False,
        "limitations":[
            "Records are hypothetical paper observations, not broker fills.",
            "Illustrative R values are not substitutes for entry/exit prices or separately recorded costs.",
            "No funding, orderbook fill or execution quality is inferred.",
            "This inventory cannot be used as a validated Research Engine dataset until its missing fields are independently evidenced."
        ]
    }
    output=Path(dest)/"paper_exit_inventory.json"
    output.write_text(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({"mode":result["mode"],"snapshotsScanned":snapshot_count,
        "validatedHypotheticalExitCount":len(records),"countsByAssetAndVariant":counts,
        "researchDatasetCreated":False,"rejectedEvidenceCounts":rejected}))
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--history",type=Path,required=True)
    parser.add_argument("--dest",type=Path,required=True)
    parser.add_argument("--revision",required=True)
    args=parser.parse_args()
    inventory(args.history,args.dest,args.revision)
