import json
import tempfile
import unittest
from pathlib import Path

from learning_engine import run


class LearningEngineTests(unittest.TestCase):
    def test_small_sample_does_not_claim_a_pattern(self):
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder)
            rows=[{"netRIllustrative":float(i),"watchFeatures":{"status":"VERIFIED_POINT_IN_TIME"}} for i in range(7)]
            (dest/"paper_outcome_review.json").write_text(json.dumps({"sourceRevision":"a"*40,"outcomes":rows}))
            result=run(dest)
        self.assertEqual(result["status"],"INSUFFICIENT_SAMPLE")
        self.assertEqual(result["candidateHypotheses"],[])

    def test_predeclared_association_is_only_an_untested_candidate(self):
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder)
            rows=[]
            for i in range(30):
                event={"RSI14":20+i,"volumeChangePct":i*2,
                       "v7Quality":{"features":{"breakATR":i+1,"relativeVolume20":i+1,
                                                   "ema20ExtensionATR":i+1}}}
                rows.append({"netRIllustrative":float(i),
                    "watchFeatures":{"status":"VERIFIED_POINT_IN_TIME","trendAgreementScore":i%4,
                                     "variantWatchEvents":{"V7_signal_filter":event}}})
            (dest/"paper_outcome_review.json").write_text(json.dumps({"sourceRevision":"a"*40,"outcomes":rows}))
            result=run(dest)
        self.assertEqual(result["status"],"CANDIDATES_FOR_FUTURE_TEST")
        self.assertTrue(all(x["status"]=="CANDIDATE_UNTESTED" for x in result["candidateHypotheses"]))
        self.assertFalse(result["productionChange"])


if __name__=="__main__":
    unittest.main()
