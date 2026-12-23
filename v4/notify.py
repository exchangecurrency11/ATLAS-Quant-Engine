"""Send new V4 events to Telegram. Reads two state files, never recalculates anything.

An event is new when it is not in the previous committed state. No event, no message.
The bot token and chat id come from repository secrets and are never printed.
"""
import argparse
import json
import os
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

CAPTION = 1000  # Telegram allows 1024 characters under a photo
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


WAY = {1: "yukarı", -1: "aşağı", 0: "karışık"}


def span(z):
    return f"{num(z[0])} – {num(z[1])}"


def background(asset, sides):
    """Context lines: direction, momentum, volume, nearest 4H zones and plain cautions."""
    c, levels, price = asset["context"], asset["levels"]["4H"], asset["close"]
    frames = (("Günlük", "daily"), ("4H", "4H"), ("1H", "1H"))
    lines = ["Yön: " + " | ".join(f"{n} {WAY[c[k]['bias']]}" for n, k in frames),
             "RSI: " + " | ".join(f"{n} {c[k]['RSI14']:.0f}" for n, k in frames)]
    if c["1H"].get("relativeVolume20") is not None:
        lines.append(f"1H hacim: ortalamanın {num(c['1H']['relativeVolume20'])} katı")
    for title, where, edge in (("Destek", "support", 1), ("Direnç", "resistance", 0)):
        zones = [(k, levels[f"{k}_{where}"]) for k in ("FVG", "OB") if levels.get(f"{k}_{where}")]
        if zones:
            kind, z = min(zones, key=lambda q: abs(price - q[1][edge]))
            lines.append(f"{title}: {span(z)} (4H {kind})")
    for side in sorted(sides):
        s = 1 if side == "LONG" else -1
        against = [n for n, k in frames if c[k]["bias"] == -s]
        if against:
            lines.append(f"⚠️ {', '.join(against)} yönü {side} ile çelişiyor")
        elif c["daily"]["bias"] == 0:
            lines.append(f"⚠️ Günlük yön {side} tarafını henüz onaylamıyor")
    return lines


def compose(old, new):
    """One (symbol, text) per asset that has something new."""
    out = []
    for symbol, asset in new["assets"].items():
        before = old.get("assets", {}).get(symbol, {})
        events = new_events(before, asset, old.get("targetCloseUTC"), new["targetCloseUTC"])
        if events:
            out.append((symbol, message(symbol, asset, events)))
    return out


def message(symbol, asset, events):
    blocks = []
    for e in events:
        icon = "🟢" if e["side"] == "LONG" else "🔴"
        blocks.append("\n".join([
            f"{icon} {symbol[:-4]} | {e['stage'].replace('ZONE_', 'BÖLGE ')} {e['side']}",
            TITLES[e["stage"]], *describe(e, asset), f"Saat: {tsi(e['close'])} TSİ"]))
    blocks.append("\n".join([f"Fiyat: {num(asset['close'])}",
                             *background(asset, {e["side"] for e in events})]))
    return "\n\n".join(blocks + ["Sanal kayıt, gerçek emir değil."])


DECISION = {"WAIT": "BEKLE", "A1": "BEKLE, erken uyarı", "A2": "BEKLE, hazırlanıyor", "A3": "sanal giriş"}


def reminder(old, new):
    """One short line-up per 4H close, so the phone rings for the detailed report."""
    target = new["targetCloseUTC"]
    if when(target).hour % 4 or old.get("targetCloseUTC", "") >= target:
        return None
    lines = [f"📊 {tsi(target)} | 4 saatlik kapanış", ""]
    for symbol, a in new["assets"].items():
        if a["status"] != "READY":
            lines.append(f"⚪ {symbol[:-4]}: veri doğrulanamadı")
            continue
        change = a["context"]["4H"]["changePct"]
        side = f" {a['setup']['side']}" if a.get("setup") else ""
        lines.append(f"{'🟢' if change >= 0 else '🔴'} {symbol[:-4]} {num(a['close'])} | "
                     f"{'+' if change >= 0 else '-'}%{num(abs(change))} | {DECISION[a['stage']]}{side}")
    ready = (when(target) + timedelta(hours=3, minutes=15)).strftime("%H:%M")
    return "\n".join(lines + ["", f"Detaylı ve grafikli rapor {ready} gibi Claude'da."])


