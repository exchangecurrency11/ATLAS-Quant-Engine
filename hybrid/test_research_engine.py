import json
import tempfile
import unittest
from pathlib import Path

from research_engine import research_agent, backtest_agent, optimizer_agent, run


class Phase5Tests(unittest.TestCase):
    def make_dataset(self, dest, revision, count=100):
        rows=[]
        for i in range(count):
            score=i%4
            rows.append({
                "asset":("BTC","ETH","SOL")[i%3],
                "entryAtUTC":1000+i*3600,"closedAtUTC":4600+i*3600,
                "side":"LONG" if i%2==0 else "SHORT",
                "entryPrice":100.0,
                "exitPrice":101.0 if score>=2 else 99.9,
                "trendAgreementScore":score,
                "feeBps":2.0,"slippageBps":1.0,"fundingBps":0.0
            })
        (dest/"research_dataset.json").write_text(json.dumps({
            "schemaVersion":1,"datasetId":"synthetic-test-only",
            "sourceRevision":revision,"closedTrades":rows
        }))

    def test_missing_dataset_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder)
            result=backtest_agent(dest,"a"*40)
        self.assertEqual(result["status"],"BLOCKED_INSUFFICIENT_VERIFIED_DATA")

    def test_context_conflict_alone_cannot_create_transaction_hypothesis(self):
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder)
            (dest/"analysis_agents.json").write_text(json.dumps({
                "trendAgent":{"BTC":{"alignment":"CONFLICT"}}
            }))
            result=research_agent(dest)
        self.assertEqual(result["status"],"NO_HYPOTHESIS_INSUFFICIENT_VERIFIED_OUTCOMES")
        self.assertEqual(result["hypotheses"],[])

    def test_research_hypothesis_requires_independent_learning_candidate(self):
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder)
            revision="a"*40
            (dest/"independent_audit.json").write_text(json.dumps({
                "mode":"INDEPENDENT_PAPER_OUTCOME_AUDIT","sourceRevision":revision,
                "byVariant":{"V7_signal_filter":{"independentlyReplayedOutcomes":50}}
            }))
            (dest/"learning_review.json").write_text(json.dumps({
                "mode":"VARIANT_ISOLATED_PAPER_LEARNING","sourceRevision":revision,
                "status":"CANDIDATES_FOR_FUTURE_PAPER_TEST",
                "byVariant":{"V7_signal_filter":{"independentlyVerifiedOutcomes":50}},
                "candidateHypotheses":[{
                    "variant":"V7_signal_filter","feature":"RSI14",
                    "trainingSpearmanRho":0.4,"validationSpearmanRho":0.35,
                    "status":"EXPLORATORY_CANDIDATE_NOT_A_STRATEGY_RULE",
                    "requiredNextStep":"Future paper-forward test"
                }]
            }))
            result=research_agent(dest)
        self.assertEqual(result["status"],"CANDIDATES_CREATED")
        self.assertEqual(result["hypotheses"][0]["status"],"CANDIDATE_UNTESTED")
        self.assertFalse(result["hypotheses"][0]["productionChange"])

    def test_event_replay_has_chronological_holdout(self):
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder)
            revision="a"*40
            self.make_dataset(dest,revision)
            result=backtest_agent(dest,revision)
        self.assertEqual(result["status"],"REPLAY_COMPLETE")
        self.assertEqual(result["chronologicalSplit"],{"train":60,"validation":20,"holdout":20})
        self.assertEqual(result["holdout"]["baseline"]["trades"],20)

    def test_optimizer_never_changes_production(self):
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder)
            revision="a"*40
            self.make_dataset(dest,revision)
            backtest=backtest_agent(dest,revision)
            result=optimizer_agent(dest,backtest)
        self.assertFalse(result["productionChange"])
        self.assertIn(result["status"],("HOLDOUT_IMPROVEMENT_OBSERVED","REJECTED_OR_INCONCLUSIVE"))


    def test_research_reports_paper_outcome_inventory_without_promoting_it(self):
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder)
            (dest/"paper_exit_inventory.json").write_text(json.dumps({
                "mode":"IMMUTABLE_PAPER_EXIT_INVENTORY",
                "validatedHypotheticalExitCount":3,
                "countsByAssetAndVariant":{"BTC":{"V4_baseline":1},"ETH":{},"SOL":{}},
                "researchDatasetCreated":False
            }))
            result=research_agent(dest)
        self.assertEqual(result["paperOutcomeEvidence"]["validatedHypotheticalExitCount"],3)
        self.assertFalse(result["paperOutcomeEvidence"]["researchDatasetCreated"])

    def test_full_pipeline_without_dataset_stays_blocked(self):
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder)
            (dest/"analysis_agents.json").write_text(json.dumps({"trendAgent":{}}))
            result=run(dest,"a"*40)
        self.assertEqual(result["backtest"],"BLOCKED_INSUFFICIENT_VERIFIED_DATA")
        self.assertEqual(result["optimizer"],"BLOCKED_UNTIL_BACKTEST_VALID")


if __name__=="__main__":
    unittest.main()
