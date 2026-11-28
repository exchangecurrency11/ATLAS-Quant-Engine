#!/usr/bin/env python3
"""Build an independent market_structure_data.json from live, CLOSED Coinalyze history.

Reads three history_*.json files downloaded from our Cloudflare Worker and
verifies every symbol/timeframe against existing market_data.json. This is an
additional analysis artifact: publishing market_data.json never depends on it.
"""
from datetime import datetime, timezone
from decimal import Decimal
import json
import time

from market_structure import (
    ALLOWED, OHLCV, SECONDS, analysis_bars, analyze_closed_bars,
    exact_closed_candles, normalize_ohlcv, unique_json_object,
)

MARKET_FIELDS = ("open", "high", "low", "close", "volume")


def iso(unix_seconds):
    return datetime.fromtimestamp(unix_seconds, timezone.utc).isoformat().replace("+00:00", "Z")


def main():
    now = int(time.time())
    with open("market_data.json", encoding="utf-8") as f:
        published = json.load(f, parse_float=Decimal, object_pairs_hook=unique_json_object)
    results = published.get("results")
    if published.get("ok") is not True or not isinstance(results, list) or len(results) < 6:
        raise ValueError("Existing market_data.json does not contain all six READY groups")
    expected = {}
    for row in results:
        pair = (row["symbol"], row["interval"])
        if pair[0] not in ALLOWED or pair[1] not in SECONDS or pair in expected or row["status"] != "READY":
            raise ValueError("Existing market snapshot has an unexpected, duplicate or non-READY group")
        expected[pair] = row

    summaries = []
    for interval, seconds in SECONDS.items():
        with open(f"history_{interval}.json", encoding="utf-8") as f:
            payload = json.load(f, parse_float=Decimal, object_pairs_hook=unique_json_object)
        if not isinstance(payload, list) or len(payload) != 2:
            raise ValueError(f"Unexpected {interval} history shape")
        if {item.get("symbol") for item in payload} != ALLOWED:
            raise ValueError(f"Unexpected {interval} symbols")
        for item in payload:
            symbol = item["symbol"]
            bars = exact_closed_candles(item.get("history"), interval, as_of=now)
            expected_close = now // seconds * seconds
            if len(bars) < 250:
                raise ValueError(f"Insufficient closed history for {symbol} {interval}")
            latest = bars[-1]
            if latest["t"] + seconds != expected_close:
                raise ValueError(f"STALE HISTORY {symbol} {interval}")

            existing = expected[symbol, interval]
            last_close = datetime.fromisoformat(
                existing["closeTimeUTC"].replace("Z", "+00:00")
            )
            if last_close.utcoffset() != timezone.utc.utcoffset(None):
                raise ValueError("Market snapshot closure must use UTC")
            if last_close != datetime.fromtimestamp(expected_close, timezone.utc):
                raise ValueError(f"History differs from published market snapshot for {symbol} {interval}")
            candle = existing.get("candle")
            if not isinstance(candle, dict):
                raise ValueError(f"Malformed OHLCV candle for {symbol} {interval}")
            market_values = normalize_ohlcv(candle, MARKET_FIELDS)
            for key, field, value in zip(OHLCV, MARKET_FIELDS, market_values):
                if latest[key] != value:
                    raise ValueError(f"OHLCV mismatch for {symbol} {interval}: {field}")

            a = analyze_closed_bars(analysis_bars(bars), interval)
            active_obs = [ob for ob in a["orderBlocks"] if ob["state"] != "invalidated"]
            open_fvgs = [gap for gap in a["fvg"] if gap["state"] == "open"]
            summaries.append({
                "symbol": symbol,
                "interval": interval,
                "status": "READY",
                "lastCloseTimeUTC": iso(a["lastCloseTimeUTC"]),
                "closedCandles": a["closedCandles"],
                "structure": a["structure"][-12:],
                "candidateOrderBlocks": active_obs[-12:],
                "recentInvalidatedOrderBlocks": [
                    ob for ob in a["orderBlocks"] if ob["state"] == "invalidated"
                ][-3:],
                "openFVG": open_fvgs[-12:],
                "liquidity": a["liquidity"][-12:],
                "counts": {
                    "activeCandidateOB": len(active_obs),
                    "openFVG": len(open_fvgs),
                    "structureEventsInLookback": len(a["structure"]),
                }
            })
            print(f"VERIFIED {symbol} {interval}: {a['closedCandles']} closed candles; "
                  f"{len(active_obs)} active OB candidates; {len(open_fvgs)} open FVG")

    result = {
        "schemaVersion": 1,
        "source": "Coinalyze (third-party Binance perpetual OHLCV)",
        "method": "Heuristic swing pivots, BOS/CHoCH, three-candle FVG, candidate order blocks. Not confirmed institutional orders; no order-book data.",
        "results": summaries,
    }
    # No current timestamp: an unchanged structure analysis won't create a new commit.
    serialized = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    with open("market_structure_data.json", "w", encoding="utf-8") as f:
        f.write(serialized + "\n")


if __name__ == "__main__":
    main()
