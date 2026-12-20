"""Twelve-role orchestration, auditable cross-review and persistent shared memory.

Research-only: this module cannot place orders, emit signals, send alerts,
change production files, or override Risk/Audit vetoes.
"""
import argparse
import json
import time
from pathlib import Path

from agent_protocol import AGENTS, make_message, validate_message
from shared_memory_store import SharedMemoryStore
from analysis_agents import run as run_analysis
from risk_audit import run as run_risk_audit
from research_engine import run as run_phase5
from phase6_evaluator import evaluate as run_phase6

ROLE_STATUS = {
    "data": "IMPLEMENTED", "health": "IMPLEMENTED", "repair": "IMPLEMENTED",
    "smc": "IMPLEMENTED", "trend": "IMPLEMENTED", "macro": "PARTIAL",
    "research": "IMPLEMENTED", "backtest": "IMPLEMENTED",
    "optimizer": "IMPLEMENTED", "risk": "IMPLEMENTED",
    "audit": "IMPLEMENTED", "supervisor": "IMPLEMENTED",
}


def _load(path):
    try:
        doc=json.loads(path.read_text(encoding="utf-8"))
        return doc if isinstance(doc,dict) else {}
    except (OSError,ValueError,TypeError):
        return {}


def _emit(store, run_id, messages):
    accepted=[]
    for message in messages:
        if validate_message(message):
            store.append(run_id,"agent_message",message["sender"],message["asset"],
                         message,message["createdAtUTC"])
            accepted.append(message)
    return accepted


