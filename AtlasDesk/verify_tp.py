"""Recalculate scores from workflow artifact without contacting an exchange."""
import json,sys,math,statistics
from pathlib import Path
from datetime import datetime, timezone
from targets import *

def audit(base):
    rows=[]
    for asset in ('BTCUSDT','ETHUSDT','SOLUSDT'):
        data=json.loads((Path(base)/(asset+'.json')).read_text())
        assert len(data['archives'])==27
        for x in data['rows']:
            assert x['symbol']==asset
            p=plan(x['entry'],x['stop'],x['side'])
            assert len(x['bars'])==24 and x['bars'][0]['o']==x['entry']
            for j,b in enumerate(x['bars']):
                assert b['t']==x['t']+j*3600 and 0<b['l']<=min(b['o'],b['c'])<=max(b['o'],b['c'])<=b['h']
            for k,(levels,hold) in MODES.items():
                z=simulate(p,x['bars'],levels,hold)
                assert abs(z['net']-x['scores'][k]['net'])<1e-7 and z['hits']==x['scores'][k]['hits']
            rows.append(x)
    assert len(set((x['symbol'],x['t']) for x in rows))==len(rows)
    return rows
if __name__=='__main__':
    rows=audit(sys.argv[1])
    for sym in ['BTCUSDT','ETHUSDT','SOLUSDT','ALL']:
        for strict in [False,True]:
            sub=[x for x in rows if (x['symbol']==sym or sym=='ALL') and (not strict or x['aligned'])]
            print(sym,strict,len(sub),[sum(x['scores']['scale']['hits']>=j for x in sub) for j in (1,2,3)],
                  {k:round(sum(x['scores'][k]['net'] for x in sub),4) for k in MODES})
