"""Read-only research dashboard from genuinely recorded paper observation files."""
import argparse
import json
import math
import re
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path
from statistics import correlation, fmean

from shadow import ASSETS, PERIODS, FIELDS, epoch, candle

VARIANTS = ("V4_baseline", "V7_signal_filter", "V7_signal_plus_retest")
HOUR = 3600
WINDOW = 168


def validated(doc, asset, t):
    symbol = asset+"USDT_PERP.A"
    if (doc["status"] != "VERIFIED_PAPER_OBSERVATION" or
        epoch(doc["targetClosed1HUTC"]) != t or
        not t+600 <= epoch(doc["observedAtUTC"]) < t+HOUR or
        doc["brokerOrders"] is not False or doc["productionSystemModified"] is not False):
        raise ValueError("invalid paper observation")
    if asset == "ETH":
        if (doc["symbol"] != symbol or doc["paperForwardObservation"] is not True or
            any(doc["crossTimeframeOHLCVVerifiedLast5"][key] != 5
                for key in ("1H_matches_4H", "1H_matches_daily"))):
            raise ValueError("missing ETH reconciliation")
        hashes, keys = doc["sourceSHA256"], tuple(PERIODS)
    else:
        hashes, keys = doc["inputSHA256"], ("main", *PERIODS)
    if not all(re.fullmatch("[0-9a-f]{64}", hashes[k]) for k in keys):
        raise ValueError("missing source hashes")
    ctx = doc["marketContext"][symbol]
    frames = ctx["timeframes"]
    observed = {}
    for tf,(label,sec) in PERIODS.items():
        row = frames[tf]
        if epoch(row["closeTimeUTC"]) != t//sec*sec:
            raise ValueError("stale frame")
        observed[label] = candle(row["candle"])
    return {"frames": observed, "variants": doc["results"][symbol], "observedUTC": doc["observedAtUTC"]}


def read_window(root, target, hours=WINDOW):
    histories = {a:{} for a in ASSETS}
    for t in range(target-(hours-1)*HOUR, target+1, HOUR):
        name = datetime.fromtimestamp(t,timezone.utc).strftime("%Y-%m-%dT%H-00Z.json")
        for dirname,assets in (("snapshots",("BTC","SOL")),("eth/snapshots",("ETH",))):
            try:
                doc = json.loads((root/"forward"/dirname/name).read_text())
            except (OSError,ValueError):
                continue
            for a in assets:
                try:
                    histories[a][t] = validated(doc,a,t)
                except (LookupError,TypeError,ValueError,AttributeError,OverflowError):
                    continue
    return histories


def correlate(histories, target, window):
    result = {}
    for a,b in combinations(ASSETS,2):
        xs,ys=[],[]
        for t in range(target-(window-2)*HOUR,target+1,HOUR):
            if all(s in histories[x] for x in (a,b) for s in (t-HOUR,t)):
                for x,out in ((a,xs),(b,ys)):
                    c = histories[x]
                    out.append(math.log(c[t]["frames"]["1H"]["close"])-math.log(c[t-HOUR]["frames"]["1H"]["close"]))
        value=None
        if len(xs)>=24:
            try:
                v=correlation(xs,ys)
                value=v if math.isfinite(v) else None
            except (ValueError,ArithmeticError):
                pass
        result[a+"-"+b] = dict(pearson=value, pairedReturns=len(xs), possibleReturns=window-1,
                               minPairs=24, status="AVAILABLE" if value is not None else "INSUFFICIENT_OR_CONSTANT")
    return result


