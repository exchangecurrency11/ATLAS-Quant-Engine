import unittest
from shadow import ASSETS, PERIODS, build, epoch

T = int(epoch("2026-12-20T15:00:00Z"))


class ShadowTest(unittest.TestCase):
    def setUp(self):
        self.d = {"prices":{"checkedAtUTC":T,"results":[]}, "structures":{"results":[]}}
        self.eth = {"symbol":"ETHUSDT_PERP.A","status":"VERIFIED_PAPER_OBSERVATION",
                    "paperForwardObservation":True,"targetClosed1HUTC":T,"observedAtUTC":T+900,
                    "sourceSHA256":dict.fromkeys(PERIODS,"a"*64),
                    "crossTimeframeOHLCVVerifiedLast5":{"1H_matches_4H":5,"1H_matches_daily":5},
                    "marketContext":{"ETHUSDT_PERP.A":{"timeframes":{}}}}
        self.d["eth"] = self.eth
        for a in ASSETS:
            for tf,(_,secs) in PERIODS.items():
                end = T//secs*secs
                ids = dict(symbol=a+"USDT_PERP.A",interval=tf,status="READY")
                st = dict(**ids,lastCloseTimeUTC=end,structure=[])
                r = dict(**ids,closeTimeUTC=end,candle=dict(open=2,high=3,low=1,close=2,volume=5),
                         indicators=dict(RSI14=50,EMA20=2,EMA50=2,EMA200=2,MACDHistogram=0))
                if a == "ETH":
                    self.eth["marketContext"][ids["symbol"]]["timeframes"][tf]=dict(**r,structureData=st)
                else:
                    self.d["prices"]["results"].append(r)
                    self.d["structures"]["results"].append(st)

    def check(self,*expected):
        report, assets = build(self.d,T)
        self.assertEqual(list(assets),list(expected))
        self.assertEqual(len(report["availablePairs"]),len(expected)*(len(expected)-1)//2)

    def test_reference_missing(self):
        self.check(*ASSETS)

    def test_eth_absent(self):
        del self.d["eth"]
        self.check("BTC","SOL")

    def test_invalid_btc(self):
        self.d["prices"]["results"][0]["candle"]["volume"]=-1
        self.check("ETH","SOL")

    def test_stale_sol(self):
        self.d["structures"]["results"][-1]["lastCloseTimeUTC"]-=86400
        self.check("BTC","ETH")

    def test_bad_eth_evidence(self):
        self.eth["crossTimeframeOHLCVVerifiedLast5"]["1H_matches_daily"]=4
        self.check("BTC","SOL")

    def test_main_failure(self):
        del self.d["prices"]
        self.check("ETH")

    def test_duplicate(self):
        rows=self.d["prices"]["results"]
        rows.append(rows[0])
        self.check("ETH","SOL")

    def test_v9_comparison(self):
        from copy import deepcopy
        reference = {"status":"V9_HOURLY_OBSERVATION_VERIFIED_PAPER_CONTEXT_ONLY",
                     "closed1HUTC": T, "assets":{}}
        self.d["v9"] = reference
        _, assets = build(self.d,T)
        for asset,frames in assets.items():
            reference["assets"][asset+"USDT"] = {
                label:dict(closedAtUTC=row["closeUTC"],OHLCV=deepcopy(row["OHLCV"]),
                           **row["indicators"]) for label,row in frames.items()}
        reference["assets"]["ETHUSDT"]["1H"]["EMA200"] = 3
        reference["assets"]["SOLUSDT"]["1H"]["OHLCV"]["volume"] = 6
        summary,_ = build(self.d,T)
        self.assertEqual(summary["v9OhlcvDifferences"]["BTC"]["1H"],[])
        self.assertEqual(summary["v9OhlcvDifferences"]["SOL"]["1H"],["volume"])
        self.assertEqual(summary["v9IndicatorDeltas"]["ETH"]["1H"]["EMA200"],-1)
