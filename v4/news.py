"""Collect crypto headlines from public RSS feeds. Context only: never touches a V4 score.

One feed failing never stops the others. Importance is a plain keyword rule, not a
judgement. Telegram rings only for an important headline together with a sharp 1H move.
"""
import argparse
import html
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import notify

FEEDS = {
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "Cointelegraph": "https://cointelegraph.com/rss",
    "Cointelegraph TR": "https://tr.cointelegraph.com/rss",
    "Decrypt": "https://decrypt.co/feed",
    "The Block": "https://www.theblock.co/rss.xml",
    "Bitcoin Magazine": "https://bitcoinmagazine.com/feed",
    "CryptoSlate": "https://cryptoslate.com/feed/",
    "BeInCrypto TR": "https://tr.beincrypto.com/feed/",
    "Koin Bülteni": "https://koinbulteni.com/feed",
    "Uzmancoin": "https://uzmancoin.com/feed/",
    "BTCHaber": "https://www.btchaber.com/feed/",
    "Fed": "https://www.federalreserve.gov/feeds/press_all.xml",
    "SEC": "https://www.sec.gov/news/pressreleases.rss",
}
OFFICIAL = {"Fed", "SEC"}  # mostly unrelated to crypto: kept only on a topic match
HOURS, KEEP, MAX_BYTES = 24, 12, 3_000_000
ASSETS = {"BTC": r"\b(btc|bitcoin)", "ETH": r"\b(eth|ether|ethereum)\b", "SOL": r"\b(sol|solana)\b"}
# Turkish suffixes follow the stem, so stems have no closing word boundary.
TOPICS = {
    "saldırı": (4, r"\b(hack|exploit|drained|stolen|breach|saldırı|çalın|hacklen)"),
    "borsa sorunu": (4, r"\b(bankrupt|insolven|halts? (withdrawals|trading)|withdrawals? (halt|paus|suspend)|iflas|çekim(leri|ler)? durdur)"),
    "ağ kesintisi": (4, r"\b(network (outage|halt)|outage|chain halt|ağ kesinti)"),
    "ETF": (3, r"\betfs?\b|\betf['’]"),
    "faiz ve enflasyon": (3, r"\b(fomc|interest rates?|rate (hike|cut)s?|inflation|cpi|federal funds|faiz|enflasyon|tüfe)"),
    "düzenleme": (3, r"\b(sec|cftc)\b.*\b(crypto|bitcoin|ether|token|digital asset|kripto)|\b(crypto|bitcoin|token|digital asset|stablecoin|kripto)\w*\b.*\b(sec|cftc|lawsuit|ban|bans|bill|dava|yasak|yasa)\b|\bclarity act\b"),
    "likidasyon": (3, r"\b(liquidat|likidasyon|tasfiye)"),
    "büyük alım satım": (2, r"\b(strategy|microstrategy|blackrock|whales?|balina)"),
    "sert hareket": (2, r"\b(crash|plunge|plummet|surge|soar|tumble|çakıl|çöktü|sert düş|fırla)"),
}
# Proposed starting values, not validated.
MOVE = {"BTC": 1.0, "ETH": 1.5, "SOL": 2.0}
MIN_VOLUME, ALERT_SCORE, ALERT_HOURS = 1.5, 5, 3


def iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def plain(text):
    text = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(text or "")))
    return " ".join(text.split())[:200]


def moment(text):
    text = (text or "").strip()
    try:
        t = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        try:
            t = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def parse(blob):
    if b"<!ENTITY" in blob:
        raise ValueError("ENTITY")
    out = []
    for node in ET.fromstring(blob).iter():
        if node.tag.split("}")[-1] not in ("item", "entry"):
            continue
        f = {}
        for c in node:
            f.setdefault(c.tag.split("}")[-1], c)
        link = f.get("link")
        link = ((link.text or link.get("href") or "") if link is not None else "").strip()
        when = next((moment(f[k].text) for k in ("pubDate", "published", "updated", "date") if k in f), None)
        title = plain(f["title"].text) if "title" in f else ""
        if title and when and re.match(r"https?://[^\s\"'<>]+$", link):
            out.append({"title": title, "link": link, "time": when})
    return out


def download(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; rss-reader)"})
    with urllib.request.urlopen(request, timeout=20) as r:
        return r.read(MAX_BYTES)


def tag(title, source):
    low = title.replace("İ", "i").replace("I", "ı" if source in ("Cointelegraph TR", "BeInCrypto TR", "Koin Bülteni", "Uzmancoin", "BTCHaber") else "i").lower()
    topics = [k for k, (_, rule) in TOPICS.items() if re.search(rule, low)]
    assets = [k for k, rule in ASSETS.items() if re.search(rule, low)]
    if source in OFFICIAL and not topics:
        return None
    if not topics and not assets:
        return None
    return assets, topics, max((TOPICS[k][0] for k in topics), default=0) + (1 if assets else 0) + (1 if source in OFFICIAL else 0)


