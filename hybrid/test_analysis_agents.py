import json
import tempfile
import unittest
from pathlib import Path

from analysis_agents import macro_agent, run, smc_agent, trend_agent


def asset_doc():
    return {
        "status": "READY",
        "frames": {
            "Daily": {"closeUTC": "2026-12-20T00:00:00Z",
                      "indicators": {"EMA20": 3, "EMA50": 2, "EMA200": 1, "RSI14": 60, "MACDHistogram": 1},
                      "structureEvents": [{"event": "BOS", "direction": "bullish", "at": 100, "brokenLevel": 10}]},
            "4H": {"closeUTC": "2026-12-20T12:00:00Z",
                   "indicators": {"EMA20": 3, "EMA50": 2, "EMA200": 1, "RSI14": 55, "MACDHistogram": 2},
                   "structureEvents": [{"event": "CHoCH", "direction": "bullish", "at": 200, "brokenLevel": 11}]},
            "1H": {"closeUTC": "2026-12-20T15:00:00Z",
                   "indicators": {"EMA20": 3, "EMA50": 2, "EMA200": 1, "RSI14": 58, "MACDHistogram": 3},
                   "structureEvents": [{"event": "BOS", "direction": "bullish", "at": 300, "brokenLevel": 12}]},
        },
    }


class AnalysisAgentTests(unittest.TestCase):
    def test_smc_reports_only_recorded_structure(self):
        result = smc_agent(asset_doc())
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["crossTimeframeStructure"], "ALIGNED")
        self.assertEqual(result["timeframes"]["1H"]["latestEvent"]["event"], "BOS")
        self.assertEqual(result["timeframes"]["1H"]["orderBlocks"], "NOT_PROVIDED_BY_VALIDATED_INPUT")

    def test_trend_alignment_is_context_not_signal(self):
        result = trend_agent(asset_doc())
        self.assertEqual(result["alignment"], "BULLISH")
        self.assertFalse(result["tradeSignal"])

    def test_missing_macro_is_unknown_not_neutral(self):
        with tempfile.TemporaryDirectory() as folder:
            result = macro_agent(Path(folder), 1000)
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertEqual(result["bias"], "UNKNOWN")

    def test_rejects_future_macro_context(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "macro_context.json"
            path.write_text(json.dumps({"asOfUTC": 1001, "sources": ["source"], "observations": ["x"]}))
            result = macro_agent(Path(folder), 1000)
        self.assertEqual(result["status"], "REJECTED")

    def test_phase3_artifact_is_written_without_authority(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)
            (dest / "health.json").write_text(json.dumps({"targetUTC": 1000}))
            for asset in ("BTC", "ETH", "SOL"):
                (dest / (asset + ".json")).write_text(json.dumps(asset_doc()))
            result = run(dest)
            written = json.loads((dest / "analysis_agents.json").read_text())
        self.assertEqual(written, result)
        self.assertFalse(result["decisionAuthority"]["createsTradeSignals"])
        self.assertFalse(result["decisionAuthority"]["productionChanged"])


if __name__ == "__main__":
    unittest.main()
