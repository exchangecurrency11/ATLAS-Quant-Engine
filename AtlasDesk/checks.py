"""Read-only hourly audit. No model calls, trades or writes to market data."""
import hashlib
import json
import math
import os
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen

H = 3600
V7 = 'experiment/v7-signal-quality-20261103'
BTC, ETH, SOL = PAIRS = tuple(x + 'USDT_PERP.A' for x in ('BTC','ETH','SOL'))
PERIOD = {'1hour':H, '4hour':4*H, 'daily':24*H}
FIELDS = ('open','high','low','close','volume')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def utc(t):
    return datetime.fromtimestamp(t, timezone.utc)


def stamp(x):
    if type(x) in (int, float):
        return x
    d = datetime.fromisoformat(x.replace('Z','+00:00'))
    require(d.tzinfo is not None, 'missing UTC offset')
    return d.timestamp()


def unique(items):
    out = {}
    for k,v in items:
        require(k not in out, 'duplicate JSON field '+k)
        out[k] = v
    return out


def read(raw):
    return json.loads(raw, object_pairs_hook=unique)


def groups(d):
    out = {}
    for r in d['results']:
        key = r['symbol'], r['interval']
        require(key not in out, f'duplicate candle {key}')
        out[key] = r
    for s in (BTC,SOL):
        for k in PERIOD:
            require((s,k) in out, f'missing {s} {k}')
    return out


def number(v):
    return type(v) in (int,float) and math.isfinite(v)


def candle(row, t, k, tag):
    end = t - t % PERIOD[k]
    require(stamp(row['closeTimeUTC']) == end, tag+' wrong close time')
    c = tuple(row['candle'][f] for f in FIELDS)
    o,h,l,x,v = c
    require(all(map(number,c)) and 0 < l <= min(o,x) <= max(o,x) <= h
            and v >= 0, tag+' invalid OHLCV')
    i = row['indicators']
    require(all(number(i[z]) for z in ('RSI14','EMA20','EMA50','EMA200','MACDHistogram'))
            and 0 <= i['RSI14'] <= 100, tag+' invalid indicators')
    return c


def structure(row,t,k,tag):
    require(row['status']=='READY' and stamp(row['lastCloseTimeUTC']) == t-t%PERIOD[k],
            tag+' stale or unavailable structure')


def snapshot(raw,t,eth):
    d = read(raw)
    tag = ('ETH' if eth else 'BTC/SOL')+' '+utc(t).isoformat()
    require(d['status']=='VERIFIED_PAPER_OBSERVATION' and stamp(d['targetClosed1HUTC'])==t
            and t < stamp(d['observedAtUTC']) < t+H and stamp(d['observedAtUTC']) <= time.time()+90,
            tag+' missing or late observation')
    if eth:
        require(d['symbol']==ETH and d['paperForwardObservation'] is True, tag+' wrong ETH source')
        cross = d['crossTimeframeOHLCVVerifiedLast5']
        require(cross['1H_matches_4H']==cross['1H_matches_daily']==5, tag+' ETH cross-check')
    hashes = d['sourceSHA256' if eth else 'inputSHA256']
    for k in PERIOD:
        require(re.fullmatch('[0-9a-fA-F]{64}', hashes[k]), tag+' invalid SHA256 '+k)
    return d


def compare(a,b,tag):
    for k,x,y in zip(FIELDS,a,b):
        require(math.isclose(x,y,rel_tol=2e-6 if k=='volume' else 1e-10,abs_tol=1e-6),
                f'{tag} {k} mismatch {x} vs {y}')


