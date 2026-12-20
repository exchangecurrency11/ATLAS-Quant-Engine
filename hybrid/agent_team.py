"""Phase 1: deterministic read-only health, repair and audit roles.

All decisions are research-only. No LLM, no orders, no alerts, no repo writes.
"""
import argparse
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

from shadow import ASSETS, PERIODS, FIELDS, candle, epoch
from integrate import validated, signal_audit

HOUR=3600
DAY=86400
SHA=re.compile("[0-9a-f]{64}")
VOLUME_DIAG=re.compile(
    r"(?P<seconds>\d+) v openUTC=(?P<day>\S+) from1H=(?P<h>\S+) reported=(?P<d>\S+) absDiff=(?P<diff>\S+) limit=(?P<limit>\S+)")


def load(path):
    try:
        value=json.loads(path.read_text())
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError,TypeError):
        return {}


def snapshot(root,a,t):
    name=datetime.fromtimestamp(t,timezone.utc).strftime("%Y-%m-%dT%H-00Z.json")
    folder="forward/eth/snapshots" if a=="ETH" else "forward/snapshots"
    return load(root/folder/name)


def valid_observation(doc,a,t):
    try:
        return validated(doc,a,t)
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError):
        return None


def health_agent(health, assets, docs,t):
    rows={}
    for a in ASSETS:
        obs=valid_observation(docs[a],a,t)
        reported=health.get("health",{}).get(a,"MISSING")
        result=signal_audit({t:obs} if obs else {},assets[a],t)
        rows[a]=dict(dataStatus=reported,paperStatus=result["status"],
                     status="READY" if reported=="READY" and result["status"]=="VERIFIED_PAPER_CONTEXT_ONLY" else "HOLD",
                     observedUTC=docs[a].get("observedAtUTC"),
                     sourceError=docs[a].get("rejectionReason"),
                     primaryFailure=docs[a].get("primaryFailure"),
                     referenceStatus="MISSING" if health.get("v9OhlcvDifferences",{}).get(a) is None else
                     ("MATCH" if all(not x for x in health["v9OhlcvDifferences"][a].values()) else "DIFFERENT"))
    return rows


def parse_volume(reason):
    m=VOLUME_DIAG.search(reason or "")
    if not m:
        return None
    try:
        vals={k:float(m[k]) for k in ("h","d","diff","limit")}
        if not all(math.isfinite(v) and v>=0 for v in vals.values()):
            return None
        return dict(intervalSeconds=int(m["seconds"]),openUTC=m["day"],
                    sum1H=vals["h"],reportedVolume=vals["d"],
                    absoluteDifference=abs(vals["h"]-vals["d"]),reportedDifference=vals["diff"],
                    tolerance=vals["limit"])
    except ValueError:
        return None


def repair_agent(health,docs):
    rows={}
    for a in ASSETS:
        d=docs[a]
        issue=d.get("primaryFailure") or d.get("rejectionReason")
        if health[a]["status"]!="READY":
            status="RETRY_REQUIRED"
        elif issue:
            status="FALLBACK_USED_REVIEW"
        else:
            status="NO_KNOWN_REPAIR_NEEDED"
        evidence=d.get("historicalEvidence") or {}
        differences=evidence.get("discrepancies",[])
        rows[a]=dict(status=status,issue=issue,backupIssue=d.get("restFailure"),
                     volumeDiagnostic=parse_volume(issue),
                     archiveDay=evidence.get("dateUTC"),discrepancyCount=len(differences) if isinstance(differences,list) else None,
                     suggestedAction=("Obtain matching closed candles; do not synthesize or lower tolerance" if status=="RETRY_REQUIRED"
                                      else "Review recorded fallback proof and retest any proposed source changes" if issue else "Continue scheduled observation"),
                     automaticCodeChanges=False)
    return rows


