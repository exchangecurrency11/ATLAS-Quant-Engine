import json
import tempfile
import unittest
from pathlib import Path

from agent_protocol import AGENTS, make_message, validate_message
from shared_memory_store import SharedMemoryStore
from agent_orchestrator import run


class AgentProtocolTests(unittest.TestCase):
    def test_all_twelve_roles_registered(self):
        self.assertEqual(len(AGENTS), 12)
        self.assertEqual(len(set(AGENTS)), 12)

    def test_message_hash_and_tamper_detection(self):
        msg=make_message("smc","trend","ETH","4H","REVIEW",{"bias":"bearish"})
        self.assertTrue(validate_message(msg))
        msg["findings"]["bias"]="bullish"
        self.assertFalse(validate_message(msg))

    def test_reject_unknown_agent(self):
        with self.assertRaises(ValueError):
            make_message("unknown","trend","ETH","4H","REVIEW",{})


class SharedMemoryStoreTests(unittest.TestCase):
    def test_persistent_append_only_history_and_export(self):
        with tempfile.TemporaryDirectory() as folder:
            db=Path(folder)/"memory.sqlite3"
            store=SharedMemoryStore(db)
            store.begin_run("r1",1000,"a"*40,1001)
            digest=store.append("r1","finding","smc","ETH",{"bias":"bearish"},1002)
            reopened=SharedMemoryStore(db)
            history=reopened.history(agent="smc",asset="ETH")
            self.assertEqual(len(history),1)
            self.assertEqual(history[0]["payloadSha256"],digest)
            exported=Path(folder)/"export.json"
            doc=reopened.export_json(exported)
            self.assertEqual(len(doc["events"]),1)
            self.assertTrue(exported.exists())


class OrchestratorIntegrationTests(unittest.TestCase):
    def fixture(self, root):
        dest=root/"snapshot"
        dest.mkdir()
        target=1000
        (dest/"health.json").write_text(json.dumps({
            "targetUTC":target,"health":{"BTC":"READY","ETH":"READY","SOL":"READY"}
        }))
        (dest/"shared_memory.json").write_text(json.dumps({
            "targetUTC":target,"sourceRevision":"a"*40,
            "decisionContext":{"productionChanged":False,"sendsAlerts":False,
                "executesOrders":False,"livePermission":False}
        }))
        phase1={
            "targetUTC":target,"productionChanged":False,"sendsAlerts":False,"executesOrders":False,
            "healthAgent":{},"repairAgent":{},"auditAgent":{}
        }
        for asset in ("BTC","ETH","SOL"):
            phase1["healthAgent"][asset]={"status":"READY","referenceStatus":"MATCH"}
            phase1["repairAgent"][asset]={"status":"NO_KNOWN_REPAIR_NEEDED","suggestedAction":"Continue"}
            (dest/(asset+".json")).write_text(json.dumps({
                "asset":asset,"targetUTC":target,"status":"READY","frames":{
                    tf:{"closeUTC":str(target),"indicators":{
                        "EMA20":3,"EMA50":2,"EMA200":1,"RSI14":55,"MACDHistogram":1
                    },"structureEvents":[{"event":"BOS","direction":"bullish","at":1,"brokenLevel":1}]}
                    for tf in ("Daily","4H","1H")
                }
            }))
        (dest/"agent_decisions.json").write_text(json.dumps(phase1))
        return dest

    def test_full_run_routes_reviews_and_holds_safely(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            dest=self.fixture(root)
            db=root/"persistent"/"agent_memory.sqlite3"
            report=run(dest,"a"*40,db)
            events=SharedMemoryStore(db).history(limit=200)
        self.assertEqual(len(report["agents"]),12)
        self.assertGreaterEqual(report["messagesAccepted"],25)
        self.assertEqual(report["supervisorDecision"],"HOLD")
        self.assertIn("macro",report["incompleteRoles"])\n        self.assertNotIn("research",report["incompleteRoles"])
        self.assertFalse(report["decisionAuthority"]["livePermission"])
        self.assertTrue(any(e["eventType"]=="agent_message" for e in events))
        self.assertTrue(any(e["agent"]=="supervisor" for e in events))


if __name__=="__main__":
    unittest.main()