def metrics(history, target, window):
    result={}
    for v in VARIANTS:
        trades, conflicts, malformed, hours = {},set(),0,0
        for t,obs in sorted(history.items()):
            row = obs["variants"].get(v)
            if not isinstance(row,dict) or not isinstance(row.get("paperTradeExitsObservedAtThisClose"),list):
                continue
            hours+=1
            for e in row["paperTradeExitsObservedAtThisClose"]:
                try:
                    entry,exit_,watch,retest=(epoch(e[k]) for k in
                       ("entryOpenUTC","exitKnownUTC","watchKnownUTC","retestKnownUTC"))
                    r=e["netRIllustrative"]
                    side=e["side"]
                    if (exit_!=t or not watch<=retest<=entry<exit_ or
                        side not in ("bullish","bearish","long","short") or type(r) not in (int,float)
                        or not math.isfinite(r) or e["feeSlippageAssumptionBpsPerSide"]!=9):
                        raise ValueError("invalid exit")
                    key=(watch,retest,entry,side)
                    if key in trades and trades[key]!=(exit_,r):
                        conflicts.add(key)
                    elif key not in trades:
                        trades[key]=(exit_,r)
                except (LookupError,TypeError,ValueError,AttributeError):
                    malformed+=1
        vals=[r for k,(_,r) in sorted(trades.items(),key=lambda item:item[1][0]) if k not in conflicts]
        complete=hours==window and not malformed and not conflicts
        result[v]=dict(observedHours=hours,expectedHours=window,completeCoverage=complete,
                      status="COMPLETE" if complete else "PARTIAL",
                      observedExitCount=len(vals),winRate=(sum(r>0 for r in vals)/len(vals)) if vals else None,
                      netIllustrativeR=sum(vals) if vals else None, meanIllustrativeR=fmean(vals) if vals else None,
                      profitFactor=(sum(r for r in vals if r>0)/-sum(r for r in vals if r<0)) if any(r<0 for r in vals) else None,
                      conflicts=len(conflicts),malformed=malformed,assumedBpsPerSide=9)
    return result


def signal_audit(history, asset_doc, target):
    obs=history.get(target)
    if asset_doc.get("status")!="READY" or obs is None:
        return {"status":"UNAVAILABLE","reason":"missing same-hour verified data or paper observation"}
    for label,values in obs["frames"].items():
        live=asset_doc["frames"][label]["OHLCV"]
        if any(not math.isclose(values[k],live[k],rel_tol=0,abs_tol=1e-6 if k=="volume" else 0) for k in FIELDS):
            return {"status":"SOURCE_DIVERGENCE","timeframe":label}
    events={}
    for v in VARIANTS:
        row=obs["variants"].get(v)
        if not isinstance(row,dict):
            continue
        events[v]={
            "newWatches":[x for x in row.get("newWatchAtThisClose",[]) if isinstance(x,dict) and x.get("knownUTC")==target],
            "existingPaperState":row.get("currentPaperState"),
        }
    return {"status":"VERIFIED_PAPER_CONTEXT_ONLY","variants":events,"observationUTC":obs["observedUTC"]}


def integrate(root, dest, revision, hours=WINDOW):
    health=json.loads((dest/"health.json").read_text())
    t=health["targetUTC"]
    history=read_window(root,t,hours)
    asset_docs={a:json.loads((dest/(a+".json")).read_text()) for a in ASSETS}
    corr={"method":"Pearson on matched consecutive 1H log returns; no gap fills",
          "windowHours":hours,"pairs":correlate(history,t,hours)}
    audit={a:signal_audit(history[a],asset_docs[a],t) for a in ASSETS}
    perf={"mode":"RECORDED_PAPER_EXIT_AUDIT_NOT_NEW_BACKTEST_OR_REAL_FILLS",
          "windowHours":hours, "assets":{a:metrics(history[a],t,hours) for a in ASSETS}}
    summary={"mode":"RESEARCH_ONLY","targetUTC":t,"paperSourceCommit":revision,
             "health":health["health"],"correlation":corr,"signalAudit":audit,
             "backtestAudit":perf,"notificationRoute":{"status":"EXISTING_LIVE_TASKS_UNCHANGED","sendsNotifications":False}}
    for name,data in (("correlation",corr),("signal_audit",audit),("backtest_audit",perf),("research_summary",summary)):
        (dest/(name+".json")).write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"targetUTC":t,"correlation":corr["pairs"],"signalAudit":{a:audit[a]["status"] for a in ASSETS},
                      "observedHours":{a:len(history[a]) for a in ASSETS},"paperSourceCommit":revision}))
    return summary


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--history",type=Path,required=True)
    p.add_argument("--dest",type=Path,required=True)
    p.add_argument("--revision",required=True)
    args=p.parse_args()
    integrate(args.history,args.dest,args.revision)
