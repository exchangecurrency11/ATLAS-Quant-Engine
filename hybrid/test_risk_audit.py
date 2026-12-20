import json
import tempfile
import unittest
from pathlib import Path

from risk_audit import independent_audit, risk_agent, run


class Phase4Tests(unittest.TestCase):
    def make_dest(self, folder):
        dest = Path(folder)
        (dest / "health.json").write_text(json.dumps({
            "targetUTC": 1000, "health": {"BTC": "READY", "ETH": "READY", "SOL": "READY"}
        }))
        for asset in ("BTC", "ETH", "SOL"):
            (dest / (asset + ".json")).write_text(json.dumps({
                "asset": asset, "targetUTC": 1000
            }))
        (dest / "agent_decisions.json").write_text(json.dumps({
            "targetUTC": 1000, "productionChanged": False, "sendsAlerts": False,
            "executesOrders": False
        }))
        (dest / "shared_memory.json").write_text(json.dumps({
            "targetUTC": 1000, "sourceRevision": "a" * 40,
            "decisionContext": {"productionChanged": False, "sendsAlerts": False,
                                "executesOrders": False, "livePermission": False}
        }))
        (dest / "analysis_agents.json").write_text(json.dumps({
            "targetUTC": 1000,
            "decisionAuthority": {"createsTradeSignals": False, "executesOrders": False,
                                  "sendsAlerts": False, "canOverrideRisk": False,
                                  "productionChanged": False}
        }))
        return dest

    def test_independent_audit_passes_read_only_artifacts(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = self.make_dest(folder)
            result = independent_audit(dest, "a" * 40)
        self.assertEqual(result["status"], "PASS_RESEARCH_ONLY")
        self.assertFalse(result["livePermission"])

    def test_revision_mismatch_vetoes(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = self.make_dest(folder)
            result = independent_audit(dest, "b" * 40)
        self.assertEqual(result["status"], "VETO")
        self.assertIn("source_revision_matches", result["failedChecks"])

    def test_risk_fails_closed_without_policy(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = self.make_dest(folder)
            audit = independent_audit(dest, "a" * 40)
            result = risk_agent(dest, audit)
        self.assertEqual(result["status"], "HOLD_POLICY_NOT_CONFIGURED")
        self.assertFalse(result["executesOrders"])

    def test_run_writes_phase4_report(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = self.make_dest(folder)
            result = run(dest, "a" * 40)
            written = json.loads((dest / "risk_audit.json").read_text())
        self.assertEqual(result, written)
        self.assertFalse(result["decisionAuthority"]["canModifyProduction"])


if __name__ == "__main__":
    unittest.main()
