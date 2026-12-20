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


if __name__=="__main__":
    unittest.main()
