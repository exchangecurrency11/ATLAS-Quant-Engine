"""Frozen ETH V4 Adaptive Momentum paper-only forward, no orders."""
import json, math, csv, io, hashlib
from datetime import datetime, timezone, timedelta, date
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from functools import cache
import functools,bisect
from zipfile import ZipFile
from download_binance_um_history import get,download_month,aggregate,months_inclusive
from market_structure import analyze,average_true_range
from backtest_retest_long_v4 import earliest_stop,reaction_confirmed
from signal_quality_v7 import evaluate_bos_quality
H=3600; F=14400; D=86400; W=604800; ANCHOR=4*D
START=int(datetime(2026,12,22,tzinfo=timezone.utc).timestamp())
BASE=Path("forward/eth_v4_20261222")
LEGACY=Path("forward/eth_bos_pb_20261222/archive.json")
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

def weeks(h):
    first=next(i for i,x in enumerate(h) if (x["t"]-ANCHOR)%W==0)
    h=h[first:];n=len(h)//168*168
    return [dict(t=z["t"]+ANCHOR,**{k:v for k,v in z.items() if k!="t"}) for z in aggregate([dict(x,t=x["t"]-ANCHOR) for x in h[:n]],W)]
def plan(entry,stop,side):
    s=1 if side=="LONG" else -1
    risk=s*(entry-stop)
    if not all(math.isfinite(x) and x>0 for x in (entry,stop)) or not .001<=risk/entry<=.04:raise ValueError("invalid risk")
    return dict(entry=entry,stop=stop,side=side,risk=risk,targets=[entry+s*j*risk for j in (1,2,3)])
