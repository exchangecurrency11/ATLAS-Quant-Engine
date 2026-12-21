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


def audit(t,price,structures,load):
    m = read(price)
    require(m['ok'] is True and m['provider']=='Coinalyze' and m['exchange']=='Binance'
            and m['market']=='Perpetual Futures', 'wrong market')
    require(t <= stamp(m['checkedAtUTC']) < t+H and stamp(m['checkedAtUTC']) <= time.time()+90,
            'stale main: '+str(m['checkedAtUTC']))
    prices, levels = groups(m), groups(read(structures))
    cache = {}

    def bar(s,k,end):
        key = (s==ETH,end)
        tag = f'{s} {k} {utc(end)}'
        if key not in cache:
            cache[key] = snapshot(load(*key),end,key[0])
        d = cache[key]
        r = d['marketContext'][s]['timeframes'][k]
        c = candle(r,end,k,tag)
        if end==t:
            if s==ETH:
                structure(r['structureData'],t,k,tag)
            else:
                require(hashlib.sha256(price).hexdigest()==d['inputSHA256']['main'],
                        'BTC/SOL main SHA256 mismatch')
                row = prices[s,k]
                require(row['status']=='READY',tag+' not READY')
                compare(c,candle(row,t,k,tag),tag)
                structure(levels[s,k],t,k,tag)
        return c

    report = {}
    for s in PAIRS:
        bars = {k:bar(s,k,t) for k in PERIOD}
        bar(s,'1hour',t-H)  # continuity across adjacent snapshots
        for k,small,n in [('4hour','1hour',4),('daily','4hour',6)]:
            end = t-t%PERIOD[k]
            if end != t:
                compare(bars[k],bar(s,k,end),s+' '+k+' changed since close')
                continue
            seq = [bar(s,small,t-j*PERIOD[small]) for j in reversed(range(n))]
            want = (seq[0][0],max(x[1] for x in seq),min(x[2] for x in seq),
                    seq[-1][3],sum(x[4] for x in seq))
            compare(bars[k],want,s+' '+k+' aggregation')
        report[s] = [bars[k][3] for k in PERIOD]
    require(tuple(report)==PAIRS,'incomplete report inputs')
    return report


def get(path, **params):
    url = 'https://api.github.com/repos/'+os.environ['GITHUB_REPOSITORY']+'/'+path
    headers = {'Authorization':'Bearer '+os.environ['GH_TOKEN'],
               'Accept':'application/vnd.github.raw+json' if path.startswith('contents/') else 'application/vnd.github+json'}
    with urlopen(Request(url+'?'+urlencode(params),headers=headers),timeout=15) as res:
        return res.read()


def run(t):
    replay = os.environ.get("GITHUB_EVENT_NAME") == "push"
    def latest(branch,path=None):
        args = {'sha':branch,'per_page':1}
        if path:
            args['path'] = path
        item = read(get('commits',**args))[0]
        dt = item['commit']['committer']['date']
        print(path or branch,item['sha'],dt,'delay seconds',stamp(dt)-t,flush=True)
        require(t <= stamp(dt) <= time.time()+90, f'{path or branch} delayed: {dt}')
        return item['sha']

    # A deployment may precede this hour's source publication. Test a known
    # complete window on push only. Scheduled and manual checks always use live data.
    ref = '126962145d621557da9561c7b5b9bc6bde49d121' if replay else latest(V7)
    def main(path):
        return get('contents/'+path,ref='b30535ffc607d8bf0317d4d7077bfa3fdc711db6' if replay else latest('main',path))

    def load(eth,end):
        folder = 'forward/eth/' if eth else 'forward/'
        path = folder+'snapshots/'+utc(end).strftime('%Y-%m-%dT%H-00Z.json')
        try:
            return get('contents/'+path,ref=ref)
        except OSError as e:
            raise ValueError(f'{path}: {e}') from e

    return audit(t,main('market_data.json'),main('market_structure_data.json'),load)


def monitor(t):
    for wait in (0,60,120):
        if wait:
            time.sleep(wait)
        try:
            report = run(t)
            print('Verified',utc(t),report)
            with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:
                print(f'### ATLAS • {utc(t).isoformat()}\n\n| Asset | 1H | 4H | Daily |\n|---|---:|---:|---:|',file=f)
                for s,values in report.items():
                    print(s,*values,sep=' | ',file=f)
            return
        except Exception as e:
            error = f'{type(e).__name__}: {e}'.replace('\n',' ')[:400]
            print('Attempt failed:',error,flush=True)
    print(f'::error::ATLAS {utc(t)} | 3 deneme başarısız | {error}')
    raise SystemExit(1)


if __name__=='__main__':
    now = int(time.time())
    if os.environ.get('GITHUB_EVENT_NAME') == 'push':
        print('Deployment replay only, NOT a live health check')
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:
            print('**Deployment test only — historical replay**',file=f)
        monitor(1797840000)
    else:
        monitor(now-now%H)
