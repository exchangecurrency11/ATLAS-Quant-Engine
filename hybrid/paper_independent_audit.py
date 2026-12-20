"""Independent, fail-closed audit of hypothetical paper outcomes.

Re-opens immutable archive snapshots, checks provenance and event chronology,
replays every 1H OHLC candle with the original stop-first/partial-TP rules,
and recomputes the stated illustrative transaction-cost arithmetic.

This does NOT establish exchange fills, funding, executable liquidity, or
realized P&L. Missing candles from both the snapshot archive and checksum-verified Binance source make an outcome ineligible for learning.
"""
import argparse
import calendar
import hashlib
import json
import math
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from paper_exit_inventory import epoch, _valid_snapshot, VARIANTS, ASSETS

HASH=re.compile(r"^[0-9a-f]{40}$")
TOL=1e-8
MAX_HOLD_BARS=24
_BINANCE_CACHE={}


def _finite(value):
    return type(value) in (int,float) and math.isfinite(value)


def _snapshot_file(root, asset, close_ts):
    name=datetime.fromtimestamp(close_ts,timezone.utc).strftime("%Y-%m-%dT%H-00Z.json")
    folder="eth/snapshots" if asset=="ETH" else "snapshots"
    return Path(root)/"forward"/folder/name


def _load_snapshot(root, asset, close_ts):
    path=_snapshot_file(root,asset,close_ts)
    raw=path.read_bytes()
    doc=json.loads(raw)
    ok,reason=_valid_snapshot(doc,asset)
    if not ok:
        raise ValueError("snapshot rejected: "+str(reason))
    if epoch(doc.get("targetClosed1HUTC"))!=close_ts:
        raise ValueError("snapshot target timestamp mismatch")
    symbol=asset+"USDT_PERP.A"
    context=doc.get("marketContext",{}).get(symbol,{})
    tf=context.get("timeframes",{}).get("1hour",{})
    candle=tf.get("candle")
    if not isinstance(candle,dict):
        raise ValueError("1H candle missing for asset")
    close_time=epoch(tf.get("closeTimeUTC"))
    if close_time!=close_ts:
        raise ValueError("1H candle close timestamp mismatch")
    o,h,l,c=(candle.get(k) for k in ("open","high","low","close"))
    if not all(_finite(x) and x>0 for x in (o,h,l,c)) or h<max(o,c,l) or l>min(o,c,h):
        raise ValueError("invalid OHLC geometry")
    return doc,candle,hashlib.sha256(raw).hexdigest(),path.relative_to(Path(root)).as_posix()


def _official_binance_bar(history_dir, asset, close_ts):
    if asset not in ("BTC","SOL"):
        raise ValueError("official fallback archive supports BTC/SOL only")
    folder=Path(history_dir)
    cache_key=str(folder.resolve())
    if cache_key not in _BINANCE_CACHE:
        manifest=json.loads((folder/"source_manifest.json").read_text(encoding="utf-8"))
        if manifest.get("source")!="Binance official data.binance.vision FUTURES/UM monthly 1h klines":
            raise ValueError("official Binance source manifest mismatch")
        packed=json.loads((folder/"history_1hour.json").read_text(encoding="utf-8"))
        data={}
        for item in packed:
            symbol=item.get("symbol")
            bars=item.get("history")
            if symbol not in ("BTCUSDT_PERP.A","SOLUSDT_PERP.A") or not isinstance(bars,list):
                raise ValueError("official Binance history schema mismatch")
            mapping={row.get("t"):row for row in bars if isinstance(row,dict)}
            if len(mapping)!=len(bars):
                raise ValueError("official Binance history has duplicate or malformed timestamps")
            data[symbol]=mapping
        _BINANCE_CACHE[cache_key]=(manifest,data)
    manifest,data=_BINANCE_CACHE[cache_key]
    open_ts=close_ts-3600
    month=datetime.fromtimestamp(open_ts,timezone.utc).strftime("%Y-%m")
    exchange_symbol=asset+"USDT"
    proofs=[x for x in manifest.get("inputFiles",[])
            if x.get("symbol")==exchange_symbol and x.get("month")==month]
    if len(proofs)!=1:
        raise ValueError("official Binance monthly checksum proof missing")
    proof=proofs[0]
    digest=proof.get("sha256")
    if not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest):
        raise ValueError("official Binance monthly SHA256 proof invalid")
    expected_bars=calendar.monthrange(int(month[:4]),int(month[5:]))[1]*24
    if proof.get("bars")!=expected_bars:
        raise ValueError("official Binance month is not complete")
    expected_url=f"https://data.binance.vision/data/futures/um/monthly/klines/{exchange_symbol}/1h/{exchange_symbol}-1h-{month}.zip"
    if proof.get("url")!=expected_url:
        raise ValueError("official Binance archive URL does not match symbol/month")
    if type(manifest.get("checksumsVerified")) is not int or manifest["checksumsVerified"]<1:
        raise ValueError("official Binance checksum verification count missing")
    row=data.get(asset+"USDT_PERP.A",{}).get(open_ts)
    if not isinstance(row,dict):
        raise ValueError("official Binance candle missing at required hour")
    o,h,l,cl=(row.get(k) for k in ("o","h","l","c"))
    if not all(_finite(x) and x>0 for x in (o,h,l,cl)) or h<max(o,cl,l) or l>min(o,cl,h):
        raise ValueError("official Binance OHLC geometry invalid")
    history_sha=hashlib.sha256((folder/"history_1hour.json").read_bytes()).hexdigest()
    return {"open":o,"high":h,"low":l,"close":cl,"volume":row.get("v")},{
        "source":"BINANCE_OFFICIAL_MONTHLY_1H_KLINE_SHA256_VERIFIED",
        "symbol":exchange_symbol,"month":month,"monthlyZipSha256":digest,
        "historyFileSha256":history_sha,"archiveUrl":proof.get("url"),
        "openTimeUTC":open_ts,"closeTimeUTC":close_ts,
    }