class Study:
 def __init__(self,h,start=START):
  self.sym="ETHUSDT";self.h=h;self.f=aggregate(h,F);self.d=aggregate(h,D);self.w=weeks(h)
  self.fi=list(indicators(self.f));self.di=list(indicators(self.d));self.wi=list(indicators(self.w));self.hi=list(indicators(h))
  self.wtimes=[x['t']+W for x in self.w];self.start=max(start,self.w[54]['t']+W);self.end=h[-1]['t']+H
  self.events={};self.choch={}
  for i,a in enumerate(self.f):
   t=a['t']+F
   if t<self.start or i<249:continue
   x=self.fi[i];window=self.f[i-249:i+1]
   for e in self.structure(i)['structure']:
    if e['at']!=a['t']:continue
    if e['event']=='CHoCH':self.choch[i]=e['direction'];continue
    if e['event']!='BOS':continue
    q=evaluate_bos_quality(window,e,x,min_rvol20=0,max_extension_atr=float('inf'))
    if q['passed']:self.events[i]=(e,1 if e['direction']=='bullish' else -1,q['features']['relativeVolume20'])
 @functools.cache
 def structure(self,i):
  return analyze(self.f[max(0,i-249):i+1],'4hour',as_of=self.f[i]['t']+F)
 def higher(self,t):
  j=(t-self.d[0]['t'])//D-1; k=bisect.bisect_right(self.wtimes,t)-1
  return self.di[j],self.wi[k]
 def score(self,i,s,e,pb=False):
  a=self.f[i];t=a['t']+F;x=self.fi[i];di,wi=self.higher(t)
  w=self.f[max(0,i-20):i];rv=a['v']/(sum(z['v'] for z in w)/len(w))
  v=rv>=1.2 and a['v']>=1.2*self.f[i-1]['v']
  z=self.structure(i-1);side=e['direction']
  def touch(q):return a['l']<=q['high'] and a['h']>=q['low']
  ob=any(q['state']!='invalidated' and q['side']==side and touch(q['body']) for q in z['orderBlocks'])
  gap=any(q['state']!='filled' and q['side']==side and touch(q) for q in z['fvg'])
  return 20+10*(wi['trend']==s and wi['bias']==s)+15*(di['trend']==s and di['bias']==s)+15*(x['trend']==s)+15*v+10*((x['RSI14']-50)*s>0 and x['hist']*s>0)+5*ob+5*gap+5*pb
 def valid_base(self,i,s,rv=None):
  a=self.f[i];x=self.fi[i];di,wi=self.higher(a['t']+F)
  if rv is None:rv=a['v']/(sum(z['v'] for z in self.f[i-20:i])/20)
  return rv>=1.2 and a['v']>=1.2*self.f[i-1]['v'] and (x['RSI14']-50)*s>0 and x['hist']*s>0 and x['bias']==s and x['trend']==s and di['trend']==s and di['bias']==s
 def target_fvg(self,i,t,s,p):
  vals=[]
  for bars,n,tf in [(self.f,i+1,'4hour'),(self.d,(t-self.d[0]['t'])//D,'daily')]:
   for q in analyze(bars[max(0,n-250):n],tf,as_of=t)['fvg']:
    if q['state']=='filled' or q['side']!=('bearish' if s==1 else 'bullish'):continue
    price=q['low'] if s==1 else q['high']
    if s*(price-p['entry'])>p['entry']*.00181:vals.append(price)
  if vals:
   x=min(vals,key=lambda x:abs(x-p['entry']))
   if 1.5<=s*(x-p['entry'])/p['risk']<=3:return x
  return p['targets'][2]
 def dynamic(self,p,k):
  s=1 if p['side']=='LONG' else -1;entry=p['entry'];stop=p['stop'];target=p['targets'][2]
  for j,b in enumerate(self.h[k:k+72]):
   if (b['l']<=stop if s==1 else b['h']>=stop):price=min(stop,b['o']) if s==1 else max(stop,b['o']);reason='SL';break
   if (b['h']>=target if s==1 else b['l']<=target):price=target;reason='TP';break
   if j==71:price=b['c'];reason='TIME';break
   if j+1>=24 and ((j+1==24) or (k+j+1)%4==0):
    t=b['t']+H;i=(t-self.f[0]['t'])//F-1;a=self.f[i];x=self.fi[i];di,_=self.higher(t)
    avg=sum(z['v'] for z in self.f[i-20:i])/20;rv=a['v']/avg;adverse=s*(a['c']-self.f[i-1]['c'])<0
    broken=(rv>=1.2 and adverse and s*(a['c']-a['o'])<0) or (rv<=.8 and adverse and a['v']<self.f[i-1]['v'])
    choch=self.choch.get(i)==('bearish' if s==1 else 'bullish')
    if x['trend']!=s or di['bias']!=s or broken or choch:
     if k+j+1>=len(self.h):return None
     price=self.h[k+j+1]['o'];reason='DYN';break
  else:return None
  return dict(net=(s*(price-entry)-.0009*(entry+price))/p['risk'],hours=j+1,reason=reason)
 def run(self,mode):
  active=None;busy=0;records=[];pending=[]
  for i,a in enumerate(self.f):
   t=a['t']+F
   if t<self.start or t>=self.end:continue
   if t<busy:active=None;continue
   if active and i-active[0]>3:active=None
   candidate=None;event=self.events.get(i)
   if active:
    j,e,s,rv=active
    if reaction_confirmed(e['direction'],a,self.f[i-1],e['brokenLevel']):
     if mode=='OLD':
      di,_=self.higher(t)
      if self.fi[i]['trend']==di['trend']==s:candidate=(j,e,s,True)
     elif self.score(i,s,e,True)>=75:candidate=(j,e,s,True)
     active=None
   if not candidate and event:
    e,s,rv=event
    if mode=='OLD':
     if rv>=1.2 and a['v']>=1.2*self.f[i-1]['v']:
      x=self.fi[i];di,_=self.higher(t)
      if (x['RSI14']-50)*s>0 and x['hist']*s>0 and x['bias']==di['bias']==s:active=(i,e,s,rv)
    elif mode=='V1':
     if self.valid_base(i,s,rv):candidate=(i,e,s,False)
    else:
     if self.score(i,s,e)>=75:candidate=(i,e,s,False)
     else:active=(i,e,s,rv)
   if not candidate:continue
   j,e,s,pb=candidate
   stop=earliest_stop(e['direction'],self.f[j],a,average_true_range(self.f,i))
   if not .001<=s*(a['c']-stop)/a['c']<=.04:continue
   k=(t-self.h[0]['t'])//H
   if mode=='V4':
    found=None
    for u in range(k,min(k+4,len(self.h)-1)):
     b=self.h[u];x=self.hi[u]
     if s*(b['c']-b['o'])>0 and s*(b['c']-self.h[u-1]['c'])>0 and s*(b['c']-e['brokenLevel'])>0 and x['trend']==s:
      found=u+1;break
    if found is None:continue
    k=found
   try:p=plan(self.h[k]['o'],stop,'LONG' if s==1 else 'SHORT')
   except ValueError:continue
   if mode=='OLD':
    level=self.target_fvg(i,t,s,p);r=simulate(dict(p,targets=[level]),self.h[k:k+24],(1,),limit=24)
   elif mode in ('V3','V4'):level=p['targets'][2];r=self.dynamic(p,k)
   else:level=p['targets'][2];r=simulate(p,self.h[k:k+24],(3,),limit=24)
   rec=dict(t=self.h[k]['t'],asset=self.sym,side=p['side'],entry=p['entry'],stop=stop,target=level,score=self.score(i,s,e,pb) if mode not in ('V1','OLD') else None)
   active=None
   if not r:pending.append(rec);busy=self.end;continue
   records.append(dict(rec,**r));busy=self.h[k]['t']+r['hours']*H
  return dict(records=records,pending=pending)
def stats(records):
    r=sorted(records,key=lambda x:x["t"]+x["hours"]*H);g=sum(max(0,x["net"]) for x in r);l=-sum(min(0,x["net"]) for x in r);b=p=dd=0
    for x in r:b+=x["net"];p=max(p,b);dd=max(dd,p-b)
    return dict(trades=len(r),wins=sum(x["net"]>0 for x in r),netR=b,maxDD_R=dd,profitFactor=g/l if l else None)
def main():
    BASE.mkdir(parents=True,exist_ok=True)
    path=BASE/"archive.json"
    archive=json.loads(path.read_text()) if path.exists() else (json.loads(LEGACY.read_text()) if LEGACY.exists() else {"seed":{},"days":{}})
    def month(ym):
        _,_,rows,meta=download_month("ETHUSDT",ym)
        return ym,dict(meta,bars=rows)
    missing=[ym for ym in months_inclusive("2022-09","2026-11") if ym not in archive["seed"]]
    with ThreadPoolExecutor(max_workers=6) as pool:
        for ym,v in pool.map(month,missing):archive["seed"][ym]=v
    end=min(datetime.now(timezone.utc).date(),date(2027,3,22))
    day=date(2026,12,1)
    while day<end:
        key=day.isoformat()
        if key not in archive["days"]:archive["days"][key]=daily(key)
        day+=timedelta(days=1)
    h=[r for k,v in sorted(archive["seed"].items()) for r in v["bars"]]+[r for k,v in sorted(archive["days"].items()) for r in v["bars"]]
    assert h[0]["t"]==int(datetime(2022,9,1,tzinfo=timezone.utc).timestamp())
    assert all(r["t"]==h[0]["t"]+i*H and all(math.isfinite(r[k]) for k in ("o","h","l","c","v")) and 0<r["l"]<=min(r["o"],r["c"])<=max(r["o"],r["c"])<=r["h"] and r["v"]>=0 for i,r in enumerate(h))
    s=Study(h);out=s.run("V4");records=out["records"];pending=out["pending"]
    assert all(x["t"]>=START for x in records+pending)
    end_ts=h[-1]["t"]+H
    result=dict(frozenStartUTC="2026-12-22T00:00:00Z",lastVerifiedCloseUTC=datetime.fromtimestamp(end_ts,timezone.utc).isoformat(),forwardHours=max(0,(end_ts-START)//H),brokerOrders=False,model="V4 Adaptive Momentum score>=75, 4H BOS>=0.2ATR, 1H entry confirmation, 3R, 24-72h dynamic exit, 9bps per side, funding excluded",records=records,pending=pending,stats=stats(records),milestones={})
    for n in (30,60,90):
        cutoff=START+n*D;result["milestones"][str(n)]=dict(complete=end_ts>=cutoff,stats=stats([x for x in records if x["t"]+x["hours"]*H<=min(cutoff,end_ts)]))
    path.write_text(json.dumps(archive,separators=(",",":")))
    (BASE/"latest.json").write_text(json.dumps(result,indent=2))
    print(json.dumps({k:result[k] for k in ("forwardHours","stats","milestones")}))
if __name__=="__main__":main()