def audit_archive(doc,target):
    """Check archived proof metadata and independently aggregate embedded 1H rows.
    The actual ZIP bytes are not downloaded here; archive checksum attestations
    are distinguished from independent proof checks."""
    e=doc.get("historicalEvidence")
    if not isinstance(e,dict):
        return {"status":"NOT_APPLICABLE"}
    try:
        day=e["dateUTC"]
        start=int(epoch(day+"T00:00:00Z"))
        if not start+DAY<target:
            raise ValueError("archive day not historical")
        for key,interval,step in (("1minute","1m",60),("1hour","1h",HOUR),("4hour","4h",4*HOUR),("daily","1d",DAY)):
            m=e["archive"][key]
            expected=f"https://data.binance.vision/data/futures/um/daily/klines/ETHUSDT/{interval}/ETHUSDT-{interval}-{day}.zip"
            if (m["url"]!=expected or not SHA.fullmatch(m["zipSha256"]) or
                m["bars"]!=DAY//step or m["missingInsidePackage"]!=0 or m["gaps"]!=[] or
                epoch(m["firstUTC"])!=start or epoch(m["lastCloseUTC"])!=start+DAY):
                raise ValueError("invalid archive metadata "+key)
        if any(not SHA.fullmatch(e["originalSHA256"][tf]) for tf in PERIODS):
            raise ValueError("missing original source digest")
        bars=e["official1H"]
        if [b["t"] for b in bars]!=list(range(start,start+DAY,HOUR)):
            raise ValueError("archive hours incomplete")
        rows=[candle(dict(zip(FIELDS,(b[k] for k in "ohlcv")))) for b in bars]
        volume=math.fsum(b["volume"] for b in rows)
        # Each logged difference is a primary-versus-official comparison. Check
        # embedded official 1H values against all corresponding entries.
        deltas=e["discrepancies"]
        if not isinstance(deltas,list) or not deltas:
            raise ValueError("no provider discrepancies logged")
        checked=0
        for tf,stamp,k,old,new in deltas:
            v=float(old); w=float(new)
            if not (math.isfinite(v) and math.isfinite(w) and k in "ohlcv" and len(k)==1 and tf in PERIODS):
                raise ValueError("invalid discrepancy")
            if tf=="1hour":
                i=(int(epoch(stamp))-start)//HOUR
                if not 0<=i<24 or epoch(stamp)!=start+i*HOUR or not math.isclose(w,rows[i][FIELDS["ohlcv".index(k)]],rel_tol=0,abs_tol=1e-6):
                    raise ValueError("logged 1H replacement not in archive evidence")
                checked+=1
        if not checked:
            raise ValueError("no embedded discrepancy verified")
        return dict(status="RECORDED_PROOF_CONSISTENT",dayUTC=day,checked1HDiscrepancies=checked,officialDailyVolume=volume,
                    officialOHLC={"open":rows[0]["open"],"high":max(b["high"] for b in rows),"low":min(b["low"] for b in rows),"close":rows[-1]["close"]},
                    archiveBytesReverified=False)
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError,IndexError) as exc:
        return {"status":"PROOF_INCONSISTENT","reason":str(exc)[:160],"archiveBytesReverified":False}


