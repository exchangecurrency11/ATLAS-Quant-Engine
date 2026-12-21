"""Frozen ETH 4H EMA20/50+BOS+PB+FVG paper-only forward, no orders."""
import json, math, csv, io, hashlib
from datetime import datetime, timezone, timedelta, date
from pathlib import Path
from zipfile import ZipFile
from download_binance_um_history import get,download_month,aggregate
from market_structure import analyze,average_true_range
from backtest_retest_long_v4 import earliest_stop,reaction_confirmed
from signal_quality_v7 import evaluate_bos_quality
H=3600; F=14400; D=86400
START=int(datetime(2026,12,22,tzinfo=timezone.utc).timestamp())
BASE=Path("forward/eth_bos_pb_20261222")
SEED="2026-06-01"
def daily(day):
    url=f"https://data.binance.vision/data/futures/um/daily/klines/ETHUSDT/1h/ETHUSDT-1h-{day}.zip"
    blob=get(url); digest=hashlib.sha256(blob).hexdigest()
    assert digest==get(url+".CHECKSUM",max_size=2000).decode("utf-8-sig").split()[0].lower()
    rows=[]
    with ZipFile(io.BytesIO(blob)) as z:
        names=[n for n in z.namelist() if n.endswith(".csv")]
        assert len(names)==1 and names[0].split("/")[-1]==f"ETHUSDT-1h-{day}.csv"
        for a in csv.reader(io.StringIO(z.read(names[0]).decode("utf-8-sig"))):
            if not a or a[0].lower().replace("_"," ")=="open time":continue
            t=int(a[0]);t=t//1000000 if t>=10**15 else t//1000
            rows.append(dict(zip(("o","h","l","c","v"),map(float,a[1:6])),t=t))
    st=int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())
    assert len(rows)==24 and all(x["t"]==st+i*H and all(math.isfinite(x[k]) for k in ("o","h","l","c","v")) and 0<x["l"]<=min(x["o"],x["c"])<=max(x["o"],x["c"])<=x["h"] and x["v"]>=0 for i,x in enumerate(rows))
    return dict(sha256=digest,url=url,bars=rows)
def indicators(rows):
    a=b=c=d=rows[0]['c']
    sig=g=l=0
    for i,x in enumerate(rows):
        p=x['c']
        a=2/13*p+(1-2/13)*a
        b=2/27*p+(1-2/27)*b
        c=2/21*p+(1-2/21)*c
        d=2/51*p+(1-2/51)*d
        if i:
            sig=.2*(a-b)+.8*sig
            diff=p-rows[i-1]['c']
            if i<=14:
                g+=max(0,diff);l+=max(0,-diff)
                if i==14:g/=14;l/=14
            else:
                g=(g*13+max(0,diff))/14;l=(l*13+max(0,-diff))/14
        rsi=100-100/(1+g/l) if l else (100 if g else 50)
        hist=a-b-sig
        votes=sum((z>0)-(z<0) for z in (p-c,p-d,hist,rsi-50))
        yield dict(EMA20=c,EMA50=d,RSI14=rsi,hist=hist,bias=1 if votes>=3 else -1 if votes<=-3 else 0,trend=1 if p>c>d else -1 if p<c<d else 0)

