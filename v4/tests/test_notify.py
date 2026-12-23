import contextlib
import copy
import io
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import notify  # noqa: E402

T0, T1 = "2026-12-23T15:00:00Z", "2026-12-23T16:00:00Z"
NOZONE = {"waitingOrder": None, "openPaperTrade": None}


def state(target, *events, **asset):
    return {"targetCloseUTC": target, "assets": {"BTCUSDT": {
        "status": "READY", "stage": "WAIT", "close": 46576.6, "setup": None, "openPaperTrade": None,
        "zoneEntries": {"FVG": NOZONE, "OB": NOZONE}, "events": list(events), **asset}}}


def event(stage="A1", name="BOS", close=T1, side="LONG", **more):
    return {"stage": stage, "event": name, "side": side, "close": close, "level": 46000.0,
            "id": "|".join(("BTCUSDT", stage, name, side, close)), **more}


class Notify(unittest.TestCase):
    def test_silent_without_a_new_event(self):
        self.assertIsNone(notify.compose(state(T0), state(T1)))
        e = event(close=T0)
        self.assertIsNone(notify.compose(state(T0, e), state(T1, e)))

    def test_new_event_once_and_late_event_still_sent(self):
        new = state(T1, event(relativeVolume20=1.5))
        self.assertIn("BTC | A1 LONG", notify.compose(state(T0), new))
        self.assertIsNone(notify.compose(new, copy.deepcopy(new)))
        late = event(close="2026-12-23T14:00:00Z")
        self.assertIsNotNone(notify.compose(state(T0), state(T1, late)))
        revised = event(close="2026-12-23T02:00:00Z")
        self.assertIsNone(notify.compose(state(T0), state(T1, revised)))

    def test_recovery_does_not_resend_old_events(self):
        missing = {"targetCloseUTC": T1, "assets": {"BTCUSDT": {"status": "DATA_MISSING"}}}
        self.assertIsNone(notify.compose(state(T0), missing))
        self.assertIsNone(notify.compose(missing, state(T1, event(close=T0))))
        self.assertIsNotNone(notify.compose(missing, state(T1, event())))

    def test_a2_shows_score(self):
        setup = {"state": "WAITING_4H_PULLBACK", "side": "LONG", "bosClose": T1, "score": 45}
        self.assertIn("45/100", notify.compose(state(T0), state(T1, event("A2", "BOS_4H"), setup=setup)))

    def test_a3_is_sent_at_confirmation_and_not_again_at_entry(self):
        setup = {"state": "CONFIRMED_WAITING_NEXT_OPEN", "side": "SHORT", "confirmedAt": T1,
                 "score": 80, "stop": 47000.0, "bosLevel": 46800.0, "provisionalEntry": 46500.0}
        ready = state(T1, setup=setup)
        text = notify.compose(state(T0), ready)
        self.assertIn("Giriş: 46.500 | Stop: 47.000 | Hedef: 45.000", text)
        entry = event("A3", "PAPER_ENTRY", T1, "SHORT")
        later = "2026-12-23T17:00:00Z"
        self.assertIsNone(notify.compose(ready, state(later, entry)))

    def test_every_stage_can_be_described(self):
        order = {"entry": 1.0, "stop": .9, "target": 1.3, "entryUTC": T1, "score": 80}
        zones = {"FVG": {"waitingOrder": order, "openPaperTrade": order}, "OB": NOZONE}
        events = [event("A3", "PAPER_ENTRY"), event("EXIT", "TP", netR=2.9),
                  event("ZONE_WAIT", "FVG"), event("ZONE_ENTRY", "FVG"), event("ZONE_ENTRY", "OB"),
                  event("ZONE_EXIT", "OB_SL", netR=-1.05)]
        text = notify.compose(state(T0), state(T1, *events, zoneEntries=zones, openPaperTrade=order))
        self.assertIn("Neden: stop", text)
        self.assertIn("-1,05R", text)

    def test_failure_never_shows_the_token(self):
        error = urllib.error.HTTPError("https://x/botSECRET/", 401, "SECRET", {}, None)
        out = io.StringIO()
        with mock.patch("urllib.request.urlopen", side_effect=error), \
                contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as stop:
            notify.send("x", "SECRET", "1")
        self.assertNotIn("SECRET", str(stop.exception) + out.getvalue())


if __name__ == "__main__":
    unittest.main()
