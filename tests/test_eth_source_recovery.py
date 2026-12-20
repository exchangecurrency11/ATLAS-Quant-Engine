import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from test_eth_v7_hourly_observer import TARGET, NOW, raw_feed, eth


class Recovery(unittest.TestCase):
    def observe(self, primary, backup):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"ETH_V7_COINALYZE_API_KEY":"dummy"}), patch.object(
                eth,"coinalyze_klines",side_effect=lambda tf,*args:primary[tf]), patch.object(
                eth,"public_klines",side_effect=backup) as fetch:
            result=eth.run(Path(folder)/"a.json",Path(folder)/"a.md",TARGET,NOW)
            return result, fetch.call_count

    def test_no_backup_when_healthy(self):
        result,n=self.observe(raw_feed(),AssertionError())
        self.assertEqual(n,0)
        self.assertNotIn("primaryFailure",result)
        self.assertEqual(result["status"],"VERIFIED_PAPER_OBSERVATION")

    def test_volume_fallback(self):
        bad=raw_feed()
        bad["daily"][0][-5][5]="2401"
        backup=[(rows,"official-"+tf) for tf,(rows,_) in raw_feed().items()]
        r,n=self.observe(bad,backup)
        self.assertEqual(n,3)
        self.assertIn("86400 v openUTC=",r["primaryFailure"])
        self.assertIn("absDiff=1 ",r["primaryFailure"])
        self.assertEqual(r["status"],"VERIFIED_PAPER_OBSERVATION")
        self.assertTrue(all(v.startswith("official-") for v in r["sourceSHA256"].values()))
        self.assertEqual(len(r["closedDailyOHLCV"]),250)
        for tf,row in r["marketContext"][eth.RESEARCH_PAIR]["timeframes"].items():
            self.assertEqual(eth.iso(row["structureData"]["lastCloseTimeUTC"]),row["closeTimeUTC"])

    def test_two_rejections(self):
        bad=raw_feed()
        bad["4hour"][0][-1][5]="401"
        for fallback in (RuntimeError("BINANCE_USDM_HTTP_451"),list(bad.values())):
            r,_=self.observe(bad,fallback)
            self.assertIn("14400 v",r["primaryFailure"])
            self.assertEqual(r["status"],"SOURCE_UNAVAILABLE_NO_SIGNAL")
            self.assertFalse(r["paperForwardObservation"])
            self.assertNotIn("marketContext",r)
