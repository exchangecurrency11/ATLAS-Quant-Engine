"""Phase 5 research, event-replay backtest and walk-forward optimizer.

The engine accepts only an explicitly versioned, source-pinned closed-trade
research_dataset.json. Missing/weak evidence blocks evaluation; it never
fabricates trades or changes production strategies.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
from learning_engine import run as run_learning

ASSETS=("BTC","ETH","SOL")
SIDES=("LONG","SHORT")
REQUIRED=("asset","closedAtUTC","entryAtUTC","side","entryPrice","exitPrice",
          "trendAgreementScore","feeBps","slippageBps","fundingBps")


def load(path):
    try:
        d=json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d,dict) else {}
    except (OSError,ValueError,TypeError):
        return {}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def research_agent(dest):
    incidents=load(dest/"incident_memory.json")
    paper_exits=load(dest/"paper_exit_inventory.json")
    outcome_review=load(dest/"paper_outcome_review.json")
    independent=load(dest/"independent_audit.json")
    learning=load(dest/"learning_review.json")
    hypotheses=[]
    audit_ok=(independent.get("mode")=="INDEPENDENT_PAPER_OUTCOME_AUDIT"
              and learning.get("mode")=="VARIANT_ISOLATED_PAPER_LEARNING"
              and learning.get("sourceRevision")==independent.get("sourceRevision"))
    if audit_ok and learning.get("status")=="CANDIDATES_FOR_FUTURE_PAPER_TEST":
        for candidate in learning.get("candidateHypotheses",[]):
            if candidate.get("status")!="EXPLORATORY_CANDIDATE_NOT_A_STRATEGY_RULE":
                continue
            spec={
                "asset":"MULTI_ASSET" if candidate.get("variant") else "UNSPECIFIED",
                "variant":candidate.get("variant"),
                "hypothesis":f"{candidate.get('feature')} showed a repeated exploratory association with illustrative net R in chronological train and validation segments.",
                "feature":candidate.get("feature"),
                "evidence":{
                    "source":"independent_audit.json + learning_review.json",
                    "sourceRevision":independent.get("sourceRevision"),
                    "trainingSpearmanRho":candidate.get("trainingSpearmanRho"),
                    "validationSpearmanRho":candidate.get("validationSpearmanRho"),
                },
                "requiredNextStep":candidate.get("requiredNextStep"),
                "status":"CANDIDATE_UNTESTED",
                "productionChange":False,
            }
            canonical=json.dumps(spec,sort_keys=True,ensure_ascii=False)
            spec["hypothesisId"]=hashlib.sha256(canonical.encode()).hexdigest()[:20]
            hypotheses.append(spec)
    variant_counts=independent.get("byVariant",{}) if audit_ok else {}
    enough_sample=any(v.get("independentlyVerifiedOutcomes",0)>=50 for v in variant_counts.values())
    status=("CANDIDATES_CREATED" if hypotheses else
            "NO_HYPOTHESIS_NO_REPLICATED_ASSOCIATION" if enough_sample else
            "NO_HYPOTHESIS_INSUFFICIENT_VERIFIED_OUTCOMES")
    result={
        "schemaVersion":2,"mode":"INDEPENDENT_EVIDENCE_GATED_RESEARCH",
        "status":status,"hypotheses":hypotheses,
        "incidentCount":len(incidents.get("incidents",[])),
        "paperOutcomeEvidence":{
            "inventoryStatus":paper_exits.get("mode","UNAVAILABLE"),
            "validatedHypotheticalExitCount":paper_exits.get("validatedHypotheticalExitCount",0),
            "countsByAssetAndVariant":paper_exits.get("countsByAssetAndVariant",{}),
            "independentAuditStatus":independent.get("mode","UNAVAILABLE"),
            "independentlyReplayedVariantOutcomes":independent.get("independentlyReplayedVariantOutcomes",0),
            "rejectedRecords":independent.get("rejectedRecords"),
            "learningStatus":learning.get("status","UNAVAILABLE"),
            "learningCountsByVariant":{
                k:v.get("independentlyVerifiedOutcomes",0)
                for k,v in learning.get("byVariant",{}).items()
            },
            "researchDatasetCreated":False,
            "outcomeReviewStatus":outcome_review.get("learningStatus","UNAVAILABLE"),
            "uniqueHypotheticalOutcomes":outcome_review.get("uniqueHypotheticalOutcomes",0),
            "interpretation":"Research hypotheses may only originate from independently replayed, variant-isolated learning candidates.",
        },
        "warning":"Hypotheses are exploratory; no rule, threshold, signal or production parameter is changed.",
    }
    (dest/"research_hypotheses.json").write_text(
        json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    return result


def _validated_dataset(dest, revision):
    path=dest/"research_dataset.json"
    doc=load(path)
    if not doc:
        return None,"research_dataset.json missing"
    if doc.get("schemaVersion")!=1 or doc.get("sourceRevision")!=revision:
        return None,"dataset schema or immutable source revision mismatch"
    rows=doc.get("closedTrades")
    if not isinstance(rows,list):
        return None,"closedTrades list missing"
    clean=[]
    for i,row in enumerate(rows):
        if not isinstance(row,dict) or any(k not in row for k in REQUIRED):
            return None,f"trade {i} missing required fields"
        if row["asset"] not in ASSETS or row["side"] not in SIDES:
            return None,f"trade {i} invalid asset or side"
        if type(row["entryAtUTC"]) is not int or type(row["closedAtUTC"]) is not int or row["closedAtUTC"]<=row["entryAtUTC"]:
            return None,f"trade {i} invalid event chronology"
        nums=("entryPrice","exitPrice","feeBps","slippageBps","fundingBps")
        if any(type(row[k]) not in (int,float) or not math.isfinite(row[k]) for k in nums):
            return None,f"trade {i} invalid numeric field"
        if row["entryPrice"]<=0 or row["exitPrice"]<=0 or min(row["feeBps"],row["slippageBps"])<0:
            return None,f"trade {i} invalid price or cost"
        score=row["trendAgreementScore"]
        if type(score) is not int or not 0<=score<=3:
            return None,f"trade {i} invalid trendAgreementScore"
        clean.append(row)
    clean.sort(key=lambda x:x["closedAtUTC"])
    if len({(x["asset"],x["entryAtUTC"],x["side"]) for x in clean})!=len(clean):
        return None,"duplicate trade keys"
    return {"rows":clean,"sha256":digest(path),"datasetId":doc.get("datasetId","UNNAMED")},None


def _net_bps(row):
    direction=1 if row["side"]=="LONG" else -1
    gross=(row["exitPrice"]/row["entryPrice"]-1)*direction*10000
    return gross-row["feeBps"]-row["slippageBps"]-row["fundingBps"]


def _metrics(rows):
    values=[_net_bps(x) for x in rows]
    wins=[x for x in values if x>0]
    losses=[x for x in values if x<0]
    equity=peak=0.0
    max_dd=0.0
    for value in values:
        equity+=value
        peak=max(peak,equity)
        max_dd=max(max_dd,peak-equity)
    return {
        "trades":len(values),
        "winRate":len(wins)/len(values) if values else None,
        "meanNetBps":sum(values)/len(values) if values else None,
        "totalNetBps":sum(values) if values else None,
        "profitFactor":sum(wins)/abs(sum(losses)) if losses else None,
        "maxDrawdownBps":max_dd if values else None,
    }


def backtest_agent(dest, revision):
    dataset,error=_validated_dataset(dest,revision)
    if error:
        result={"status":"BLOCKED_INSUFFICIENT_VERIFIED_DATA","reason":error,
                "sourceRevision":revision,"tradeSignal":False}
    elif len(dataset["rows"])<60:
        result={"status":"BLOCKED_INSUFFICIENT_SAMPLE","sampleSize":len(dataset["rows"]),
                "minimumRequired":60,"datasetSha256":dataset["sha256"],"tradeSignal":False}
    else:
        rows=dataset["rows"]
        n=len(rows)
        train=rows[:int(n*.6)]
        validation=rows[int(n*.6):int(n*.8)]
        holdout=rows[int(n*.8):]
        def compare(part):
            baseline=_metrics(part)
            filtered=_metrics([x for x in part if x["trendAgreementScore"]>=2])
            return {"baseline":baseline,"filtered":filtered,
                    "filteredTradeCoverage":len([x for x in part if x["trendAgreementScore"]>=2])/len(part)}
        result={
            "status":"REPLAY_COMPLETE" if len(holdout)>=12 else "BLOCKED_SMALL_HOLDOUT",
            "datasetId":dataset["datasetId"],"datasetSha256":dataset["sha256"],
            "sourceRevision":revision,"sampleSize":n,
            "chronologicalSplit":{"train":len(train),"validation":len(validation),"holdout":len(holdout)},
            "train":compare(train),"validation":compare(validation),"holdout":compare(holdout),
            "method":"Chronological event replay; closed outcomes only; net bps subtracts recorded fees, slippage and funding.",
            "limitations":["Not a candle-level execution simulator","No intrabar stop/target path reconstruction",
                           "No candidate is production-approved"],
            "tradeSignal":False,
        }
    (dest/"backtest_result.json").write_text(
        json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    return result


def optimizer_agent(dest, backtest):
    if backtest.get("status")!="REPLAY_COMPLETE":
        result={"status":"BLOCKED_UNTIL_BACKTEST_VALID","reason":backtest.get("status","missing"),
                "selectedParameters":None,"productionChange":False}
    else:
        dataset,error=_validated_dataset(dest,backtest["sourceRevision"])
        if error or dataset["sha256"]!=backtest.get("datasetSha256"):
            result={"status":"VETO_DATASET_CHANGED","reason":error or "dataset hash mismatch",
                    "selectedParameters":None,"productionChange":False}
        else:
            rows=dataset["rows"]
            n=len(rows); train=rows[:int(n*.6)]; validation=rows[int(n*.6):int(n*.8)]; holdout=rows[int(n*.8):]
            candidates=[]
            for threshold in (1,2,3):
                tr=[x for x in train if x["trendAgreementScore"]>=threshold]
                va=[x for x in validation if x["trendAgreementScore"]>=threshold]
                if len(tr)>=10 and len(va)>=5:
                    candidates.append(((_metrics(tr)["meanNetBps"] or -1e9),threshold,tr,va))
            if not candidates:
                result={"status":"BLOCKED_INSUFFICIENT_OPTIMIZATION_SAMPLE",
                        "selectedParameters":None,"productionChange":False}
            else:
                candidates.sort(key=lambda x:(x[0],x[1]),reverse=True)
                _,threshold,tr,va=candidates[0]
                ho=[x for x in holdout if x["trendAgreementScore"]>=threshold]
                baseline=_metrics(holdout); filtered=_metrics(ho)
                robust=(len(ho)>=12 and filtered["meanNetBps"] is not None and
                        baseline["meanNetBps"] is not None and
                        filtered["meanNetBps"]>baseline["meanNetBps"] and
                        filtered["maxDrawdownBps"]<=baseline["maxDrawdownBps"])
                result={
                    "status":"HOLDOUT_IMPROVEMENT_OBSERVED" if robust else "REJECTED_OR_INCONCLUSIVE",
                    "datasetSha256":dataset["sha256"],
                    "selectedParameters":{"minimumTrendAgreementScore":threshold},
                    "trainingMetrics":_metrics(tr),"validationMetrics":_metrics(va),
                    "untouchedHoldout":{"baseline":baseline,"filtered":filtered},
                    "overfitControls":{"chronologicalSplit":True,"holdoutUsedForTuning":False,
                                       "thresholdCandidates":[1,2,3]},
                    "productionChange":False,
                }
    (dest/"optimizer_result.json").write_text(
        json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    return result


def run(dest, revision):
    dest=Path(dest)
    learning=run_learning(dest)
    research=research_agent(dest)
    backtest=backtest_agent(dest,revision)
    optimizer=optimizer_agent(dest,backtest)
    report={"mode":"PHASE5_RESEARCH_BACKTEST_OPTIMIZER",
            "research":research["status"],"learning":learning["status"],"backtest":backtest["status"],
            "optimizer":optimizer["status"],"productionChange":False,
            "livePermission":False}
    (dest/"phase5_report.json").write_text(
        json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps(report))
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--dest",type=Path,required=True)
    p.add_argument("--revision",required=True)
    args=p.parse_args()
    run(args.dest,args.revision)
