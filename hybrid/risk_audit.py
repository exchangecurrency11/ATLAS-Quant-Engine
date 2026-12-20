"""Phase 4: independent risk gate and artifact audit.

Fail-closed, research-only checks. No position sizing, orders, alerts, or
production permissions are granted by this module.
"""
import argparse
import json
import math
from pathlib import Path

ASSETS = ("BTC", "ETH", "SOL")


def load(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def independent_audit(dest, expected_revision=None):
    health = load(dest / "health.json")
    decisions = load(dest / "agent_decisions.json")
    memory = load(dest / "shared_memory.json")
    analysis = load(dest / "analysis_agents.json")
    checks = {}

    target = health.get("targetUTC")
    checks["target_timestamp"] = type(target) is int and decisions.get("targetUTC") == target
    checks["all_asset_files_present"] = all(
        load(dest / (a + ".json")).get("asset") == a and
        load(dest / (a + ".json")).get("targetUTC") == target
        for a in ASSETS
    )
    checks["phase1_no_production_authority"] = (
        decisions.get("productionChanged") is False and
        decisions.get("sendsAlerts") is False and
        decisions.get("executesOrders") is False
    )
    context = memory.get("decisionContext", {})
    checks["shared_memory_no_live_authority"] = (
        memory.get("targetUTC") == target and
        context.get("productionChanged") is False and
        context.get("sendsAlerts") is False and
        context.get("executesOrders") is False and
        context.get("livePermission") is False
    )
    authority = analysis.get("decisionAuthority", {})
    checks["phase3_no_decision_authority"] = (
        analysis.get("targetUTC") == target and
        authority.get("createsTradeSignals") is False and
        authority.get("executesOrders") is False and
        authority.get("sendsAlerts") is False and
        authority.get("canOverrideRisk") is False and
        authority.get("productionChanged") is False
    )
    checks["source_revision_present"] = (
        isinstance(memory.get("sourceRevision"), str) and
        len(memory["sourceRevision"]) == 40
    )
    if expected_revision and expected_revision != "UNAVAILABLE":
        checks["source_revision_matches"] = memory.get("sourceRevision") == expected_revision
    else:
        checks["source_revision_matches"] = False

    return {
        "status": "PASS_RESEARCH_ONLY" if all(checks.values()) else "VETO",
        "checks": checks,
        "failedChecks": [key for key, value in checks.items() if not value],
        "livePermission": False,
    }


def risk_agent(dest, audit):
    health = load(dest / "health.json")
    policy = load(dest / "risk_policy.json")
    candidate = load(dest / "research_candidate.json")
    asset_health = health.get("health", {})
    data_ready = all(asset_health.get(a) == "READY" for a in ASSETS)

    if audit.get("status") != "PASS_RESEARCH_ONLY":
        status, reason = "VETO", "independent audit failed"
    elif not data_ready:
        status, reason = "VETO", "one or more assets lack verified data"
    elif not policy:
        status, reason = "HOLD_POLICY_NOT_CONFIGURED", "risk_policy.json is required before candidate review"
    elif not candidate:
        status, reason = "NO_CANDIDATE", "no research candidate submitted"
    else:
        required = ("maxRiskPct", "maxDailyDrawdownPct", "maxLeverage", "maxExposurePct")
        valid = all(type(policy.get(k)) in (int, float) and
                    math.isfinite(policy[k]) and policy[k] > 0 for k in required)
        if not valid:
            status, reason = "VETO", "risk policy missing valid positive numeric limits"
        else:
            fields = ("proposedRiskPct", "dailyDrawdownPct", "leverage", "exposurePct")
            values_ok = all(type(candidate.get(k)) in (int, float) and
                            math.isfinite(candidate[k]) and candidate[k] >= 0 for k in fields)
            stop_ok = candidate.get("stopLossDefined") is True
            if not values_ok or not stop_ok:
                status, reason = "VETO", "candidate risk fields or stop-loss definition invalid"
            elif (candidate["proposedRiskPct"] > policy["maxRiskPct"] or
                  candidate["dailyDrawdownPct"] > policy["maxDailyDrawdownPct"] or
                  candidate["leverage"] > policy["maxLeverage"] or
                  candidate["exposurePct"] > policy["maxExposurePct"]):
                status, reason = "VETO", "candidate exceeds configured risk policy"
            else:
                status, reason = "PASS_RESEARCH_ONLY", "candidate is within configured policy limits"

    return {
        "status": status, "reason": reason,
        "candidateReviewed": bool(candidate),
        "policyConfigured": bool(policy),
        "executesOrders": False, "livePermission": False,
    }


def run(dest, revision):
    audit = independent_audit(dest, revision)
    risk = risk_agent(dest, audit)
    result = {
        "schemaVersion": 1,
        "mode": "PHASE4_INDEPENDENT_RISK_AND_AUDIT",
        "targetUTC": load(dest / "health.json").get("targetUTC"),
        "riskAgent": risk,
        "independentAuditAgent": audit,
        "decisionAuthority": {
            "canCreateSignals": False, "canExecuteOrders": False,
            "canSendAlerts": False, "canModifyProduction": False,
        },
    }
    (dest / "risk_audit.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "mode": result["mode"], "risk": risk["status"],
        "audit": audit["status"], "failedChecks": audit["failedChecks"],
        "livePermission": False,
    }))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dest", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    run(args.dest, args.revision)