def _load_replay_candle(root, asset, close_ts, binance_history=None):
    try:
        _,candle,sha,path=_load_snapshot(root,asset,close_ts)
        return candle,{"source":"IMMUTABLE_PAPER_SNAPSHOT","snapshotPath":path,"snapshotSha256":sha}
    except FileNotFoundError:
        if binance_history is None:
            raise
        candle,proof=_official_binance_bar(binance_history,asset,close_ts)
        return candle,proof


def _find_exit_record(doc, asset, variant, raw_exit):
    symbol=asset+"USDT_PERP.A"
    rows=doc.get("results",{}).get(symbol,{}).get(variant,{})
    exits=rows.get("paperTradeExitsObservedAtThisClose",[])
    if not isinstance(exits,list):
        raise ValueError("exit list malformed")
    matches=[x for x in exits if isinstance(x,dict) and x==raw_exit]
    if len(matches)!=1:
        raise ValueError("raw exit record not uniquely present in immutable exit snapshot")
    return True


def _watch_features(root, asset, variant, raw):
    watch=raw.get("watchKnownUTC")
    if type(watch) is not int:
        raise ValueError("watch timestamp missing")
    doc,_,sha,path=_load_snapshot(root,asset,watch)
    symbol=asset+"USDT_PERP.A"
    rows=doc.get("results",{}).get(symbol,{}).get(variant,{})
    events=rows.get("newWatchAtThisClose",[])
    matches=[e for e in events if isinstance(e,dict)
             and e.get("knownUTC")==watch and e.get("side")==raw.get("side")]
    if len(matches)!=1:
        raise ValueError("exact strategy-variant watch event not uniquely present")
    event=matches[0]
    context=doc.get("marketContext",{}).get(symbol,{})
    frames=context.get("timeframes",{})
    labels={}
    for frame in ("1hour","4hour","daily"):
        label=frames.get(frame,{}).get("directionVotes",{}).get("label")
        if label not in ("bullish","bearish","mixed"):
            raise ValueError("watch-time timeframe vote missing")
        labels[frame]=label
    desired=raw["side"]
    features={
        "status":"VERIFIED_POINT_IN_TIME",
        "watchKnownUTC":watch,
        "directionVotes":labels,
        "trendAgreementScore":sum(labels[x]==desired for x in labels),
        "RSI14":event.get("RSI14"),
        "volumeChangePct":event.get("volumeChangePct"),
        "breakATR":event.get("v7Quality",{}).get("features",{}).get("breakATR"),
        "relativeVolume20":event.get("v7Quality",{}).get("features",{}).get("relativeVolume20"),
        "ema20ExtensionATR":event.get("v7Quality",{}).get("features",{}).get("ema20ExtensionATR"),
        "event":event,
        "snapshotPath":path,
        "snapshotSha256":sha,
    }
    for k in ("RSI14","volumeChangePct"):
        if not _finite(features[k]):
            raise ValueError("watch feature missing: "+k)
    return features


