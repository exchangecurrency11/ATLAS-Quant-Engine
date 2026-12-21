"""Replicate V7 entries. The final 12 months are a separate validation block."""
import json,sys,os
from datetime import datetime,timezone
from concurrent.futures import ThreadPoolExecutor
from targets import plan,simulate,MODES
from download_binance_um_history import download_month,aggregate,months_inclusive,month_start,month_end
from backtest_retest_long_v4 import replay_pair,ema
from signal_quality_v7 import evaluate_bos_quality,evaluate_retest_quality

def main(symbol):
    months=months_inclusive("2024-09","2026-11")
    with ThreadPoolExecutor(4) as pool:
        raw=list(pool.map(lambda m:download_month(symbol,m),months))
    h=[b for _,_,rows,_ in raw for b in rows]
    end=month_end(months[-1])
    assert all(b['t']==month_start(months[0])+i*3600 for i,b in enumerate(h))
    f,d=[aggregate(h,n) for n in (14400,86400)]
    r=replay_pair(h,f,d,as_of=end,bos_quality_filter=evaluate_bos_quality,
                  retest_quality_filter=evaluate_retest_quality)
    out=[]
    for trade in r['trades']:
        t=trade['entryOpenUTC']
        if not month_start('2024-12')<=t<=end-86400:continue
        if t<month_start('2025-12')<t+86400:continue
        side='LONG' if trade['side']=='bullish' else 'SHORT'
        p=plan(trade['entry'],trade['stop'],side)
        pos=(t-h[0]['t'])//3600
        window=h[pos:pos+24]
        assert window[0]['o']==p['entry'] and trade['retestKnownUTC']==t
        aligned=True
        for series,sec in [(h,3600),(f,14400),(d,86400)]:
            prices=[x['c'] for x in series if x['t']+sec<=t]
            a,b=ema(prices,20),ema(prices,50)
            aligned &= prices[-1]>a>b if side=='LONG' else prices[-1]<a<b
        close=h[pos-1]['c']
        aligned &= .001<=(1 if side=='LONG' else -1)*(close-p['stop'])/close<=.04
        scores={k:simulate(p,window,levels,hold) for k,(levels,hold) in MODES.items()}
        out.append(dict(symbol=symbol,t=t,aligned=aligned,**p,scores=scores,bars=window))
    data=dict(archives=[x[3] for x in raw],rows=out)
    with open(symbol+'.json','w') as z:json.dump(data,z)
    print('CHECK',symbol,len(h),len(raw),len(out),flush=True)
    for before in (True,False):
        subset=[x for x in out if (x['t']<month_start('2025-12'))==before]
        for strict in (False,True):
            trades=[x for x in subset if x['aligned'] or not strict]
            print('STATS',symbol,'A' if before else 'B',int(strict),len(trades),
                  [sum(x['scores']['scale']['hits']>=j for x in trades) for j in (1,2,3)],
                  [round(sum(x['scores'][k]['net'] for x in trades),4) for k in MODES],flush=True)
    for x in out:
        print('PATH',symbol,x['t'],x['side'],x['entry'],x['stop'],int(x['aligned']),
              x['scores']['scale']['hits'],*[round(x['scores'][k]['net'],5) for k in MODES])
if __name__=='__main__':main(sys.argv[1])
