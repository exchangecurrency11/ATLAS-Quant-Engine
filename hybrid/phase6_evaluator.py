"""Phase 6 acceptance gate for repeated shadow comparisons.

This module reports whether evidence is sufficient for a human review. It
never merges branches, enables production, changes strategy parameters or
grants live permission.
"""
import argparse
import json
from pathlib import Path


def load(path):
    try:
        value=json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError,TypeError):
        return {}


def evaluate(dest):
    dest=Path(dest)
    report=load(dest/"agent_team_report.json")
    audit=load(dest/"risk_audit.json")
    backtest=load(dest/"backtest_result.json")
    optimizer=load(dest/"optimizer_result.json")
    memory=load(dest/"agent_memory_export.json")
    runs=memory.get("runs",[])
    events=memory.get("events",[])
    run_ids={r.get("runId") for r in runs if isinstance(r,dict)}
    valid_runs=set()
    for run_id in run_ids:
        data=[e for e in events if e.get("runId")==run_id and e.get("agent")=="data" and e.get("eventType")=="agent_result"]
        audits=[e for e in events if e.get("runId")==run_id and e.get("agent")=="audit" and e.get("eventType")=="agent_result"]
        if data and audits:
            health=data[-1].get("payload",{}).get("assetHealth",{})
            audit_payload=audits[-1].get("payload",{}).get("independent",{})
            if all(health.get(a)=="READY" for a in ("BTC","ETH","SOL")) and audit_payload.get("status")=="PASS_RESEARCH_ONLY":
                valid_runs.add(run_id)

    checks={
        "research_backtest_complete":backtest.get("status")=="REPLAY_COMPLETE",
        "optimizer_holdout_improvement":optimizer.get("status")=="HOLDOUT_IMPROVEMENT_OBSERVED",
        "dataset_hash_consistent":bool(backtest.get("datasetSha256")) and
            backtest.get("datasetSha256")==optimizer.get("datasetSha256"),
        "risk_policy_pass":audit.get("riskAgent",{}).get("status")=="PASS_RESEARCH_ONLY",
        "independent_audit_pass":audit.get("independentAuditAgent",{}).get("status")=="PASS_RESEARCH_ONLY",
        "macro_context_available":report.get("macroStatus")=="CONTEXT_ONLY",
        "no_unresolved_cross_review_conflicts":not report.get("crossReviewConflicts"),
        "all_twelve_roles_complete":not report.get("incompleteRoles"),
        "repeated_valid_shadow_runs":len(valid_runs)>=24,
    }
    result={
        "schemaVersion":1,"mode":"PHASE6_HUMAN_REVIEW_GATE",
        "status":"ELIGIBLE_FOR_HUMAN_REVIEW" if all(checks.values()) else "BLOCKED",
        "checks":checks,"validShadowRuns":len(valid_runs),"requiredShadowRuns":24,
        "sourceDatasetSha256":backtest.get("datasetSha256"),
        "productionPromotion":"NOT_AUTHORIZED",
        "decisionAuthority":{"merge":False,"productionChange":False,"orders":False,"alerts":False},
    }
    (dest/"phase6_gate.json").write_text(
        json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({"mode":result["mode"],"status":result["status"],
                      "passedChecks":sum(checks.values()),"totalChecks":len(checks),
                      "validShadowRuns":len(valid_runs),"productionPromotion":"NOT_AUTHORIZED"}))
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--dest",type=Path,required=True)
    args=parser.parse_args()
    evaluate(args.dest)
