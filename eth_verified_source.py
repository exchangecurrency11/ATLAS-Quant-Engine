#!/usr/bin/env python3
"""Shared read-only ETH source loader for the V9.1 and V9.2 paper shadows.

Uses the same recovery rule as ETH V7: only an isolated DAILY VOLUME mismatch
on an already completed past day may be replaced, and only by the checksummed
Binance USD-M archive for that whole day. Every other mismatch still refuses
the hour. No tolerance is widened. No orders, alerts or historical backfill.
"""
from eth_v7_hourly_observer import (
    PERIODS, DailyVolumeMismatch, coinalyze_klines, validate_sources,
    verify_past_day
)


def load_verified_eth_sources(target, now, api_key):
    """Return (raw sources, recovery evidence or None)."""
    raw = {tf: coinalyze_klines(tf, now, api_key) for tf in PERIODS}
    try:
        validate_sources(raw, target, now)
        return raw, None
    except DailyVolumeMismatch as mismatch:
        print("ETH_SOURCE_DAILY_VOLUME_RECOVERY", mismatch, flush=True)
        verified, proof = verify_past_day(raw, mismatch.start, target, now)
        return verified, {
            "reason": str(mismatch),
            "dateUTC": proof["dateUTC"],
            "archiveZipSHA256": {k: v["zipSha256"]
                                 for k, v in proof["archive"].items()},
            "originalSHA256": proof["originalSHA256"],
            "discrepancyCount": len(proof["discrepancies"]),
        }
