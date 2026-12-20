import json
import tempfile
import unittest
from pathlib import Path

from paper_outcome_review import review


class PaperOutcomeReviewTests(unittest.TestCase):
    def test_deduplicates_variant_copies_and_keeps_small_sample_blocked(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            inventory={
                "mode":"IMMUTABLE_PAPER_EXIT_INVENTORY","sourceRevision":"a"*40,
                "records":[
                    {"asset":"SOL","variant":v,"rawExitRecord":{
                        "watchKnownUTC":1794085200,"retestKnownUTC":1794103200,
                        "entryOpenUTC":1794103200,"exitKnownUTC":1794139200,
                        "side":"bearish","realizedR":-1.0,"netRIllustrative":-1.24,
                        "exitReason":"STOP_FIRST_OR_AFTER_TP","feeSlippageAssumptionBpsPerSide":9
                    },"snapshotPath":"forward/snapshots/exit.json"}
                    for v in ("V4_baseline","V7_signal_filter","V7_signal_plus_retest")
                ]
            }
            inv=root/"inventory.json"; inv.write_text(json.dumps(inventory))
            out=root/"review.json"
            result=review(root,inv,out)
        self.assertEqual(result["rawVariantExitRecords"],3)
        self.assertEqual(result["uniqueHypotheticalOutcomes"],1)
        self.assertEqual(len(result["outcomes"][0]["variants"]),3)
        self.assertEqual(result["learningStatus"],"INSUFFICIENT_SAMPLE_FOR_PATTERN_CLAIMS")
        self.assertFalse(result["productionChange"])

    def test_rejects_non_immutable_inventory(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            inv=root/"inventory.json"; inv.write_text(json.dumps({"mode":"wrong"}))
            with self.assertRaises(ValueError):
                review(root,inv,root/"out.json")


if __name__=="__main__":
    unittest.main()
