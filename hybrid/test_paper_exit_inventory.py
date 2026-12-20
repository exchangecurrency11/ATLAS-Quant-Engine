import json
import tempfile
import unittest
from pathlib import Path

from paper_exit_inventory import inventory


class PaperExitInventoryTests(unittest.TestCase):
    def _snapshot(self, target, observed, exit_record):
        return {
            "status":"VERIFIED_PAPER_OBSERVATION",
            "targetClosed1HUTC":target,
            "observedAtUTC":observed,
            "brokerOrders":False,
            "productionSystemModified":False,
            "inputSHA256":{"main":"a"*64,"1hour":"b"*64,"4hour":"c"*64,"daily":"d"*64},
            "results":{"BTCUSDT_PERP.A":{"V7_signal_filter":{
                "paperTradeExitsObservedAtThisClose":[exit_record]
            }}},
        }

    def test_keeps_valid_exit_as_hypothetical_not_fill(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            snapshots=root/"forward"/"snapshots"
            snapshots.mkdir(parents=True)
            doc=self._snapshot("2026-11-20T19:00:00Z","2026-11-20T19:15:00Z",{
                "exitKnownUTC":"2026-11-20T19:00:00Z","netRIllustrative":1.2,"side":"bullish"
            })
            (snapshots/"2026-11-20T19-00Z.json").write_text(json.dumps(doc))
            dest=root/"out"; dest.mkdir()
            result=inventory(root,dest,"a"*40)
        self.assertEqual(result["validatedHypotheticalExitCount"],1)
        record=result["records"][0]
        self.assertEqual(record["classification"],"HYPOTHETICAL_PAPER_EXIT_NOT_EXECUTED_FILL")
        self.assertFalse(record["researchDatasetEligible"])
        self.assertFalse(result["researchDatasetCreated"])


    def test_accepts_unix_second_exit_timestamps(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            snapshots=root/"forward"/"snapshots"
            snapshots.mkdir(parents=True)
            doc=self._snapshot("2026-11-20T19:00:00Z","2026-11-20T19:15:00Z",{
                "exitKnownUTC":1795201200,"netRIllustrative":0.8,"side":"bearish"
            })
            (snapshots/"2026-11-20T19-00Z.json").write_text(json.dumps(doc))
            dest=root/"out"; dest.mkdir()
            result=inventory(root,dest,"a"*40)
        self.assertEqual(result["validatedHypotheticalExitCount"],1)

    def test_rejects_unverified_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            snapshots=root/"forward"/"snapshots"
            snapshots.mkdir(parents=True)
            doc=self._snapshot("2026-11-20T19:00:00Z","2026-11-20T19:15:00Z",{
                "exitKnownUTC":"2026-11-20T19:00:00Z","netRIllustrative":1.2
            })
            doc["brokerOrders"]=True
            (snapshots/"bad.json").write_text(json.dumps(doc))
            dest=root/"out"; dest.mkdir()
            result=inventory(root,dest,"a"*40)
        self.assertEqual(result["validatedHypotheticalExitCount"],0)
        self.assertIn("live_side_effect_flags_not_false",result["rejectedEvidenceCounts"])

    def test_rejects_exit_from_different_close(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            snapshots=root/"forward"/"snapshots"
            snapshots.mkdir(parents=True)
            doc=self._snapshot("2026-11-20T19:00:00Z","2026-11-20T19:15:00Z",{
                "exitKnownUTC":"2026-11-20T18:00:00Z","netRIllustrative":1.2
            })
            (snapshots/"bad.json").write_text(json.dumps(doc))
            dest=root/"out"; dest.mkdir()
            result=inventory(root,dest,"a"*40)
        self.assertEqual(result["validatedHypotheticalExitCount"],0)
        self.assertIn("exit_timestamp_does_not_match_snapshot",result["rejectedEvidenceCounts"])


if __name__=="__main__":
    unittest.main()