def replay(h):
    f,d=aggregate(h,F),aggregate(h,D);fi,di=list(indicators(f)),list(indicators(d))
    active=None;busy=0;records=[];pending=[];events=[]
    for i in range(249,len(f)):
        b=f[i];t=b["t"]+F
        if t<START or t<busy:continue
        x=fi[i];z=di[(i+1)//6-1]
        if active and i-active[0]>3:active=None
        if active:
            j,e,s=active
            if reaction_confirmed(e["direction"],b,f[i-1],e["brokenLevel"]):
                active=None
                stop=earliest_stop(e["direction"],f[j],b,average_true_range(f,i))
                if x["trend"]==z["trend"]==s and .001<=s*(b["c"]-stop)/b["c"]<=.04:
                    k=(i+1)*4; side="LONG" if s==1 else "SHORT"
                    if k>=len(h):
                        pending.append(dict(t=t,side=side,stop=stop,status="WAIT_NEXT_OPEN"));break
                    entry=h[k]["o"];risk=s*(entry-stop)
                    if .001<=risk/entry<=.04:
                        vals=[]
                        for rows,n,tf in [(f,i+1,"4hour"),(d,(i+1)//6,"daily")]:
                            for q in analyze(rows[max(0,n-250):n],tf,as_of=t)["fvg"]:
                                if q["state"]=="filled" or q["side"]!=("bearish" if s==1 else "bullish"):continue
                                price=q["low"] if s==1 else q["high"]
                                if s*(price-entry)>entry*.00181:vals.append(price)
                        target=entry+s*3*risk
                        if vals:
                            near=min(vals,key=lambda p:abs(p-entry))
                            if 1.5<=s*(near-entry)/risk<=3:target=near
                        rec=dict(t=t,side=side,entry=entry,stop=stop,target=target)
                        reason=None
                        for u,a in enumerate(h[k:k+24]):
                            if (a["l"]<=stop if s==1 else a["h"]>=stop):
                                price=min(stop,a["o"]) if s==1 else max(stop,a["o"]);reason="SL";break
                            if (a["h"]>=target if s==1 else a["l"]<=target):
                                price=target;reason="TP";break
                            if u==23:price=a["c"];reason="TIME";break
                        if reason is None:pending.append(dict(rec,status="OPEN"));break
                        busy=t+(u+1)*H;records.append(dict(rec,netR=(s*(price-entry)-.0009*(price+entry))/risk,exit=price,exitTime=busy,reason=reason))
                        continue
        if not f[i-1]["v"] or b["v"]/f[i-1]["v"]<1.2:continue
        s=1 if x["RSI14"]>50 and x["hist"]>0 else -1 if x["RSI14"]<50 and x["hist"]<0 else 0
        if not s or x["bias"]!=s or z["bias"]!=s:continue
        win=f[i-249:i+1]
        for e in analyze(win,"4hour",as_of=t)["structure"]:
            if e["event"]=="BOS" and e["at"]+F==t and e["direction"]==("bullish" if s==1 else "bearish") and evaluate_bos_quality(win,e,x,max_extension_atr=float("inf"))["passed"]:
                active=(i,e,s);events.append(dict(t=t,side=e["direction"],level=e["brokenLevel"]));break
    return records,pending,events
def stats(records):
    r=sorted(records,key=lambda x:x["exitTime"]);g=sum(max(0,x["netR"]) for x in r);l=-sum(min(0,x["netR"]) for x in r)
    b=p=dd=0
    for x in r:b+=x["netR"];p=max(p,b);dd=max(dd,p-b)
    return dict(trades=len(r),wins=sum(x["netR"]>0 for x in r),netR=b,maxDD_R=dd,profitFactor=g/l if l else None)
def main():
    BASE.mkdir(parents=True,exist_ok=True)
    path=BASE/"archive.json"; archive=json.loads(path.read_text()) if path.exists() else {"seed":{},"days":{}}
    for n in range(6,12):
        ym=f"2026-{n:02}"
        if ym not in archive["seed"]:
            _,_,rows,meta=download_month("ETHUSDT",ym);archive["seed"][ym]=dict(meta,bars=rows)
    end=datetime.now(timezone.utc).date(); cap=date(2027,3,22); end=min(end,cap)
    day=date(2026,12,1)
    while day<end:
        key=day.isoformat()
        if key not in archive["days"]:archive["days"][key]=daily(key)
        day+=timedelta(days=1)
    h=[r for k,v in sorted(archive["seed"].items()) for r in v["bars"]]+[r for k,v in sorted(archive["days"].items()) for r in v["bars"]]
    assert all(r["t"]==h[0]["t"]+i*H for i,r in enumerate(h))
    records,pending,events=replay(h)
    end_ts=h[-1]["t"]+H
    result=dict(frozenStartUTC="2026-12-22T00:00:00Z",lastVerifiedCloseUTC=datetime.fromtimestamp(end_ts,timezone.utc).isoformat(),forwardHours=max(0,(end_ts-START)//H),brokerOrders=False,model="ETH EMA20/50 + BOS + 3x4H PB + FVG 1.5-3R else 3R; 24h; 9bps each side; no funding",records=records,pending=pending,events=events,stats=stats(records),milestones={})
    for n in (30,60,90):
        cutoff=START+n*D;result["milestones"][str(n)]=dict(complete=end_ts>=cutoff,stats=stats([x for x in records if x["exitTime"]<=min(cutoff,end_ts)]))
    path.write_text(json.dumps(archive,separators=(",",":")))
    (BASE/"latest.json").write_text(json.dumps(result,indent=2))
    print(json.dumps({k:result[k] for k in ("forwardHours","stats","milestones")}))
if __name__=="__main__":main()
