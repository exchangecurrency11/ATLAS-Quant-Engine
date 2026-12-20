"""Versioned, auditable message contract for the twelve ATLAS specialist roles."""
import hashlib
import json
import time
import uuid

SCHEMA_VERSION = 1
AGENTS = (
    "data", "health", "repair", "smc", "trend", "macro",
    "research", "backtest", "optimizer", "risk", "audit", "supervisor",
)
GROUPS = {
    "data": ("data", "health", "repair"),
    "analysis": ("smc", "trend", "macro"),
    "research": ("research", "backtest", "optimizer"),
    "governance": ("risk", "audit", "supervisor"),
}


def make_message(sender, recipient, asset, timeframe, message_type, findings,
                 evidence=None, limitations=None, correlation_id=None):
    if sender not in AGENTS or recipient not in AGENTS:
        raise ValueError("unknown agent")
    if asset not in ("BTC", "ETH", "SOL", "ALL"):
        raise ValueError("invalid asset")
    if timeframe not in ("1H", "4H", "1D", "1W", "1M", "MULTI", "NA"):
        raise ValueError("invalid timeframe")
    if not isinstance(findings, dict):
        raise ValueError("findings must be an object")
    evidence = evidence or []
    limitations = limitations or []
    if not isinstance(evidence, list) or not isinstance(limitations, list):
        raise ValueError("evidence and limitations must be lists")
    body = {
        "schemaVersion": SCHEMA_VERSION,
        "messageId": str(uuid.uuid4()),
        "correlationId": correlation_id or str(uuid.uuid4()),
        "createdAtUTC": int(time.time()),
        "sender": sender, "recipient": recipient,
        "asset": asset, "timeframe": timeframe,
        "type": message_type,
        "findings": findings,
        "evidence": evidence,
        "limitations": limitations,
    }
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False, allow_nan=False)
    body["contentSha256"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return body


def validate_message(message):
    if not isinstance(message, dict) or message.get("schemaVersion") != SCHEMA_VERSION:
        return False
    required = ("messageId", "correlationId", "createdAtUTC", "sender", "recipient",
                "asset", "timeframe", "type", "findings", "evidence", "limitations",
                "contentSha256")
    if any(key not in message for key in required):
        return False
    if message["sender"] not in AGENTS or message["recipient"] not in AGENTS:
        return False
    digest = message["contentSha256"]
    body = {k: v for k, v in message.items() if k != "contentSha256"}
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest() == digest