def audit_agent(health,docs,t,assets=None):
    result={}
    for a in ASSETS:
        acceptable=health[a]["status"]=="READY" and health[a]["referenceStatus"]!="DIFFERENT"
        independent="NOT_RUN"
        if assets is not None:
            try:
                doc=docs[a]
                require_ready=doc["status"]=="VERIFIED_PAPER_OBSERVATION" and epoch(doc["targetClosed1HUTC"])==t
                if not require_ready or assets[a]["status"]!="READY" or epoch(assets[a]["targetUTC"])!=t:
                    raise ValueError("observation not current")
                for tf,(label,step) in PERIODS.items():
                    v=doc["marketContext"][a+"USDT_PERP.A"]["timeframes"][tf]
                    h=assets[a]["frames"][label]
                    if epoch(v["closeTimeUTC"])!=epoch(h["closeUTC"]) or epoch(h["closeUTC"])!=t//step*step:
                        raise ValueError("timeframe mismatch")
                    first,second=candle(v["candle"]),candle(h["OHLCV"])
                    for k in FIELDS:
                        if abs(first[k]-second[k])>(1e-6 if k=="volume" else 0):
                            raise ValueError("independent OHLCV discrepancy "+label+" "+k)
                independent="MATCH"
            except (ValueError,KeyError,TypeError,AttributeError,OverflowError):
                independent="FAILED"
                acceptable=False
        proof=audit_archive(docs[a],t) if a=="ETH" else {"status":"NOT_APPLICABLE"}
        if a=="ETH" and str(docs[a].get("dataSource","")).endswith("verified historical Binance USD-M day") and proof["status"]=="NOT_APPLICABLE":
            proof={"status":"PROOF_INCONSISTENT","reason":"missing archive proof"}
        if proof["status"]=="PROOF_INCONSISTENT":
            acceptable=False
        result[a]=dict(status="PASS_RESEARCH_ONLY" if acceptable else "VETO",
                       sourceProof=proof,referenceCheck=health[a]["referenceStatus"],independentFrameCheck=independent,
                       livePermission=False)
    return result


def incident_memory(root,t,hours=48):
    issues={}
    coverage={a:0 for a in ASSETS}
    for at in range(t-(hours-1)*HOUR,t+1,HOUR):
        for a in ASSETS:
            d=snapshot(root,a,at)
            obs=valid_observation(d,a,at)
            if obs:
                coverage[a]+=1
            reason=d.get("primaryFailure") or d.get("rejectionReason") or (None if obs else "MISSING_OR_UNVERIFIED")
            if not reason:
                continue
            key=hashlib.sha256((a+"|"+reason).encode()).hexdigest()[:16]
            item=issues.setdefault(key,dict(asset=a,reason=reason,firstUTC=at,lastUTC=at,observations=0,
                                            verifiedFallbackObservations=0,unverifiedObservations=0))
            item["lastUTC"]=at
            item["observations"]+=1
            item["verifiedFallbackObservations"]+=int(bool(obs))
            item["unverifiedObservations"]+=int(not obs)
    return dict(mode="ROLLING_MEMORY_FROM_IMMUTABLE_PAPER_SNAPSHOTS",windowHours=hours,verifiedHours=coverage,incidents=list(issues.values()))


def supervisor(root,dest,revision):
    summary=load(dest/"health.json")
    t=summary["targetUTC"]
    assets={a:load(dest/(a+".json")) for a in ASSETS}
    docs={a:snapshot(root,a,t) for a in ASSETS}
    health=health_agent(summary,assets,docs,t)
    repair=repair_agent(health,docs)
    audit=audit_agent(health,docs,t,assets)
    memory=incident_memory(root,t)
    decision={a:"RESEARCH_READY" if audit[a]["status"]=="PASS_RESEARCH_ONLY" else "HOLD_UNVERIFIED" for a in ASSETS}
    report=dict(mode="DETERMINISTIC_RESEARCH_ONLY",targetUTC=t,sourceCommit=revision,healthAgent=health,
                repairAgent=repair,auditAgent=audit,supervisor=decision,
                productionChanged=False,sendsAlerts=False,executesOrders=False,aiApiUsed=False)
    for name,value in (("agent_decisions",report),("incident_memory",memory)):
        (dest/(name+".json")).write_text(json.dumps(value,indent=2,allow_nan=False)+"\n")
    print(json.dumps(dict(targetUTC=t,mode=report["mode"],supervisor=decision,
                          repair={a:repair[a]["status"] for a in ASSETS},audit={a:audit[a]["status"] for a in ASSETS},
                          ethVolume=repair["ETH"]["volumeDiagnostic"],ethArchiveAudit=audit["ETH"]["sourceProof"],
                          incidentCount=len(memory["incidents"]))))
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--history",type=Path,required=True)
    p.add_argument("--dest",type=Path,required=True)
    p.add_argument("--revision",required=True)
    args=p.parse_args()
    supervisor(args.history,args.dest,args.revision)
