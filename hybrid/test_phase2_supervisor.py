import json
import tempfile
import unittest
from pathlib import Path
from phase2_supervisor import run


class Phase2SupervisorTests(unittest.TestCase):
    def test_writes_shared_memory_without_live_authority(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)
            (dest / "agent_decisions.json").write_text(json.dumps({
                "targetUTC": 1000,
                "supervisor": {"BTC": "RESEARCH_READY", "ETH": "HOLD_UNVERIFIED",
                               "SOL": "RESEARCH_READY"}
            }))
            (dest / "incident_memory.json").write_text(json.dumps({
                "windowHours": 48,
                "verifiedHours": {"BTC": 48, "ETH": 20, "SOL": 48},
                "incidents": [{"asset": "ETH", "reason": "volume mismatch",
                               "firstUTC": 900, "lastUTC": 1000,
                               "observations": 4, "verifiedFallbackObservations": 1,
                               "unverifiedObservations": 3}]
            }))
            result = run(dest, "d" * 40)
            written = json.loads((dest / "shared_memory.json").read_text())
            self.assertEqual(written, result)
            self.assertEqual(result["assetSummary"]["ETH"]["incidents"], 1)
            self.assertFalse(result["decisionContext"]["livePermission"])
            self.assertFalse(result["decisionContext"]["executesOrders"])

    def test_rejects_missing_target(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)
            (dest / "agent_decisions.json").write_text("{}")
            (dest / "incident_memory.json").write_text("{}")
            with self.assertRaises(ValueError):
                run(dest, "e" * 40)


if __name__ == "__main__":
    unittest.main()
