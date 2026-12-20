"""Variant-isolated learning from independently replayed paper outcomes.

No pooled cross-strategy observations. Each variant has its own chronological
train/validation split. Small samples never produce candidate patterns.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path

MIN_TOTAL=50
MIN_TRAIN=30
MIN_HOLDOUT=15
FEATURES=("trendAgreementScore","RSI14","volumeChangePct","breakATR",
          "relativeVolume20","ema20ExtensionATR")
VARIANTS=("V4_baseline","V7_signal_filter","V7_signal_plus_retest")


def _rank(values):
    order=sorted(enumerate(values),key=lambda x:x[1])
    ranks=[0.0]*len(values)
    i=0
    while i<len(order):
        j=i+1
        while j<len(order) and order[j][1]==order[i][1]:
            j+=1
        avg=((i+1)+j)/2
        for k in range(i,j):
            ranks[order[k][0]]=avg
        i=j
    return ranks


def _corr(a,b):
    if len(a)<2:
        return None
    ma=sum(a)/len(a); mb=sum(b)/len(b)
    da=[x-ma for x in a]; db=[x-mb for x in b]
    den=math.sqrt(sum(x*x for x in da)*sum(y*y for y in db))
    return sum(x*y for x,y in zip(da,db))/den if den else None


def _rho(pairs):
    return _corr(_rank([x for x,_ in pairs]),_rank([y for _,y in pairs]))


def _valid_num(x):
    return type(x) in (int,float) and math.isfinite(x)


def run(dest):
    dest=Path(dest)
    audit_path=dest/"independent_audit.json"
    if not audit_path.exists():
        result={"mode":"VARIANT_ISOLATED_PAPER_LEARNING","status":"BLOCKED_NO_INDEPENDENT_AUDIT",
                "byVariant":{},"candidateHypotheses":[],"productionChange":False,"livePermission":False}
        (dest/"learning_review.json").write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps({"mode":result["mode"],"status":result["status"],"productionChange":False}))
        return result
    audit_bytes=audit_path.read_bytes()
    audit=json.loads(audit_bytes)
    audit_sha256=hashlib.sha256(audit_bytes).hexdigest()
    if audit.get("mode")!="INDEPENDENT_PAPER_OUTCOME_AUDIT":
        raise ValueError("learning refuses non-independent audit input")
    revision=audit.get("sourceRevision")
    if not isinstance(revision,str) or len(revision)!=40:
        raise ValueError("independent audit revision missing")
    rows=audit.get("verifiedVariantOutcomes",[])
    by_variant={}
    all_candidates=[]
    for variant in VARIANTS:
        subset=[x for x in rows if x.get("variant")==variant
                and x.get("validationStatus")=="INDEPENDENTLY_REPLAYED_HYPOTHETICAL_OUTCOME"
                and x.get("learningEligible") is True
                and x.get("sourceRevision")==revision
                and x.get("watchFeatures",{}).get("status")=="VERIFIED_POINT_IN_TIME"
                and _valid_num(x.get("netRIllustrative"))]
        subset.sort(key=lambda x:(x["entryOpenUTC"],x["watchKnownUTC"],x["asset"]))
        ids=[(x["asset"],x["watchKnownUTC"],x["retestKnownUTC"],x["entryOpenUTC"],x["side"]) for x in subset]
        if len(ids)!=len(set(ids)):
            raise ValueError("duplicate variant observations reached learning engine")
        n=len(subset)
        stats={
            "independentlyVerifiedOutcomes":n,
            "byAsset":{a:sum(x["asset"]==a for x in subset) for a in ("BTC","ETH","SOL")},
            "positiveIllustrativeR":sum(x["netRIllustrative"]>0 for x in subset),
            "negativeIllustrativeR":sum(x["netRIllustrative"]<0 for x in subset),
            "meanIllustrativeR":sum(x["netRIllustrative"] for x in subset)/n if n else None,
            "minimumTotalSample":MIN_TOTAL,
            "minimumTrainingSample":MIN_TRAIN,
            "minimumChronologicalValidationSample":MIN_HOLDOUT,
        }
        reports={}
        candidates=[]
        if n<MIN_TOTAL:
            status="INSUFFICIENT_SAMPLE"
            for feature in FEATURES:
                pairs=[(_feature(x,feature),x["netRIllustrative"]) for x in subset]
                pairs=[p for p in pairs if p[0] is not None]
                reports[feature]={"status":"NOT_TESTED_SAMPLE_TOO_SMALL",
                                  "availableObservations":len(pairs),
                                  "distinctFeatureValues":len({x for x,_ in pairs})}
        else:
            split=max(MIN_TRAIN,int(math.floor(n*.70)))
            split=min(split,n-MIN_HOLDOUT)
            train=subset[:split]; holdout=subset[split:]
            for feature in FEATURES:
                train_pairs=[(_feature(x,feature),x["netRIllustrative"]) for x in train]
                hold_pairs=[(_feature(x,feature),x["netRIllustrative"]) for x in holdout]
                train_pairs=[p for p in train_pairs if p[0] is not None]
                hold_pairs=[p for p in hold_pairs if p[0] is not None]
                if len(train_pairs)<MIN_TRAIN or len(hold_pairs)<MIN_HOLDOUT:
                    reports[feature]={"status":"INSUFFICIENT_FEATURE_COVERAGE",
                        "trainingObservations":len(train_pairs),"validationObservations":len(hold_pairs)}
                    continue
                if len({x for x,_ in train_pairs})<5 or len({x for x,_ in hold_pairs})<5:
                    reports[feature]={"status":"INSUFFICIENT_FEATURE_DIVERSITY",
                        "trainingDistinctValues":len({x for x,_ in train_pairs}),
                        "validationDistinctValues":len({x for x,_ in hold_pairs})}
                    continue
                train_rho=_rho(train_pairs); hold_rho=_rho(hold_pairs)
                stable=(train_rho is not None and hold_rho is not None
                        and abs(train_rho)>=.30 and abs(hold_rho)>=.30
                        and train_rho*hold_rho>0)
                reports[feature]={
                    "status":"REPEATED_EXPLORATORY_ASSOCIATION" if stable else "NOT_REPLICATED",
                    "trainingObservations":len(train_pairs),"validationObservations":len(hold_pairs),
                    "trainingSpearmanRho":train_rho,"validationSpearmanRho":hold_rho,
                    "sameDirectionAndMagnitudeGatePassed":stable,
                }
                if stable:
                    candidates.append({
                        "variant":variant,"feature":feature,
                        "trainingSpearmanRho":train_rho,"validationSpearmanRho":hold_rho,
                        "status":"EXPLORATORY_CANDIDATE_NOT_A_STRATEGY_RULE",
                        "requiredNextStep":"Pre-register a future paper-forward test on new data; no threshold fitting or production use.",
                    })
            status="CANDIDATES_FOR_FUTURE_PAPER_TEST" if candidates else "NO_REPLICATED_ASSOCIATION"
        stats["status"]=status
        stats["featureReports"]=reports
        stats["candidateHypotheses"]=candidates
        by_variant[variant]=stats
        all_candidates.extend(candidates)
    overall=("CANDIDATES_FOR_FUTURE_PAPER_TEST" if all_candidates else
             "INSUFFICIENT_SAMPLE" if all(x["status"]=="INSUFFICIENT_SAMPLE" for x in by_variant.values()) else
             "NO_REPLICATED_ASSOCIATION")
    result={
        "schemaVersion":2,"mode":"VARIANT_ISOLATED_PAPER_LEARNING","status":overall,
        "sourceRevision":revision,"inputAuditStatus":"INDEPENDENT_PAPER_OUTCOME_AUDIT",
        "independentAuditSha256":audit_sha256,
        "independentAuditVerifiedRows":len(rows),
        "independentAuditRejectedRows":audit.get("rejectedRecords",0),
        "minimumTotalPerVariant":MIN_TOTAL,"minimumTrainingPerVariant":MIN_TRAIN,
        "minimumChronologicalValidationPerVariant":MIN_HOLDOUT,
        "split":"chronological 70/30; earlier outcomes train, later outcomes validation",
        "byVariant":by_variant,"candidateHypotheses":all_candidates,
        "interpretation":"Exploratory association only. The validation segment is retrospective, not an untouched future sample; correlation does not establish causation or profitability.",
        "limitations":[
            "Hypothetical paper outcomes, not actual exchange fills or realized P&L.",
            "Each strategy variant is analyzed separately; no cross-variant sample pooling.",
            "Features must come from the exact variant's watch-time snapshot.",
            "All entry-to-exit 1H candles, gross R, target count and declared cost arithmetic must pass independent replay first.",
            "Funding, real spreads, order-book impact, fill quality and upstream market-data truth are not independently verified.",
            "No strategy threshold, signal, notification or production parameter is modified."
        ],
        "productionChange":False,"livePermission":False,
    }
    (dest/"learning_review.json").write_text(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({"mode":result["mode"],"status":overall,
        "byVariant":{k:v["independentlyVerifiedOutcomes"] for k,v in by_variant.items()},
        "candidateHypotheses":len(all_candidates),"productionChange":False}))
    return result


def _feature(row,name):
    features=row.get("watchFeatures",{})
    value=features.get(name)
    return value if _valid_num(value) else None


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--dest",type=Path,required=True)
    args=p.parse_args()
    run(args.dest)
