import unittest
from shared_memory import build_shared_memory, serialize


class SharedMemoryTests(unittest.TestCase):
    def test_rebuildable_provenance_and_decision_context(self):
        incidents = {
            "windowHours": 48,
            "verifiedHours": {"BTC": 48, "ETH": 46, "SOL": 47},
            "incidents": [
                {"asset": "ETH", "reason": "volume mismatch", "firstUTC": 100,
                 "lastUTC": 200, "observations": 3,
                 "verifiedFallbackObservations": 1, "unverifiedObservations": 2},
                {"asset": "BTC", "reason": "temporary source timeout", "firstUTC": 150,
                 "lastUTC": 150, "observations": 1,
                 "verifiedFallbackObservations": 0, "unverifiedObservations": 1},
                {"asset": "UNKNOWN", "reason": "ignore", "firstUTC": 1},
                {"asset": "SOL", "reason": "", "firstUTC": 2},
            ],
        }
        decisions = {"BTC": "RESEARCH_READY", "ETH": "HOLD_UNVERIFIED",
                     "SOL": "RESEARCH_READY"}
        result = build_shared_memory(incidents, decisions, "a" * 40, 250)
        self.assertEqual(result["mode"], "RECONSTRUCTIBLE_READ_ONLY_SHARED_MEMORY")
        self.assertFalse(result["provenance"]["mutable"])
        self.assertTrue(result["provenance"]["rebuildable"])
        self.assertEqual(len(result["incidents"]), 2)
        self.assertEqual(result["assetSummary"]["ETH"]["unverifiedObservations"], 2)
        self.assertEqual(result["assetSummary"]["ETH"]["supervisorDecision"], "HOLD_UNVERIFIED")
        self.assertFalse(result["decisionContext"]["livePermission"])
        self.assertEqual(serialize(result), serialize(result))

    def test_stable_event_identity(self):
        base = {"windowHours": 48, "incidents": [
            {"asset": "SOL", "reason": "gap", "firstUTC": 123, "lastUTC": 456,
             "observations": 2, "verifiedFallbackObservations": 1,
             "unverifiedObservations": 1}
        ]}
        a = build_shared_memory(base, {}, "b" * 40, 500)
        b = build_shared_memory(base, {}, "b" * 40, 500)
        self.assertEqual(a["incidents"][0]["eventId"], b["incidents"][0]["eventId"])

    def test_rejects_invalid_input(self):
        with self.assertRaises(ValueError):
            build_shared_memory([], {}, "c" * 40, 500)


if __name__ == "__main__":
    unittest.main()
