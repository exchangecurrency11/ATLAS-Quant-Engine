"""Twelve-role orchestration contract and research-only run coordinator."""
import argparse
import json
import time
from pathlib import Path

from agent_protocol import AGENTS, make_message
from shared_memory_store import SharedMemoryStore
from analysis_agents import run as run_analysis
from risk_audit import run as run_risk_audit

IMPLEMENTED_ROLES = {
    "data": "hybrid.shadow",
    "health": "hybrid.agent_team.health_agent",
    "repair": "hybrid.agent_team.repair_agent",
    "smc": "hybrid.analysis_agents.smc_agent",
    "trend": "hybrid.analysis_agents.trend_agent",
    "macro": "hybrid.analysis_agents.macro_agent",
    "risk": "hybrid.risk_audit.risk_agent",
    "audit": "hybrid.risk_audit.independent_audit",
    "supervisor": "hybrid.phase2_supervisor",
}
PLANNED_ROLES = {
    "research": "NOT_IMPLEMENTED",
    "backtest": "NOT_IMPLEMENTED",
    "optimizer": "NOT_IMPLEMENTED",
}


def run(dest, revision):
    dest = Path(dest)
    health = json.loads((dest / "health.json").read_text(encoding="utf-8"))
    target = health.get("targetUTC")
    if type(target) is not int:
        raise ValueError("missing valid targetUTC")
    run_id = f"agent-team-{target}-{revision[:12]}"
    store = SharedMemoryStore(dest / "agent_memory.sqlite3")
    store.begin_run(run_id, target, revision, int(time.time()))

    # Run implemented specialist modules from the same frozen shadow snapshot.
    analysis = run_analysis(dest)
    risk_audit = run_risk_audit(dest, revision)
    store.append(run_id, "analysis_result", "smc", "ALL", analysis["smcAgent"], int(time.time()))
    store.append(run_id, "analysis_result", "trend", "ALL", analysis["trendAgent"], int(time.time()))
    store.append(run_id, "analysis_result", "macro", "ALL", analysis["macroAgent"], int(time.time()))
    store.append(run_id, "governance_result", "risk", "ALL", risk_audit["riskAgent"], int(time.time()))
    store.append(run_id, "governance_result", "audit", "ALL", risk_audit["independentAuditAgent"], int(time.time()))

    messages = []
    # Explicit review requests create traceable agent-to-agent communication.
    for asset in ("BTC", "ETH", "SOL"):
        smc = analysis["smcAgent"][asset]
        trend = analysis["trendAgent"][asset]
        messages.append(make_message(
            "smc", "trend", asset, "MULTI", "CROSS_REVIEW_REQUEST",
            {"smcStatus": smc["status"], "structure": smc.get("crossTimeframeStructure")},
            evidence=[{"source": "analysis_agents.json", "section": f"smcAgent.{asset}"}],
            limitations=smc.get("limitations", []), correlation_id=run_id))
        messages.append(make_message(
            "trend", "supervisor", asset, "MULTI", "ANALYSIS_REPORT",
            {"trendStatus": trend["status"], "alignment": trend["alignment"]},
            evidence=[{"source": "analysis_agents.json", "section": f"trendAgent.{asset}"}],
            limitations=["context only; not a trade signal"], correlation_id=run_id))
    for message in messages:
        store.append(run_id, "agent_message", message["sender"], message["asset"],
                     message, message["createdAtUTC"])

    missing = [role for role in PLANNED_ROLES if PLANNED_ROLES[role] == "NOT_IMPLEMENTED"]
    audit_ok = risk_audit["independentAuditAgent"]["status"] == "PASS_RESEARCH_ONLY"
    all_assets_ready = all(health.get("health", {}).get(a) == "READY" for a in ("BTC","ETH","SOL"))
    report = {
        "schemaVersion": 1, "runId": run_id, "targetUTC": target,
        "mode": "RESEARCH_ONLY_AGENT_TEAM",
        "agents": {a: {"status": "IMPLEMENTED" if a in IMPLEMENTED_ROLES else "NOT_IMPLEMENTED",
                       "implementation": IMPLEMENTED_ROLES.get(a, PLANNED_ROLES.get(a))}
                   for a in AGENTS},
        "crossReviewMessages": len(messages),
        "riskStatus": risk_audit["riskAgent"]["status"],
        "auditStatus": risk_audit["independentAuditAgent"]["status"],
        "researchBacktestOptimizer": "BLOCKED_UNTIL_IMPLEMENTED" if missing else "READY",
        "supervisorDecision": "HOLD" if missing or not audit_ok or not all_assets_ready else "RESEARCH_ONLY_REVIEW",
        "missingRoles": missing,
        "decisionAuthority": {"signals": False, "orders": False, "alerts": False,
                              "productionWrites": False, "livePermission": False},
    }
    (dest / "agent_team_report.json").write_text(
        json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    store.append(run_id, "supervisor_report", "supervisor", "ALL", report, int(time.time()))
    store.export_json(dest / "agent_memory_export.json")
    print(json.dumps({"runId":run_id,"agents":len(AGENTS),"implemented":len(IMPLEMENTED_ROLES),
                      "planned":missing,"messages":len(messages),
                      "supervisorDecision":report["supervisorDecision"],
                      "livePermission":False}))
    return report


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--dest",type=Path,required=True)
    parser.add_argument("--revision",required=True)
    args=parser.parse_args()
    run(args.dest,args.revision)