def words(title):
    return set(re.findall(r"\w{4,}", title.lower()))


def rank(found, now):
    """Relevant headlines of the last day, near-duplicates merged, most important first."""
    out = []
    for source, item in sorted(found, key=lambda q: q[1]["time"]):
        got = tag(item["title"], source)
        if not got or not timedelta(0) <= now - item["time"] + timedelta(minutes=10) <= timedelta(hours=HOURS):
            continue
        w = words(item["title"])
        twin = next((x for x in out if w and len(w & x["w"]) / len(w | x["w"]) >= .5), None)
        if twin:
            if source not in twin["sources"]:
                twin["sources"].append(source)
            continue
        out.append({"title": item["title"], "link": item["link"], "publishedUTC": iso(item["time"]),
                    "sources": [source], "assets": got[0], "topics": got[1], "score": got[2], "w": w})
    for x in out:
        x["score"] += min(2, len(x["sources"]) - 1)
        del x["w"]
    out.sort(key=lambda x: (x["score"], x["publishedUTC"]), reverse=True)
    return out[:KEEP]


def alerts(items, state, sent, now):
    """Important fresh headline AND a sharp 1H move with volume in an asset it concerns."""
    moved = {}
    for symbol, a in state["assets"].items():
        x = a["context"]["1H"] if a["status"] == "READY" else None
        name = symbol[:-4]
        if x and abs(x["changePct"]) >= MOVE[name] and (x["relativeVolume20"] or 0) >= MIN_VOLUME:
            moved[name] = (a["close"], x["changePct"], x["relativeVolume20"])
    out = []
    for n in items:
        hit = [k for k in (n["assets"] or list(moved)) if k in moved]
        fresh = now - notify.when(n["publishedUTC"]) <= timedelta(hours=ALERT_HOURS)
        if hit and fresh and n["score"] >= ALERT_SCORE and n["link"] not in sent:
            out.append((n, {k: moved[k] for k in hit}))
    return out[:1]  # one message an hour at most


def alert_text(n, moved):
    lines = ["📰 Önemli haber ve sert hareket", "", n["title"],
             f"{', '.join(n['sources'])} | {notify.tsi(n['publishedUTC'])} TSİ", n["link"], ""]
    for k, (price, change, volume) in moved.items():
        lines.append(f"{'🟢' if change >= 0 else '🔴'} {k} {notify.num(price)} | 1H {'+' if change >= 0 else '-'}%"
                     f"{notify.num(abs(change))} | hacim {notify.num(volume)} kat")
    return "\n".join(lines + ["", "Haberin harekete neden olduğu kesin değil. V4 kararını değiştirmez."])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--state", default="v4_state.json")
    p.add_argument("--out", default="v4_news.json")
    a = p.parse_args()
    now = datetime.now(timezone.utc)
    found, status = [], {}

    def load(source):
        try:
            return source, parse(download(FEEDS[source])), None
        except Exception as exc:  # isolate: one site down is only one source less
            return source, [], f"{type(exc).__name__} {getattr(exc, 'code', '')}".strip()
    with ThreadPoolExecutor(6) as pool:
        for source, items, problem in pool.map(load, FEEDS):
            status[source] = problem or "OK"
            found += [(source, x) for x in items]
    print(json.dumps(status, ensure_ascii=False))
    if all(v != "OK" for v in status.values()):
        raise SystemExit("No news source could be read")
    old = json.loads(Path(a.out).read_text()) if Path(a.out).exists() else {}
    items, sent = rank(found, now), old.get("alerted", [])
    state = json.loads(Path(a.state).read_text())
    token, chat = (os.environ.get(k, "").strip() for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"))
    if token and chat and state["targetCloseUTC"] == now.strftime("%Y-%m-%dT%H:00:00Z"):
        for n, moved in alerts(items, state, sent, now):
            try:
                notify.send(alert_text(n, moved), token, chat)
                sent = sent + [n["link"]]
                print("News alert sent")
            except SystemExit as exc:
                print(exc)
    Path(a.out).write_text(json.dumps(
        {"schemaVersion": 1, "generatedAtUTC": iso(now), "contextOnly": True, "sources": status,
         "items": items, "alerted": sent[-50:]}, ensure_ascii=False, indent=1) + "\n")
    for x in items:
        print(x["score"], x["publishedUTC"], x["topics"], x["assets"], x["sources"], x["title"])


if __name__ == "__main__":
    main()