def test_message(state):
    lines = ["✅ ATLAS V4 Telegram bağlantısı çalışıyor", f"Son veri: {tsi(state['targetCloseUTC'])} TSİ"]
    for symbol, a in state["assets"].items():
        lines.append(f"{symbol[:-4]}: {num(a['close'])} | {a['stage']}" if a["status"] == "READY"
                     else f"{symbol[:-4]}: veri doğrulanamadı")
    return "\n".join(lines)


def chart_png(state, symbol):
    """PNG bytes, or None: a drawing problem must never stop the signal itself."""
    try:
        import chart as drawing
        path = Path(tempfile.mkdtemp()) / "chart.png"
        drawing.render(state, [symbol], path)
        return path.read_bytes()
    except Exception as exc:
        print("Chart skipped:", type(exc).__name__)
        return None


def request(token, method, fields, photo=None):
    url = f"https://api.telegram.org/bot{token}/{method}"
    if photo is None:
        return urllib.request.Request(url, urllib.parse.urlencode(fields).encode())
    mark = "atlas" + os.urandom(12).hex()
    parts = [f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in fields.items()]
    parts += [f'--{mark}\r\nContent-Disposition: form-data; name="photo"; filename="chart.png"\r\n'
              "Content-Type: image/png\r\n\r\n".encode(), photo, f"\r\n--{mark}--\r\n".encode()]
    return urllib.request.Request(url, b"".join(parts),
                                  {"Content-Type": "multipart/form-data; boundary=" + mark})


def attempt(make, tries=3):
    """None when delivered, otherwise a short reason without the token."""
    problem = ""
    for i in range(tries):
        try:
            with urllib.request.urlopen(make(), timeout=30):
                return None
        except urllib.error.HTTPError as exc:
            problem = f"HTTP {exc.code}"
            if exc.code in (400, 401, 403, 404):
                break
        except Exception as exc:  # the message could contain the token: name the type only
            problem = type(exc).__name__
        if i + 1 < tries:
            time.sleep(5 * (i + 1))
    return problem


def send(text, token, chat, photo=None):
    if photo and len(text) <= CAPTION:
        if attempt(lambda: request(token, "sendPhoto", {"chat_id": chat, "caption": text}, photo)) is None:
            return
        print("Photo not accepted, sending text only")
    problem = attempt(lambda: request(token, "sendMessage", {"chat_id": chat, "text": text[:4000]}))
    if problem is not None:
        raise SystemExit("Telegram message not sent: " + problem)


def sample(state):
    """A clearly marked example built from the live context, not a signal."""
    symbol, asset = next((k, a) for k, a in state["assets"].items() if a["status"] == "READY")
    level = asset["levels"]["1H"]["lastBOS"] or {"level": asset["close"]}
    e = {"stage": "A1", "event": "BOS", "side": "LONG", "level": level["level"],
         "close": state["targetCloseUTC"], "relativeVolume20": asset["context"]["1H"]["relativeVolume20"]}
    return symbol, "🧪 ÖRNEK MESAJ, GERÇEK SİNYAL DEĞİL\n\n" + message(symbol, asset, [e])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--old", help="state before this run")
    p.add_argument("--new", default="v4_state.json")
    p.add_argument("--test", action="store_true", help="send a connection test and a marked example")
    a = p.parse_args()
    new = json.loads(Path(a.new).read_text())
    if a.test:
        messages = [(None, test_message(new)), sample(new)]
    else:
        if not (a.old and Path(a.old).exists()):
            print("No previous state: nothing to compare")
            return
        old = json.loads(Path(a.old).read_text())
        messages = compose(old, new)
        note = reminder(old, new)
        if note:
            messages.append((None, note))
    if not messages:
        print("No new event")
        return
    token, chat = (os.environ.get(k, "").strip() for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"))
    if not (token and chat):
        if a.test:
            raise SystemExit("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID secret is missing")
        print("Telegram is not set up yet: message skipped")
        return
    failed = []
    for symbol, text in messages:  # one asset failing never stops the others
        try:
            send(text, token, chat, chart_png(new, symbol) if symbol else None)
            print("Telegram message sent")
        except SystemExit as exc:
            failed.append(str(exc))
    if failed:
        raise SystemExit("; ".join(failed))


if __name__ == "__main__":
    main()
