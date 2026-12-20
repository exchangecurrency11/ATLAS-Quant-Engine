import json
import tempfile
import unittest
from pathlib import Path

from learning_engine import run


class VariantLearningTests(unittest.TestCase):
    def _row(self,variant,i):
        return {"asset":("BTC","ETH","SOL")[i%3],"variant":variant,
            "watchKnownUTC":100000+i*3600,"retestKnownUTC":103600+i*3600,
            "entryOpenUTC":103600+i*3600,"exitKnownUTC":107200+i*3600,
            "side":"bullish","netRIllustrative":float(i%9-4),
            "validationStatus":"INDEPENDENTLY_REPLAYED_HYPOTHETICAL_OUTCOME",
            "learningEligible":True,"sourceRevision":"a"*40,
            "watchFeatures":{"status":"VERIFIED_POINT_IN_TIME",
                "trendAgreementScore":float(i%4),"RSI14":float(20+i),
                "volumeChangePct":float(i*2),"breakATR":float(i%7),
                "relativeVolume20":float(i%8),"ema20ExtensionATR":float(i%6)}}

    def test_missing_audit_blocks_learning(self):
        with tempfile.TemporaryDirectory() as folder:
            result=run(Path(folder))
        self.assertEqual(result["status"],"BLOCKED_NO_INDEPENDENT_AUDIT")

    def test_small_samples_are_separated_by_variant(self):
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder)
            rows=[self._row("V4_baseline",i) for i in range(20)]
            rows += [self._row("V7_signal_filter",i) for i in range(20)]
            (dest/"independent_audit.json").write_text(json.dumps({
                "mode":"INDEPENDENT_PAPER_OUTCOME_AUDIT","sourceRevision":"a"*40,
                "verifiedVariantOutcomes":rows}))
            result=run(dest)
        self.assertEqual(result["status"],"INSUFFICIENT_SAMPLE")
        self.assertEqual(result["byVariant"]["V4_baseline"]["independentlyVerifiedOutcomes"],20)
        self.assertEqual(result["byVariant"]["V7_signal_filter"]["independentlyVerifiedOutcomes"],20)
        self.assertEqual(result["byVariant"]["V7_signal_plus_retest"]["independentlyVerifiedOutcomes"],0)
        self.assertEqual(result["candidateHypotheses"],[])

    def test_rejects_non_independent_input(self):
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder)
            (dest/"independent_audit.json").write_text(json.dumps({"mode":"wrong"}))
            with self.assertRaises(ValueError):
                run(dest)


if __name__=="__main__":
    unittest.main()