def _verify_retest(root, asset, variant, raw):
    watch=raw["watchKnownUTC"]
    retest=raw["retestKnownUTC"]
    if not 3600<=retest-watch<=6*3600 or (retest-watch)%3600:
        raise ValueError("retest is outside the 1-6 closed-hour watch window")
    watch_doc,watch_bar,watch_sha,watch_path=_load_snapshot(root,asset,watch)
    retest_doc,retest_bar,retest_sha,retest_path=_load_snapshot(root,asset,retest)
    prev_doc,prev_bar,prev_sha,prev_path=_load_snapshot(root,asset,retest-3600)
    symbol=asset+"USDT_PERP.A"
    watch_events=watch_doc.get("results",{}).get(symbol,{}).get(variant,{}).get("newWatchAtThisClose",[])
    events=[e for e in watch_events if isinstance(e,dict)
            and e.get("knownUTC")==watch and e.get("side")==raw["side"]]
    if len(events)!=1:
        raise ValueError("exact variant BOS watch event missing at watch close")
    event=events[0]
    level=event.get("BOSLevel")
    if not _finite(level):
        raise ValueError("BOS level missing from exact variant watch event")
    higher=event.get("higherTimeframes")
    if not isinstance(higher,list) or higher!=[raw["side"],raw["side"]]:
        raise ValueError("watch event higher-timeframe alignment does not match strategy rule")
    o,h,l,close=(retest_bar[k] for k in ("open","high","low","close"))
    prev_close=prev_bar["close"]
    touched=l<=level<=h
    if raw["side"]=="bearish":
        confirmed=touched and close<level and close<o and close<prev_close
    else:
        confirmed=touched and close>level and close>o and close>prev_close
    if not confirmed:
        raise ValueError("retest candle fails independent touch/rejection/previous-close rule")
    retest_context=retest_doc.get("marketContext",{}).get(symbol,{})
    atr=retest_context.get("atr14_1H")
    if not _finite(atr) or atr<=0:
        raise ValueError("retest-time ATR14 missing")
    expected_stop=(max(watch_bar["high"],h)+.1*atr if raw["side"]=="bearish"
                   else min(watch_bar["low"],l)-.1*atr)
    if not math.isclose(expected_stop,raw.get("stop",float("nan")),rel_tol=1e-8,abs_tol=1e-8):
        raise ValueError("recorded stop differs from independently reconstructed BOS/retest stop")
    return {
        "BOSLevel":level,"retestATR14":atr,"retestCandle":retest_bar,
        "previousCandle":prev_bar,"reconstructedStop":expected_stop,
        "watchSnapshotSha256":watch_sha,"retestSnapshotSha256":retest_sha,
        "previousSnapshotSha256":prev_sha,
        "watchSnapshotPath":watch_path,"retestSnapshotPath":retest_path,
        "previousSnapshotPath":prev_path,
    }


def _geometry(raw):
    side=raw.get("side")
    if side not in ("bullish","bearish"):
        raise ValueError("invalid trade side")
    entry,stop,risk=(raw.get("entry"),raw.get("stop"),raw.get("risk"))
    if not all(_finite(x) and x>0 for x in (entry,stop,risk)):
        raise ValueError("entry/stop/risk missing or invalid")
    expected_risk=abs(entry-stop)
    if not math.isclose(risk,expected_risk,rel_tol=1e-8,abs_tol=1e-10):
        raise ValueError("risk does not equal entry-stop distance")
    if not .001<=risk/entry<=.04:
        raise ValueError("entry risk percentage outside simulator rule")
    if (side=="bearish" and stop<=entry) or (side=="bullish" and stop>=entry):
        raise ValueError("stop on wrong side of entry")
    targets=raw.get("targets")
    direction=-1 if side=="bearish" else 1
    expected=[entry+direction*risk*n for n in (1,2,3)]
    if not isinstance(targets,list) or len(targets)!=3 or not all(
        _finite(x) and math.isclose(x,y,rel_tol=1e-8,abs_tol=1e-8)
        for x,y in zip(targets,expected)
    ):
        raise ValueError("1R/2R/3R target geometry mismatch")
    return entry,stop,risk,targets


