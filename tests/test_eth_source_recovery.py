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

    def test_archive_independent_day(self):
        bad=raw_feed()
        bad["daily"][0][-2][5]="2401"
        start=bad["daily"][0][-2][0]//1000
        def archive(entry,step):
            rows=[dict(t=t,o=100,h=101,l=99,c=100,v=100*step/3600)
                  for t in range(start,start+86400,step)]
            return entry, rows, {}
        with patch("eth_archive_pipeline.verify_chunk",side_effect=archive):
            result,_=self.observe(bad,RuntimeError("BINANCE_USDM_HTTP_451"))
            self.assertTrue(result["paperForwardObservation"])
            self.assertIn("historicalEvidence",result)
            self.assertEqual(bad["daily"][0][-2][5],"2401")
            bad["1hour"][0][-45][2]="102"
            _,proof=eth.verify_past_day(bad,start,TARGET,NOW)
            self.assertEqual(proof["discrepancies"][0][2],"h")
        def corrupt(entry,step):
            _,rows,meta=archive(entry,step)
            if step==60:
                rows[0]["h"]=102
            return entry,rows,meta
        with patch("eth_archive_pipeline.verify_chunk",side_effect=corrupt):
            with self.assertRaisesRegex(ValueError,"minute conflict"):
                eth.verify_past_day(bad,start,TARGET,NOW)
        with patch("eth_archive_pipeline.verify_chunk",side_effect=ValueError("CHECKSUM mismatch")):
            result,_=self.observe(bad,RuntimeError("BINANCE_USDM_HTTP_451"))
            self.assertFalse(result["paperForwardObservation"])
        with self.assertRaisesRegex(ValueError,"precede"):
            eth.verify_past_day(bad,TARGET//86400*86400,TARGET,NOW)
