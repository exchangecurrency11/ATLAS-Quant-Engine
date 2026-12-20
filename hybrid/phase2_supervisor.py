"""Phase 2 bridge: produce one shared, versioned context for all agents."""
import argparse
import json
from pathlib import Path

from shared_memory import build_shared_memory, serialize


def run(dest, revision):
    decisions_path = dest / "agent_decisions.json"
    incidents_path = dest / "incident_memory.json"
    decisions_doc = json.loads(decisions_path.read_text(encoding="utf-8"))
    incidents_doc = json.loads(incidents_path.read_text(encoding="utf-8"))
    decisions = decisions_doc.get("supervisor", {})
    target = decisions_doc.get("targetUTC")
    if type(target) is not int:
        raise ValueError("agent decision targetUTC must be an integer")
    memory = build_shared_memory(incidents_doc, decisions, revision, target)
    (dest / "shared_memory.json").write_text(serialize(memory), encoding="utf-8")
    print(json.dumps({
        "mode": memory["mode"],
        "targetUTC": target,
        "incidentCount": len(memory["incidents"]),
        "assets": list(memory["assetSummary"]),
        "livePermission": memory["decisionContext"]["livePermission"],
    }))
    return memory


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dest", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    run(args.dest, args.revision)