def _replay_path(root, asset, raw, binance_history=None):
    entry_ts=raw["entryOpenUTC"]
    exit_ts=raw["exitKnownUTC"]
    side=raw["side"]
    entry,stop,risk,targets=_geometry(raw)
    if not all(type(raw.get(k)) is int for k in ("watchKnownUTC","retestKnownUTC","entryOpenUTC","exitKnownUTC")):
        raise ValueError("event timestamps must be integer UTC seconds")
    if not raw["watchKnownUTC"]<raw["retestKnownUTC"]==entry_ts<exit_ts:
        raise ValueError("watch/retest/next-open/exit chronology invalid")
    if (exit_ts-entry_ts)%3600:
        raise ValueError("exit not on 1H close boundary")
    target_count=0
    realized=0.0
    held=0
    expected_reason=None
    candles=[]
    for bar_start in range(entry_ts,exit_ts,3600):
        close_ts=bar_start+3600
        bar,proof=_load_replay_candle(root,asset,close_ts,binance_history)
        candles.append({"closeUTC":close_ts,"provenance":proof,"ohlc":bar})
        o,h,l,c=(bar[k] for k in ("open","high","low","close"))
        is_short=side=="bearish"
        hit_stop=h>=stop if is_short else l<=stop
        if hit_stop:
            realized-=(3-target_count)/3
            expected_reason="STOP_FIRST_OR_AFTER_TP"
            break
        while target_count<3:
            level=targets[target_count]
            hit_tp=l<=level if is_short else h>=level
            if not hit_tp:
                break
            target_count+=1
            realized+=target_count/3
        if target_count==3:
            expected_reason="TP3_COMPLETE"
            break
        held+=1
        if held>=MAX_HOLD_BARS:
            mark=(-1 if is_short else 1)*(c-entry)/risk
            realized+=mark*(3-target_count)/3
            expected_reason="TIME_EXIT_AT_CLOSE"
            break
    if expected_reason is None:
        raise ValueError("position did not close at the recorded exit timestamp")
    if entry_ts+len(candles)*3600!=exit_ts:
        raise ValueError("replayed exit close timestamp mismatch")
    if expected_reason!=raw.get("exitReason"):
        raise ValueError("exit reason differs from independent OHLC replay")
    if raw.get("targetCount")!=target_count:
        raise ValueError("target count differs from independent OHLC replay")
    if not _finite(raw.get("realizedR")) or not math.isclose(realized,raw["realizedR"],rel_tol=1e-8,abs_tol=1e-8):
        raise ValueError("gross realized R differs from independent OHLC replay")
    return {"replayedCandles":len(candles),"replayedExitReason":expected_reason,
            "replayedTargetCount":target_count,"replayedGrossR":realized,"candles":candles}


def _verify_net_r(raw):
    bps=raw.get("feeSlippageAssumptionBpsPerSide")
    if not _finite(bps) or bps<0:
        raise ValueError("assumed per-side cost missing or invalid")
    entry,_,risk,_=_geometry(raw)
    expected=raw["realizedR"]-2*(bps/10000)*entry/risk
    if not _finite(raw.get("netRIllustrative")) or not math.isclose(
        expected,raw["netRIllustrative"],rel_tol=1e-8,abs_tol=1e-8
    ):
        raise ValueError("illustrative net R does not reconcile to stated cost formula")
    return expected