def run(dest, revision, memory_path=None):
    dest=Path(dest)
    health=_load(dest/"health.json")
    target=health.get("targetUTC")
    if type(target) is not int:
        raise ValueError("missing valid targetUTC")
    if not isinstance(revision,str) or len(revision)!=40:
        raise ValueError("expected immutable 40-character source revision")
    run_id=f"agent-team-{target}-{revision[:12]}"
    db_path=Path(memory_path) if memory_path else dest/"agent_memory.sqlite3"
    store=SharedMemoryStore(db_path)
    store.begin_run(run_id,target,revision,int(time.time()))

    phase1=_load(dest/"agent_decisions.json")
    analysis=run_analysis(dest)
    governance=run_risk_audit(dest,revision)
    phase5=run_phase5(dest,revision)
    phase1_health=phase1.get("healthAgent",{})
    phase1_repair=phase1.get("repairAgent",{})
    phase1_audit=phase1.get("auditAgent",{})

    for agent,payload in (
        ("data",{"assetHealth":health.get("health",{}),"targetUTC":target}),
        ("health",phase1_health),("repair",phase1_repair),
        ("smc",analysis["smcAgent"]),("trend",analysis["trendAgent"]),
        ("macro",analysis["macroAgent"]),("risk",governance["riskAgent"]),
        ("audit",{"phase1":phase1_audit,"independent":governance["independentAuditAgent"]}),
        ("research",{"hypotheses":_load(dest/"research_hypotheses.json"),
                     "paperOutcomeEvidence":_load(dest/"paper_exit_inventory.json"),
                     "outcomeReview":_load(dest/"paper_outcome_review.json"),
                     "learningReview":_load(dest/"learning_review.json")}),
        ("backtest",_load(dest/"backtest_result.json")),
        ("optimizer",_load(dest/"optimizer_result.json")),
    ):
        store.append(run_id,"agent_result",agent,"ALL",payload,int(time.time()))

    messages=[]
    for asset in ("BTC","ETH","SOL"):
        smc=analysis["smcAgent"][asset]
        trend=analysis["trendAgent"][asset]
        h=phase1_health.get(asset,{})
        repair=phase1_repair.get(asset,{})
        messages.append(make_message("data","health",asset,"MULTI","DATA_HANDOFF",
            {"health":health.get("health",{}).get(asset,"UNKNOWN")},
            evidence=[{"source":"health.json","asset":asset}],correlation_id=run_id))
        messages.append(make_message("health","repair",asset,"MULTI","HEALTH_REVIEW",
            {"status":h.get("status","UNKNOWN"),"referenceStatus":h.get("referenceStatus","UNKNOWN")},
            evidence=[{"source":"agent_decisions.json","section":f"healthAgent.{asset}"}],
            correlation_id=run_id))
        messages.append(make_message("repair","supervisor",asset,"MULTI","REPAIR_RECOMMENDATION",
            {"status":repair.get("status","UNKNOWN"),"suggestedAction":repair.get("suggestedAction","No evidence")},
            evidence=[{"source":"agent_decisions.json","section":f"repairAgent.{asset}"}],
            limitations=["Recommendation only; no automatic source or code edits"],correlation_id=run_id))
        messages.append(make_message("smc","trend",asset,"MULTI","CROSS_REVIEW_REQUEST",
            {"status":smc["status"],"structure":smc.get("crossTimeframeStructure")},
            evidence=[{"source":"analysis_agents.json","section":f"smcAgent.{asset}"}],
            limitations=smc.get("limitations",[]),correlation_id=run_id))
        messages.append(make_message("trend","smc",asset,"MULTI","CROSS_REVIEW_RESPONSE",
            {"status":trend["status"],"alignment":trend["alignment"],
             "reviewOutcome":"CONFLICT_REQUIRES_SUPERVISOR" if trend["alignment"]=="CONFLICT" else
                             "INSUFFICIENT_OR_PARTIAL" if trend["alignment"]=="UNKNOWN" else "CONTEXT_RECORDED"},
            evidence=[{"source":"analysis_agents.json","section":f"trendAgent.{asset}"}],
            limitations=["Indicator context is not a trade signal"],correlation_id=run_id))
        messages.append(make_message("trend","supervisor",asset,"MULTI","ANALYSIS_REPORT",
            {"alignment":trend["alignment"],"smcStructure":smc.get("crossTimeframeStructure")},
            evidence=[{"source":"analysis_agents.json","asset":asset}],
            limitations=["No entry signal authority"],correlation_id=run_id))
        messages.append(make_message("audit","risk",asset,"MULTI","GOVERNANCE_HANDOFF",
            {"auditStatus":governance["independentAuditAgent"]["status"],
        "macroStatus":analysis["macroAgent"]["status"],
             "failedChecks":governance["independentAuditAgent"]["failedChecks"]},
            evidence=[{"source":"risk_audit.json","section":"independentAuditAgent"}],
            correlation_id=run_id))
        messages.append(make_message("risk","supervisor",asset,"MULTI","RISK_DECISION",
            {"status":governance["riskAgent"]["status"],"reason":governance["riskAgent"]["reason"]},
            evidence=[{"source":"risk_audit.json","section":"riskAgent"}],
            limitations=["No order or live permission"],correlation_id=run_id))

    messages.append(make_message("research","backtest","ALL","NA","HYPOTHESIS_HANDOFF",
        {"status":phase5["research"],"learningStatus":phase5.get("learning","UNAVAILABLE"),
         "hypotheses":len(_load(dest/"research_hypotheses.json").get("hypotheses",[])),
         "paperExits":_load(dest/"paper_exit_inventory.json").get("validatedHypotheticalExitCount",0),
         "uniqueOutcomes":_load(dest/"paper_outcome_review.json").get("uniqueHypotheticalOutcomes",0),
         "learningStatus":_load(dest/"paper_outcome_review.json").get("learningStatus","UNAVAILABLE")},
        evidence=[{"source":"research_hypotheses.json"}],correlation_id=run_id))
    messages.append(make_message("backtest","optimizer","ALL","NA","BACKTEST_HANDOFF",
        {"status":phase5["backtest"]},evidence=[{"source":"backtest_result.json"}],correlation_id=run_id))
    messages.append(make_message("optimizer","supervisor","ALL","NA","OPTIMIZATION_REPORT",
        {"status":phase5["optimizer"]},evidence=[{"source":"optimizer_result.json"}],
        limitations=["No production changes"],correlation_id=run_id))
    messages.append(make_message("macro","supervisor","ALL","NA","MACRO_STATUS",
        {"status":analysis["macroAgent"]["status"],"bias":analysis["macroAgent"].get("bias","UNKNOWN")},
        evidence=[{"source":"analysis_agents.json","section":"macroAgent"}],
        limitations=["No live macro provider configured"],correlation_id=run_id))
    messages.append(make_message("supervisor","research","ALL","NA","RESEARCH_TASK",
        {"incidentCount":len(_load(dest/"incident_memory.json").get("incidents",[])),
         "trendConflicts":[a for a in ("BTC","ETH","SOL") if analysis["trendAgent"][a]["alignment"]=="CONFLICT"]},
        limitations=["Research must produce falsifiable, untested hypotheses only"],correlation_id=run_id))
    accepted=_emit(store,run_id,messages)
    incomplete=[a for a in AGENTS if ROLE_STATUS[a] in ("SCAFFOLD_ONLY","PARTIAL")]
    all_ready=all(health.get("health",{}).get(a)=="READY" for a in ("BTC","ETH","SOL"))
    audit_ok=governance["independentAuditAgent"]["status"]=="PASS_RESEARCH_ONLY"
    risk_ok=governance["riskAgent"]["status"]=="PASS_RESEARCH_ONLY"
    macro_ok=analysis["macroAgent"]["status"]=="CONTEXT_ONLY"
    conflicts=[a for a in ("BTC","ETH","SOL") if analysis["trendAgent"][a]["alignment"]=="CONFLICT"]
    decision="HOLD" if incomplete or not all_ready or not audit_ok or not risk_ok or not macro_ok or conflicts else "RESEARCH_ONLY_REVIEW"
    report={
        "schemaVersion":2,"runId":run_id,"targetUTC":target,
        "mode":"RESEARCH_ONLY_AGENT_TEAM",
        "agents":{a:{"status":ROLE_STATUS[a]} for a in AGENTS},
        "messagesCreated":len(messages),"messagesAccepted":len(accepted),
        "crossReviewConflicts":conflicts,"riskStatus":governance["riskAgent"]["status"],
        "auditStatus":governance["independentAuditAgent"]["status"],
        "macroStatus":analysis["macroAgent"]["status"],
        "researchStatus":phase5["research"],"backtestStatus":phase5["backtest"],
        "optimizerStatus":phase5["optimizer"],
        "supervisorDecision":decision,"incompleteRoles":incomplete,
        "decisionAuthority":{"signals":False,"orders":False,"alerts":False,
                             "productionWrites":False,"livePermission":False}
    }
    (dest/"agent_team_report.json").write_text(
        json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    store.append(run_id,"supervisor_report","supervisor","ALL",report,int(time.time()))
    store.export_json(dest/"agent_memory_export.json")
    phase6=run_phase6(dest)
    report["phase6Status"]=phase6["status"]
    (dest/"agent_team_report.json").write_text(
        json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    store.append(run_id,"phase6_gate","supervisor","ALL",phase6,int(time.time()))
    store.export_json(dest/"agent_memory_export.json")
    print(json.dumps({"runId":run_id,"registeredAgents":len(AGENTS),
        "messagesCreated":len(messages),"messagesAccepted":len(accepted),
        "crossReviewConflicts":conflicts,"supervisorDecision":decision,
        "incompleteRoles":incomplete,"livePermission":False}))
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--dest",type=Path,required=True)
    parser.add_argument("--revision",required=True)
    parser.add_argument("--memory-path",type=Path,default=None)
    args=parser.parse_args()
    run(args.dest,args.revision,args.memory_path)
