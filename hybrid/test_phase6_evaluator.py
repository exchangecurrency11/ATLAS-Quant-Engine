import json
import tempfile
import unittest
from pathlib import Path

from phase6_evaluator import evaluate


class Phase6Tests(unittest.TestCase):
    def test_missing_evidence_blocks_promotion(self):
        with tempfile.TemporaryDirectory() as folder:
            result=evaluate(Path(folder))
        self.assertEqual(result["status"],"BLOCKED")
        self.assertFalse(result["decisionAuthority"]["merge"])
        self.assertFalse(result["decisionAuthority"]["productionChange"])
        self.assertFalse(result["checks"]["repeated_valid_shadow_runs"])


if __name__=="__main__":
    unittest.main()
