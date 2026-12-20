"""Phase 2 shared-memory contract.

Rebuilds a deterministic, read-only common context from immutable paper
observation snapshots. This is intentionally not a mutable database: each
run can reproduce the same memory from the same source revision.
"""
import hashlib
import json

SCHEMA_VERSION = 1


def _event_id(asset, reason, first_utc):
    raw = "|".join((str(asset), str(reason), str(first_utc)))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_shared_memory(incident_memory, decisions, source_revision, target_utc):
    if not isinstance(incident_memory, dict) or not isinstance(decisions, dict):
        raise ValueError("memory inputs must be objects")
    incidents = incident_memory.get("incidents", [])
    if not isinstance(incidents, list):
        raise ValueError("incidents must be a list")

    normalized = []
    for item in incidents:
        if not isinstance(item, dict):
            continue
        asset = item.get("asset")
        reason = item.get("reason")
        first_utc = item.get("firstUTC")
        if asset not in ("BTC", "ETH", "SOL") or not isinstance(reason, str) or not reason:
            continue
        if type(first_utc) is not int:
            continue
        normalized.append({
            "eventId": _event_id(asset, reason, first_utc),
            "asset": asset,
            "kind": "DATA_INCIDENT",
            "reason": reason,
            "firstUTC": first_utc,
            "lastUTC": item.get("lastUTC"),
            "observations": int(item.get("observations", 0)),
            "verifiedFallbackObservations": int(item.get("verifiedFallbackObservations", 0)),
            "unverifiedObservations": int(item.get("unverifiedObservations", 0)),
        })

    normalized.sort(key=lambda x: (x["firstUTC"], x["asset"], x["eventId"]))
    counts = {
        asset: {
            "incidents": sum(x["asset"] == asset for x in normalized),
            "unverifiedObservations": sum(
                x["unverifiedObservations"] for x in normalized if x["asset"] == asset
            ),
            "verifiedFallbackObservations": sum(
                x["verifiedFallbackObservations"] for x in normalized if x["asset"] == asset
            ),
            "supervisorDecision": decisions.get(asset, "NO_DECISION"),
        }
        for asset in ("BTC", "ETH", "SOL")
    }
    return {
        "schemaVersion": SCHEMA_VERSION,
        "mode": "RECONSTRUCTIBLE_READ_ONLY_SHARED_MEMORY",
        "targetUTC": target_utc,
        "sourceRevision": source_revision,
        "provenance": {
            "source": "immutable V7 paper observation snapshots",
            "windowHours": incident_memory.get("windowHours"),
            "verifiedHours": incident_memory.get("verifiedHours", {}),
            "mutable": False,
            "rebuildable": True,
        },
        "assetSummary": counts,
        "incidents": normalized,
        "decisionContext": {
            "productionChanged": False,
            "sendsAlerts": False,
            "executesOrders": False,
            "livePermission": False,
        },
    }


def serialize(memory):
    return json.dumps(memory, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
