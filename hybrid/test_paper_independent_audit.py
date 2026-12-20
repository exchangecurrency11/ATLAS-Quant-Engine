import json
import tempfile
import unittest
from pathlib import Path

from paper_independent_audit import _geometry, _verify_net_r, _replay_path, _verify_retest, _load_replay_candle


class IndependentAuditTests(unittest.TestCase):
    def _raw(self):
        entry=100.0; risk=1.0; stop=101.0
        return {"side":"bearish","watchKnownUTC":1000,"retestKnownUTC":4600,
                "entryOpenUTC":4600,"exitKnownUTC":11800,"entry":entry,"stop":stop,
                "risk":risk,"targets":[99.0,98.0,97.0],"targetCount":0,
                "realizedR":-1.0,"exitReason":"STOP_FIRST_OR_AFTER_TP",
                "feeSlippageAssumptionBpsPerSide":9,
                "netRIllustrative":-1-2*.0009*100}
    def test_trade_geometry_and_cost_math_reconcile(self):
        raw=self._raw()
        self.assertEqual(_geometry(raw)[0],100)
        self.assertAlmostEqual(_verify_net_r(raw),raw["netRIllustrative"])
    def test_rejects_wrong_stop_geometry(self):
        raw=self._raw(); raw["risk"]=.5
        with self.assertRaisesRegex(ValueError,"risk does not equal"):
            _geometry(raw)
    def test_rejects_wrong_net_r(self):
        raw=self._raw(); raw["netRIllustrative"]=99
        with self.assertRaisesRegex(ValueError,"does not reconcile"):
            _verify_net_r(raw)
    def test_replays_stop_first_and_rejects_missing_hour(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); snap=root/"forward"/"snapshots"; snap.mkdir(parents=True)
            # The entry candle touches both stop and target: stop wins.
            candles=[
                ("2026-01-01T03-00Z.json","2026-01-01T03:00:00Z",{"open":100,"high":101.1,"low":98.9,"close":100}),
            ]
            for name,close,candle in candles:
                doc={"status":"VERIFIED_PAPER_OBSERVATION","brokerOrders":False,"productionSystemModified":False,
                     "targetClosed1HUTC":close,"observedAtUTC":close[:13]+":15:00Z",
                     "inputSHA256":{"main":"a"*64,"1hour":"b"*64,"4hour":"c"*64,"daily":"d"*64},
                     "marketContext":{"SOLUSDT_PERP.A":{"timeframes":{"1hour":{"closeTimeUTC":close,"candle":candle}}}}}
                (snap/name).write_text(json.dumps(doc))
            raw=self._raw()
            raw.update(watchKnownUTC=1767229200,retestKnownUTC=1767232800,
                       entryOpenUTC=1767232800,exitKnownUTC=1767236400)
            result=_replay_path(root,"SOL",raw)
            self.assertEqual(result["replayedExitReason"],"STOP_FIRST_OR_AFTER_TP")
            self.assertEqual(result["replayedTargetCount"],0)
            self.assertAlmostEqual(result["replayedGrossR"],-1.0)
            self.assertEqual(result["replayedCandles"],1)


    def test_reconstructs_exact_variant_retest_and_atr_stop(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); snap=root/"forward"/"snapshots"; snap.mkdir(parents=True)
            def write(ts, candle, atr=None, event=False):
                from datetime import datetime, timezone, timedelta
                close=datetime.fromtimestamp(ts,timezone.utc)
                context={"timeframes":{"1hour":{"closeTimeUTC":close.isoformat().replace("+00:00","Z"),"candle":candle}}}
                if atr is not None: context["atr14_1H"]=atr
                doc={"status":"VERIFIED_PAPER_OBSERVATION","brokerOrders":False,"productionSystemModified":False,
                     "targetClosed1HUTC":close.isoformat().replace("+00:00","Z"),
                     "observedAtUTC":(close+timedelta(minutes=15)).isoformat().replace("+00:00","Z"),
                     "inputSHA256":{"main":"a"*64,"1hour":"b"*64,"4hour":"c"*64,"daily":"d"*64},
                     "marketContext":{"SOLUSDT_PERP.A":context}}
                if event:
                    doc["results"]={"SOLUSDT_PERP.A":{"V7_signal_filter":{"newWatchAtThisClose":[{
                        "knownUTC":ts,"side":"bearish","BOSLevel":101.2,
                        "higherTimeframes":["bearish","bearish"],"RSI14":40.0,"volumeChangePct":30.0
                    }]}}}
                name=close.strftime("%Y-%m-%dT%H-00Z.json")
                (snap/name).write_text(json.dumps(doc))
            write(1767229200,{"open":101,"high":102,"low":100,"close":101.5},event=True)
            write(1767232800,{"open":101.1,"high":101.3,"low":100.9,"close":101.0})
            write(1767236400,{"open":101.0,"high":101.5,"low":100.5,"close":100.8},atr=2.0)
            raw={"side":"bearish","watchKnownUTC":1767229200,"retestKnownUTC":1767236400,"stop":102.2}
            result=_verify_retest(root,"SOL","V7_signal_filter",raw)
        self.assertAlmostEqual(result["BOSLevel"],101.2)
        self.assertAlmostEqual(result["reconstructedStop"],102.2)

    def test_rejects_retest_without_exact_variant_watch(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); snap=root/"forward"/"snapshots"; snap.mkdir(parents=True)
            from datetime import datetime, timezone, timedelta
            def write(ts,candle,atr=None,other_variant=False):
                close=datetime.fromtimestamp(ts,timezone.utc)
                ctx={"timeframes":{"1hour":{"closeTimeUTC":close.isoformat().replace("+00:00","Z"),"candle":candle}}}
                if atr is not None: ctx["atr14_1H"]=atr
                doc={"status":"VERIFIED_PAPER_OBSERVATION","brokerOrders":False,"productionSystemModified":False,
                    "targetClosed1HUTC":close.isoformat().replace("+00:00","Z"),
                    "observedAtUTC":(close+timedelta(minutes=15)).isoformat().replace("+00:00","Z"),
                    "inputSHA256":{"main":"a"*64,"1hour":"b"*64,"4hour":"c"*64,"daily":"d"*64},
                    "marketContext":{"SOLUSDT_PERP.A":ctx}}
                if other_variant:
                    doc["results"]={"SOLUSDT_PERP.A":{"V4_baseline":{"newWatchAtThisClose":[{
                        "knownUTC":ts,"side":"bearish","BOSLevel":101.2,
                        "higherTimeframes":["bearish","bearish"]}]}}}
                (snap/close.strftime("%Y-%m-%dT%H-00Z.json")).write_text(json.dumps(doc))
            write(1767229200,{"open":101,"high":102,"low":100,"close":101.5},other_variant=True)
            write(1767232800,{"open":101.1,"high":101.3,"low":100.9,"close":101.0})
            write(1767236400,{"open":101.0,"high":101.5,"low":100.5,"close":100.8},atr=2.0)
            raw={"side":"bearish","watchKnownUTC":1767229200,"retestKnownUTC":1767236400,"stop":102.2}
            with self.assertRaisesRegex(ValueError,"exact variant BOS watch event"):
                _verify_retest(root,"SOL","V7_signal_filter",raw)


    def test_missing_snapshot_can_use_checksum_manifest_verified_binance_candle(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); history=root/"binance"; history.mkdir()
            from datetime import datetime, timezone
            close_ts=1767236400
            open_ts=close_ts-3600
            month="2026-01"
            manifest={"source":"Binance official data.binance.vision FUTURES/UM monthly 1h klines",
                "checksumsVerified":2,"inputFiles":[{"symbol":"BTCUSDT","month":month,
                "sha256":"a"*64,"bars":744,
                "url":"https://data.binance.vision/data/futures/um/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-2026-01.zip"}]}
            (history/"source_manifest.json").write_text(json.dumps(manifest))
            packed=[{"symbol":"BTCUSDT_PERP.A","history":[{"t":open_ts,"o":100.0,"h":101.0,"l":99.0,"c":100.5,"v":10.0}]},
                    {"symbol":"SOLUSDT_PERP.A","history":[]}]
            (history/"history_1hour.json").write_text(json.dumps(packed))
            candle,proof=_load_replay_candle(root,"BTC",close_ts,history)
        self.assertEqual(candle["open"],100.0)
        self.assertEqual(proof["source"],"BINANCE_OFFICIAL_MONTHLY_1H_KLINE_SHA256_VERIFIED")
        self.assertEqual(proof["monthlyZipSha256"],"a"*64)

    def test_missing_hourly_candle_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            raw=self._raw()
            raw.update(watchKnownUTC=1767225600,retestKnownUTC=1767229200,
                       entryOpenUTC=1767229200,exitKnownUTC=1767236400)
            with self.assertRaises(FileNotFoundError):
                _replay_path(root,"SOL",raw)


if __name__=="__main__":
    unittest.main()
