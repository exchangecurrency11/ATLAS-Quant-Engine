"""Send new V4 events to Telegram. Reads two state files, never recalculates anything.

An event is new when it is not in the previous committed state. No event, no message.
The bot token and chat id come from repository secrets and are never printed.
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

LATE_HOURS = 5  # an event found this late is still sent, older ones are revisions
TITLES = {"A1": "Erken uyarı (giriş değil)", "A2": "Sinyal gelişiyor (giriş değil)",
          "A3": "V4 sanal giriş", "EXIT": "V4 sanal işlem kapandı",
          "ZONE_WAIT": "Bölge yakını için sanal emir bekliyor",
          "ZONE_ENTRY": "Bölge yakını sanal giriş", "ZONE_EXIT": "Bölge sanal işlemi kapandı"}
EVENTS = {"BOS": "1H BOS", "CHoCH": "1H CHoCH", "OB_REACTION": "OB tepkisi",
          "FVG_REACTION": "FVG tepkisi", "BOS_4H": "4H BOS"}
REASONS = {"TP": "hedef", "SL": "stop", "DYN": "koşul bozuldu", "TIME": "süre doldu"}


def when(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def tsi(text):
    return (when(text) + timedelta(hours=3)).strftime("%d.%m %H:%M")


def num(x):
    text = f"{x:,.0f}" if abs(x) >= 10000 else f"{x:,.2f}"
    return text.replace(",", " ").replace(".", ",").replace(" ", ".")


def confirmed(asset):
    """V4 confirmed an entry at this close; the entry event itself comes an hour later."""
    s = asset.get("setup") or {}
    return s if s.get("state") == "CONFIRMED_WAITING_NEXT_OPEN" else None


def new_events(old, new, old_target, target):
    if new.get("status") != "READY":
        return []
    if old.get("status") == "READY":
        after = when(target) - timedelta(hours=LATE_HOURS)
    else:
        after = when(old_target) - timedelta(hours=1) if old_target else when(target) - timedelta(hours=1)
    seen = {e["id"] for e in old.get("events", [])}
    was = confirmed(old)
    out = [e for e in new["events"] if e["id"] not in seen and when(e["close"]) > after
           and not (e["stage"] == "A3" and was and was["side"] == e["side"])]
    s = confirmed(new)
    if s and not (was and was["confirmedAt"] == s["confirmedAt"]):
        out.append({"stage": "A3", "event": "CONFIRMED", "side": s["side"],
                    "close": s["confirmedAt"], "level": s["bosLevel"]})
    return out


def plan(entry, stop, target):
    return f"Giriş: {num(entry)} | Stop: {num(stop)} | Hedef: {num(target)}"


def describe(e, asset):
    """Lines under the title of one event, from values already in the state file."""
    stage, lines = e["stage"], []
    if stage in ("A1", "A2"):
        lines.append(f"{EVENTS.get(e['event'], e['event'])}, seviye {num(e['level'])}")
        if "relativeVolume20" in e:
            lines.append(f"Hacim: ortalamanın {num(e['relativeVolume20'])} katı")
        s = asset.get("setup")
        if stage == "A2" and s and s["side"] == e["side"] and s["bosClose"] == e["close"]:
            lines.append(f"Puan: {s['score']}/100 (eşik 75)")
    elif stage == "A3":
        s, p = asset.get("setup"), asset.get("openPaperTrade")
        if e["event"] == "CONFIRMED":
            entry = s.get("provisionalEntry", asset["close"])
            lines += [f"Puan: {s['score']}/100", plan(entry, s["stop"], entry + 3 * (entry - s["stop"])),
                      "Giriş ve hedef yaklaşıktır"]
        elif p and p["entryUTC"] == e["close"]:
            lines += [f"Puan: {p['score']}/100", plan(p["entry"], p["stop"], p["target"])]
        else:
            lines.append(f"Giriş: {num(e['level'])}")
    elif stage in ("ZONE_WAIT", "ZONE_ENTRY"):
        zone = asset["zoneEntries"][e["event"]]
        z = zone["waitingOrder" if stage == "ZONE_WAIT" else "openPaperTrade"]
        lines.append(e["event"] + " bölgesi")
        lines.append(plan(z["entry"], z["stop"], z["target"]) if z else f"Giriş: {num(e['level'])}")
    else:
        reason = e["event"].split("_")[-1]
        lines += [f"Neden: {REASONS.get(reason, reason)}",
                  f"Çıkış: {num(e['level'])} | Sonuç: {num(e['netR'])}R"]
    return lines


def compose(old, new):
    blocks = []
    for symbol, asset in new["assets"].items():
        before = old.get("assets", {}).get(symbol, {})
        for e in new_events(before, asset, old.get("targetCloseUTC"), new["targetCloseUTC"]):
            icon = "🟢" if e["side"] == "LONG" else "🔴"
            blocks.append("\n".join([
                f"{icon} {symbol[:-4]} | {e['stage'].replace('ZONE_', 'BÖLGE ')} {e['side']}",
                TITLES[e["stage"]], *describe(e, asset),
                f"Fiyat: {num(asset['close'])} | {tsi(e['close'])} TSİ"]))
    return "\n\n".join(blocks + ["Sanal kayıt, gerçek emir değil."]) if blocks else None


def test_message(state):
    lines = ["✅ ATLAS V4 Telegram bağlantısı çalışıyor", f"Son veri: {tsi(state['targetCloseUTC'])} TSİ"]
    for symbol, a in state["assets"].items():
        lines.append(f"{symbol[:-4]}: {num(a['close'])} | {a['stage']}" if a["status"] == "READY"
                     else f"{symbol[:-4]}: veri doğrulanamadı")
    return "\n".join(lines)


def send(text, token, chat, tries=3):
    body = urllib.parse.urlencode({"chat_id": chat, "text": text[:4000]}).encode()
    problem = ""
    for i in range(tries):
        try:
            url = f"https://api.telegram.org/bot{token}/sendMessage"
            with urllib.request.urlopen(url, body, timeout=20):
                return
        except urllib.error.HTTPError as exc:
            problem = f"HTTP {exc.code}"
            if exc.code in (400, 401, 403, 404):
                break
        except Exception as exc:  # the message could contain the token: name the type only
            problem = type(exc).__name__
        if i + 1 < tries:
            time.sleep(5 * (i + 1))
    raise SystemExit("Telegram message not sent: " + problem)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--old", help="state before this run")
    p.add_argument("--new", default="v4_state.json")
    p.add_argument("--test", action="store_true", help="send a connection test instead")
    a = p.parse_args()
    new = json.loads(Path(a.new).read_text())
    if a.test:
        text = test_message(new)
    else:
        if not (a.old and Path(a.old).exists()):
            print("No previous state: nothing to compare")
            return
        text = compose(json.loads(Path(a.old).read_text()), new)
    if not text:
        print("No new event")
        return
    token, chat = (os.environ.get(k, "").strip() for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"))
    if not (token and chat):
        if a.test:
            raise SystemExit("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID secret is missing")
        print("Telegram is not set up yet: message skipped")
        return
    send(text, token, chat)
    print("Telegram message sent")


if __name__ == "__main__":
    main()
