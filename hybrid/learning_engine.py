"""Exploratory learning from deduplicated, point-in-time hypothetical outcomes.

Only predeclared watch-time features are tested. A minimum sample gate applies;
associations are hypotheses, never causal claims or production parameters.
"""
import argparse
import json
import math
from pathlib import Path
from statistics import fmean, median, correlation

MIN_SAMPLE=30
FEATURES=("trendAgreementScore","RSI14","volumeChangePct","breakATR",
          "relativeVolume20","ema20ExtensionATR")


def load(path):
    try:
        d=json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d,dict) else {}
    except (OSError,ValueError,TypeError):
        return {}


def _rank(values):
    ordered=sorted(enumerate(values),key=lambda x:x[1])
    ranks=[0.0]*len(values)
    i=0
    while i<len(ordered):
        j=i+1
        while j<len(ordered) and ordered[j][1]==ordered[i][1]:
            j+=1
        avg=((i+1)+j)/2
        for k in range(i,j):
            ranks[ordered[k][0]]=avg
        i=j
    return ranks


def _feature_value(outcome, feature):
    wf=outcome.get("watchFeatures",{})
    if feature=="trendAgreementScore":
        value=wf.get("trendAgreementScore")
    elif feature in ("RSI14","volumeChangePct"):
        events=wf.get("variantWatchEvents",{})
        candidates=list(events.values())
        if not candidates and isinstance(wf.get("watchEvent"),dict):
            candidates=[wf["watchEvent"]]
        vals=[x.get(feature) for x in candidates if type(x.get(feature)) in (int,float)]
        value=vals[0] if vals else None
    else:
        events=wf.get("variantWatchEvents",{})
        vals=[]
        for event in events.values():
            quality=event.get("v7Quality",{})
            features=quality.get("features",{}) if isinstance(quality,dict) else {}
            candidate=features.get(feature)
            if type(candidate) in (int,float) and math.isfinite(candidate):
                vals.append(candidate)
        value=vals[0] if vals else None
    return value if type(value) in (int,float) and math.isfinite(value) else None


def run(dest):
    dest=Path(dest)
    review=load(dest/"paper_outcome_review.json")
    outcomes=review.get("outcomes",[])
    usable=[]
    for item in outcomes:
        if not isinstance(item,dict) or item.get("watchFeatures",{}).get("status")!="VERIFIED_POINT_IN_TIME":
            continue
        y=item.get("netRIllustrative")
        if type(y) in (int,float) and math.isfinite(y):
            usable.append(item)
    values=[x["netRIllustrative"] for x in usable]
    metrics={
        "uniqueOutcomesWithVerifiedWatchFeatures":len(usable),
        "positiveOutcomes":sum(x>0 for x in values),
        "negativeOutcomes":sum(x<0 for x in values),
        "winRateIllustrative":sum(x>0 for x in values)/len(values) if values else None,
        "meanNetIllustrativeR":fmean(values) if values else None,
        "medianNetIllustrativeR":median(values) if values else None,
    }
    candidates=[]
    feature_reports={}
    for feature in FEATURES:
        pairs=[(_feature_value(x,feature),x["netRIllustrative"]) for x in usable]
        pairs=[p for p in pairs if p[0] is not None]
        if len(usable)<MIN_SAMPLE:
            feature_reports[feature]={"status":"NOT_TESTED_SAMPLE_TOO_SMALL","sampleSize":len(pairs),
                                     "distinctValueCount":len({x for x,_ in pairs})}
            continue
        if len(pairs)<MIN_SAMPLE or len({x for x,_ in pairs})<5:
            feature_reports[feature]={"status":"INSUFFICIENT_FEATURE_COVERAGE","sampleSize":len(pairs)}
            continue
        rx=_rank([x for x,_ in pairs]); ry=_rank([y for _,y in pairs])
        rho=correlation(rx,ry) if len(set(rx))>1 and len(set(ry))>1 else 0.0
        feature_reports[feature]={"status":"EXPLORATORY_ASSOCIATION","sampleSize":len(pairs),"spearmanRho":rho}
        if abs(rho)>=0.3:
            candidates.append({
                "feature":feature,"direction":"higher_associated_with_higher_R" if rho>0 else "higher_associated_with_lower_R",
                "spearmanRho":rho,"sampleSize":len(pairs),
                "status":"CANDIDATE_UNTESTED",
                "requiredNextStep":"Pre-register a rule, test on chronological holdout with complete entry/exit prices and costs.",
            })
    status="CANDIDATES_FOR_FUTURE_TEST" if candidates else (
        "INSUFFICIENT_SAMPLE" if len(usable)<MIN_SAMPLE else "NO_ROBUST_EXPLORATORY_ASSOCIATION")
    result={
        "schemaVersion":1,"mode":"EXPLORATORY_ERROR_LEARNING",
        "status":status,"minimumSample":MIN_SAMPLE,
        "sourceRevision":review.get("sourceRevision"),
        "metrics":metrics,"features":feature_reports,"candidateHypotheses":candidates,
        "interpretation":"Associations are exploratory and may reflect selection bias; they do not establish causation or profitability.",
        "limitations":[
            "Outcomes are hypothetical and use illustrative R after an assumed fee/slippage allowance.",
            "Funding, actual fills, orderbook impact and exact exit prices are not verified.",
            "Repeated variants are deduplicated before analysis.",
            "No candidate is promoted or used to alter V7/V9.2 or production."
        ],
        "productionChange":False,"livePermission":False,
    }
    (dest/"learning_review.json").write_text(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({"mode":result["mode"],"status":status,"sampleSize":len(usable),
                      "candidateHypotheses":len(candidates),"productionChange":False}))
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--dest",type=Path,required=True)
    args=p.parse_args()
    run(args.dest)
