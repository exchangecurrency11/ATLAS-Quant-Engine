import unittest
from copy import deepcopy
from agent_team import audit_archive, audit_agent, repair_agent, parse_volume, epoch
from datetime import datetime,timezone

DAY="2026-12-18"
START=int(epoch(DAY+"T00:00:00Z"))
TARGET=START+2*86400
def iso(t):return datetime.fromtimestamp(t,timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def proof():
    archives={}
    for k,tf,n in (("1minute","1m",1440),("1hour","1h",24),("4hour","4h",6),("daily","1d",1)):
        archives[k]=dict(url=f"https://data.binance.vision/data/futures/um/daily/klines/ETHUSDT/{tf}/ETHUSDT-{tf}-{DAY}.zip",
                         zipSha256="a"*64,bars=n,missingInsidePackage=0,gaps=[],firstUTC=iso(START),lastCloseUTC=iso(START+86400))
    return dict(historicalEvidence=dict(dateUTC=DAY,archive=archives,
        official1H=[dict(t=START+i*3600,o=10,h=11,l=9,c=10,v=5) for i in range(24)],
        originalSHA256={k:"b"*64 for k in ("1hour","4hour","daily")},
        discrepancies=[["1hour",iso(START),"v",4,5]]))

class TestAgentTeam(unittest.TestCase):
    def test_volume_recomputed(self):
        d=parse_volume("DailyVolumeMismatch: ETH timeframe OHLCV divergence 86400 v openUTC=2026-12-18T00:00:00Z from1H=6298075.962 reported=6298118.8199998 absDiff=42.8579998044 limit=12.596151924")
        self.assertAlmostEqual(d["absoluteDifference"],42.858,places=3)
        self.assertGreater(d["absoluteDifference"],d["tolerance"])

    def test_archive_contiguous_and_aggregate(self):
        a=audit_archive(proof(),TARGET)
        self.assertEqual(a["status"],"RECORDED_PROOF_CONSISTENT")
        self.assertEqual(a["officialDailyVolume"],120)
        self.assertFalse(a["archiveBytesReverified"])

    def test_tampered_hour(self):
        d=proof()
        d["historicalEvidence"]["official1H"][0]["v"]=9
        self.assertEqual(audit_archive(d,TARGET)["status"],"PROOF_INCONSISTENT")

    def test_gap_and_future(self):
        d=proof()
        d["historicalEvidence"]["official1H"].pop()
        self.assertEqual(audit_archive(d,TARGET)["status"],"PROOF_INCONSISTENT")
        self.assertEqual(audit_archive(proof(),START)["status"],"PROOF_INCONSISTENT")

    def test_veto_does_not_change_other_assets(self):
        h={a:dict(status="READY",referenceStatus="MATCH") for a in ("BTC","ETH","SOL")}
        d=proof()
        d["historicalEvidence"]["archive"]["1minute"]["bars"]=1439
        r=audit_agent(h,{"BTC":{},"ETH":d,"SOL":{}},TARGET)
        self.assertEqual(r["ETH"]["status"],"VETO")
        self.assertEqual(r["BTC"]["status"],"PASS_RESEARCH_ONLY")
        self.assertEqual(r["SOL"]["status"],"PASS_RESEARCH_ONLY")
        self.assertFalse(r["ETH"]["livePermission"])

    def test_repair_no_automatic_writes(self):
        h={a:dict(status="READY") for a in ("BTC","ETH","SOL")}
        h["ETH"]["status"]="HOLD"
        r=repair_agent(h,{"BTC":{},"ETH":{"rejectionReason":"missing"},"SOL":{}})
        self.assertEqual(r["ETH"]["status"],"RETRY_REQUIRED")
        self.assertFalse(r["ETH"]["automaticCodeChanges"])
