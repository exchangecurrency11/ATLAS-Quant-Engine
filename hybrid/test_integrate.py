import math
import unittest
from integrate import correlate, metrics, signal_audit, HOUR, VARIANTS

T=1797782400
def obs(c):
    return {"frames":{"1H":{"open":c,"high":c,"low":c,"close":c,"volume":1}},
            "variants":{},"observedUTC":T+900}

class TestIntegration(unittest.TestCase):
    def test_correlation_and_gap(self):
        a={T-i*HOUR:obs(100+(i%5)**2+i) for i in range(30)}
        b={t:obs(x["frames"]["1H"]["close"]*2) for t,x in a.items()}
        h={"BTC":a,"ETH":b,"SOL":{}}
        self.assertAlmostEqual(correlate(h,T,30)["BTC-ETH"]["pearson"],1)
        del b[T-4*HOUR]
        self.assertEqual(correlate(h,T,30)["BTC-ETH"]["pairedReturns"],27)
        self.assertIsNone(correlate(h,T,30)["BTC-SOL"]["pearson"])
    def test_exit_audit(self):
        e=dict(side="bearish",watchKnownUTC=T-4*HOUR,retestKnownUTC=T-3*HOUR,
               entryOpenUTC=T-2*HOUR,exitKnownUTC=T,netRIllustrative=-1,feeSlippageAssumptionBpsPerSide=9)
        row={"paperTradeExitsObservedAtThisClose":[e,e]}
        h={T:{"variants":{v:row for v in VARIANTS}}}
        m=metrics(h,T,2)[VARIANTS[0]]
        self.assertEqual(m["observedExitCount"],1)
        self.assertEqual(m["netIllustrativeR"],-1)
        self.assertFalse(m["completeCoverage"])
        e2=dict(e,netRIllustrative=1)
        row["paperTradeExitsObservedAtThisClose"].append(e2)
        self.assertEqual(metrics(h,T,2)[VARIANTS[0]]["observedExitCount"],0)
    def test_unavailable_signal(self):
        self.assertEqual(signal_audit({},{"status":"READY"},T)["status"],"UNAVAILABLE")
        h={T:obs(10)}
        d={"status":"READY","frames":{"1H":{"OHLCV":obs(11)["frames"]["1H"]}}}
        self.assertEqual(signal_audit(h,d,T)["status"],"SOURCE_DIVERGENCE")
        d["frames"]["1H"]["OHLCV"]=obs(10)["frames"]["1H"]
        self.assertEqual(signal_audit(h,d,T)["status"],"VERIFIED_PAPER_CONTEXT_ONLY")
