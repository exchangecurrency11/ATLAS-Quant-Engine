"""The Dec 18 2026 stall: V7 recovered a past-day volume mismatch, V9.x did not."""
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_eth_v7_hourly_observer import TARGET, NOW, raw_feed, eth
import eth_verified_source as src

FULL_ZIP = {"zipSha256": "0" * 64}


def mismatched(tf="daily", index=-2, value="2401"):
    feed = copy.deepcopy(raw_feed())
    feed[tf][0][index][5] = value
    return feed


def archive_for(start, broken=False):
    def chunk(entry, step):
        rows = [dict(t=t, o=100, h=101, l=99, c=100, v=100 * step / 3600)
                for t in range(start, start + 86400, step)]
        if broken and step == 60:
            rows[0]["h"] = 102
        return entry, rows, dict(FULL_ZIP)
    return chunk


def feed_patch(feed):
    return patch.object(src, "coinalyze_klines",
                        side_effect=lambda tf, *a: feed[tf])


class VerifiedSource(unittest.TestCase):
    def test_healthy_source_never_reads_archive(self):
        feed = raw_feed()
        with feed_patch(feed), patch("eth_archive_pipeline.verify_chunk",
                                     side_effect=AssertionError()):
            raw, recovery = src.load_verified_eth_sources(TARGET, NOW, "k")
        self.assertIsNone(recovery)
        self.assertEqual(raw, feed)

    def test_past_day_volume_mismatch_recovers_with_evidence(self):
        feed = mismatched()
        start = feed["daily"][0][-2][0] // 1000
        with feed_patch(feed), patch("eth_archive_pipeline.verify_chunk",
                                     side_effect=archive_for(start)):
            raw, recovery = src.load_verified_eth_sources(TARGET, NOW, "k")
        eth.validate_sources(raw, TARGET, NOW)
        self.assertEqual(recovery["dateUTC"], eth.iso(start)[:10])
        self.assertGreater(recovery["discrepancyCount"], 0)

    def test_other_mismatches_and_bad_archive_still_refuse(self):
        with feed_patch(mismatched("4hour", -1, "401")), patch(
                "eth_archive_pipeline.verify_chunk", side_effect=AssertionError()):
            with self.assertRaisesRegex(ValueError, "14400 v"):
                src.load_verified_eth_sources(TARGET, NOW, "k")
        feed = mismatched()
        start = feed["daily"][0][-2][0] // 1000
        with feed_patch(feed), patch("eth_archive_pipeline.verify_chunk",
                                     side_effect=archive_for(start, broken=True)):
            with self.assertRaisesRegex(ValueError, "minute conflict"):
                src.load_verified_eth_sources(TARGET, NOW, "k")

    def test_v7_to_v91_whole_run_during_mismatch(self):
        import v91_eth_prospective_retest as v91
        from v91_prospective_retest import path_at
        feed = mismatched()
        start = feed["daily"][0][-2][0] // 1000
        with tempfile.TemporaryDirectory() as d, \
             patch.dict(os.environ, {"ETH_V7_COINALYZE_API_KEY": "k"}), \
             patch("eth_archive_pipeline.verify_chunk",
                   side_effect=archive_for(start)), \
             patch.object(eth, "coinalyze_klines",
                          side_effect=lambda tf, *a: feed[tf]), \
             patch.object(eth, "public_klines",
                          side_effect=RuntimeError("BINANCE_USDM_HTTP_451")), \
             feed_patch(feed):
            v7 = path_at(Path(d) / "v7", TARGET)
            saved = eth.run(v7, Path(d) / "r.md", TARGET, NOW)
            self.assertEqual(saved["status"], "VERIFIED_PAPER_OBSERVATION")
            argv = ["x", "--v7-dir", str(v7.parent), "--out", d + "/out",
                    "--score", d + "/score.json", "--now", str(NOW)]
            with patch.object(sys, "argv", argv):
                v91.main()
            snap = json.loads(path_at(Path(d) / "out", TARGET).read_text())
            self.assertTrue(snap["verifiedSourceAndExactV7Replay"])
            self.assertTrue(snap["noBrokerOrders"])
            self.assertIn("historicalDayRecovery", snap)
