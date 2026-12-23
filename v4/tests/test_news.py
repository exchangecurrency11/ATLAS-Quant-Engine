import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import news  # noqa: E402

NOW = datetime(2026, 12, 23, 18, 5, tzinfo=timezone.utc)


def item(title, hours=1, link="https://x.com/a"):
    return {"title": title, "link": link, "time": NOW - timedelta(hours=hours)}


def state(change, volume=2.0):
    return {"assets": {"BTCUSDT": {"status": "READY", "close": 46000.0,
                                   "context": {"1H": {"changePct": change, "relativeVolume20": volume}}},
                       "ETHUSDT": {"status": "DATA_MISSING"}}}


class News(unittest.TestCase):
    def test_parse_rss_atom_and_unsafe_links(self):
        rss = (b"<rss><channel><item><title><![CDATA[Bitcoin &amp; <b>ETF</b>]]></title><link>https://a.b/c</link>"
               b"<pubDate>Wed, 23 Dec 2026 17:00:00 +0000</pubDate></item><item><title>x</title>"
               b"<link>javascript:alert(1)</link><pubDate>Wed, 23 Dec 2026 17:00:00 +0000</pubDate></item></channel></rss>")
        got = news.parse(rss)
        self.assertEqual([x["title"] for x in got], ["Bitcoin & ETF"])
        atom = (b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>t</title><link href="https://a.b"/>'
                b"<updated>2026-12-23T14:00:00.000Z</updated></entry></feed>")
        self.assertEqual(len(news.parse(atom)), 1)
        with self.assertRaises(ValueError):
            news.parse(b'<!DOCTYPE a [<!ENTITY b "c">]><a/>')

    def test_tags_english_and_turkish(self):
        self.assertEqual(news.tag("Solana bridge hacked for $20M", "Decrypt")[:2], (["SOL"], ["saldırı"]))
        self.assertIn("faiz ve enflasyon", news.tag("Fed FAİZ kararını açıkladı", "Koin Bülteni")[1])
        self.assertIsNone(news.tag("New wallet has a nicer font", "Decrypt"))
        self.assertIsNone(news.tag("Board announces meeting on building repairs", "Fed"))

    def test_rank_merges_duplicates_and_drops_old(self):
        found = [("A", item("Bitcoin ETF outflows reach record one billion", 2)),
                 ("B", item("Bitcoin ETF outflows reach record billion", 1)),
                 ("C", item("Ethereum upgrade date confirmed", 1)), ("D", item("Bitcoin old story", 30))]
        got = news.rank(found, NOW)
        self.assertEqual(len(got), 2)
        self.assertEqual(got[0]["sources"], ["A", "B"])

    def test_alert_needs_news_and_move_once(self):
        got = news.rank([("A", item("Bitcoin exchange hacked, funds stolen"))], NOW)
        self.assertEqual(len(news.alerts(got, state(-1.8), [], NOW)), 1)
        self.assertFalse(news.alerts(got, state(-.2), [], NOW))
        self.assertFalse(news.alerts(got, state(-1.8, 1.0), [], NOW))
        self.assertFalse(news.alerts(got, state(-1.8), ["https://x.com/a"], NOW))
        self.assertIn("kesin değil", news.alert_text(*news.alerts(got, state(-1.8), [], NOW)[0]))


if __name__ == "__main__":
    unittest.main()