def audit(history_root, inventory_path, dest, binance_history=None):
    root=Path(history_root)
    inv=json.loads(Path(inventory_path).read_text(encoding="utf-8"))
    revision=inv.get("sourceRevision")
    if inv.get("mode")!="IMMUTABLE_PAPER_EXIT_INVENTORY" or not isinstance(revision,str) or not HASH.fullmatch(revision):
        raise ValueError("inventory mode or immutable 40-char source revision invalid")
    verified=[]
    rejected=[]
    for item in inv.get("records",[]):
        asset=item.get("asset")
        variant=item.get("variant")
        raw=item.get("rawExitRecord")
        try:
            if asset not in ASSETS or variant not in VARIANTS or not isinstance(raw,dict):
                raise ValueError("asset/variant/raw exit schema invalid")
            exit_ts=epoch(raw.get("exitKnownUTC"))
            if exit_ts!=item.get("targetClosed1HUTC"):
                raise ValueError("inventory and raw exit timestamps disagree")
            if item.get("sourceRevision")!=revision:
                raise ValueError("mixed source revisions")
            exit_doc,_,exit_sha,exit_path=_load_snapshot(root,asset,exit_ts)
            if item.get("snapshotSha256")!=exit_sha or item.get("snapshotPath")!=exit_path:
                raise ValueError("exit snapshot hash/path mismatch")
            _find_exit_record(exit_doc,asset,variant,raw)
            watch=_watch_features(root,asset,variant,raw)
            setup=_verify_retest(root,asset,variant,raw)
            replay=_replay_path(root,asset,raw,binance_history)
            first_candle=replay["candles"][0]["ohlc"]
            if not math.isclose(first_candle["open"],raw["entry"],rel_tol=1e-8,abs_tol=1e-8):
                raise ValueError("recorded entry price differs from next 1H candle open")
            net=_verify_net_r(raw)
            verified.append({
                "asset":asset,"variant":variant,"side":raw["side"],
                "watchKnownUTC":raw["watchKnownUTC"],"retestKnownUTC":raw["retestKnownUTC"],
                "entryOpenUTC":raw["entryOpenUTC"],"exitKnownUTC":raw["exitKnownUTC"],
                "entry":raw["entry"],"stop":raw["stop"],"risk":raw["risk"],
                "targets":raw["targets"],"targetCount":raw["targetCount"],
                "exitReason":raw["exitReason"],"realizedR":raw["realizedR"],
                "feeSlippageAssumptionBpsPerSide":raw["feeSlippageAssumptionBpsPerSide"],
                "netRIllustrative":net,"watchFeatures":watch,"setupReplay":setup,
                "exitSnapshotPath":exit_path,"exitSnapshotSha256":exit_sha,
                "replay":replay,
                "validationStatus":"INDEPENDENTLY_REPLAYED_HYPOTHETICAL_OUTCOME",
                "learningEligible":True,
                "sourceRevision":revision,
            })
        except (OSError,ValueError,TypeError,KeyError,OverflowError) as exc:
            rejected.append({"asset":asset,"variant":variant,"reason":str(exc),
                             "snapshotPath":item.get("snapshotPath")})
    # Deduplicate exact copies; if one strategy/setup has conflicting outcomes,
    # remove every copy of that setup from learning (fail closed).
    grouped=defaultdict(list)
    for row in verified:
        key=(row["asset"],row["variant"],row["watchKnownUTC"],row["retestKnownUTC"],row["entryOpenUTC"],row["side"])
        grouped[key].append(row)
    unique={}
    for key,group in grouped.items():
        fingerprints={(x["exitKnownUTC"],x["exitReason"],x["targetCount"],x["realizedR"],x["netRIllustrative"]) for x in group}
        if len(fingerprints)>1:
            rejected.append({"asset":key[0],"variant":key[1],
                             "reason":"conflicting duplicate outcomes; all copies excluded"})
            continue
        unique[key]=group[0]
    verified=list(unique.values())
    by_variant={}
    for variant in VARIANTS:
        rows=[x for x in verified if x["variant"]==variant]
        by_variant[variant]={
            "independentlyReplayedOutcomes":len(rows),
            "byAsset":{asset:sum(x["asset"]==asset for x in rows) for asset in ASSETS},
            "positiveIllustrativeR":sum(x["netRIllustrative"]>0 for x in rows),
            "negativeIllustrativeR":sum(x["netRIllustrative"]<0 for x in rows),
        }
    result={
        "schemaVersion":1,"mode":"INDEPENDENT_PAPER_OUTCOME_AUDIT",
        "sourceRevision":revision,
        "inventoryRecords":len(inv.get("records",[])),
        "independentlyReplayedVariantOutcomes":len(verified),
        "rejectedRecords":len(rejected),"rejected":rejected,
        "byVariant":by_variant,"verifiedVariantOutcomes":verified,
        "validationRules":{
            "exitSnapshotHashAndRecord":"reopened and matched",
            "watchSnapshotAndExactVariantEvent":"reopened and matched",
            "entryStopRiskAndTargets":"independently recalculated",
            "hourlyOHLCPath":"every 1H candle from next-open entry to recorded exit replayed",
            "stopTargetCollision":"stop first, matching source simulator",
            "grossR":"replayed from OHLC path and partial target logic",
            "netR":"recomputed from declared per-side fee/slippage assumption",
            "missingHourlyCandle":"use checksum-verified Binance monthly 1H candle when available; otherwise reject; never interpolate",
            "variantIsolation":"each strategy variant validated separately",
        },
        "limitations":[
            "These are hypothetical paper outcomes, not exchange fills or realized P&L.",
            "Costs are the simulator's declared fee/slippage assumption; funding and actual execution remain unverified.",
            "A verified snapshot hash proves archive integrity, not the correctness of the upstream market-data provider.",
            "Only outcomes with complete hourly snapshot coverage and exact strategy-variant watch events enter learning.",
        ],
        "productionChange":False,"livePermission":False,
    }
    Path(dest).write_text(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({"mode":result["mode"],"inventoryRecords":result["inventoryRecords"],
        "independentlyReplayedVariantOutcomes":len(verified),"rejectedRecords":len(rejected),
        "byVariant":by_variant,"productionChange":False}))
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--history",type=Path,required=True)
    p.add_argument("--inventory",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--binance-history",type=Path,default=None)
    a=p.parse_args()
    audit(a.history,a.inventory,a.out,a.binance_history)
