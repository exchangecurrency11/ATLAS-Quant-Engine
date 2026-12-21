"""Paper-only, no broker access. All times use candle opening UTC seconds."""
import math

def plan(entry,stop,side):
    sign={'LONG':1,'SHORT':-1}[side]
    risk=sign*(entry-stop)
    if not all(math.isfinite(x) and x>0 for x in (entry,stop)) or not .001<=risk/entry<=.04:
        raise ValueError("Invalid risk")
    return dict(entry=entry,stop=stop,side=side,risk=risk,
                targets=[entry+sign*i*risk for i in (1,2,3)])

def simulate(p,bars,levels=(1,2,3),limit=24,bps=9):
    sign=1 if p['side']=='LONG' else -1
    entry,stop,risk=p['entry'],p['stop'],p['risk']
    left=len(levels) or 1
    exits=[]
    hits=0
    for i,b in enumerate(bars[:limit]):
        if b['t']!=bars[0]['t']+3600*i:raise ValueError('gap')
        if (b['l']<=stop if sign==1 else b['h']>=stop):
            # A gap through the stop gets the worse opening fill.
            exits.extend([min(stop,b['o']) if sign==1 else max(stop,b['o'])]*left)
            reason='SL'
            break
        while hits<len(levels):
            x=p['targets'][levels[hits]-1]
            if (b['h']<x if sign==1 else b['l']>x):break
            exits.append(x)
            hits+=1
            left-=1
        if left==0:
            reason='TP'
            break
        if i+1==limit:
            exits.extend([b['c']]*left)
            reason='TIME'
            break
    else:
        return None
    avg=sum(exits)/len(exits)
    net=(sign*(avg-entry)-(avg+entry)*bps/10000)/risk
    return dict(net=net,hits=hits,reason=reason,hours=i+1)

MODES={'desk1h':((),1),'tp1':((1,),24),'tp2':((2,),24),'tp3':((3,),24),'scale':((1,2,3),24)}

def levels_text(p):
    def f(n):return f'{n:,.2f}'.translate(str.maketrans('.,',',.'))
    return ' · '.join([f"Giriş {f(p['entry'])}",f"SL {f(p['stop'])}"]+
        [f'TP{i} {f(x)} ({i}R)' for i,x in enumerate(p['targets'],1)])

def track(samples):
    """Reference the first recorded decision only, with the following 1H open."""
    out=[]
    for idx,(t,a) in enumerate(samples[:-1]):
        if a['verdict'] not in ('LONG','SHORT'):continue
        bars=[]
        for j,(u,b) in enumerate(samples[idx+1:idx+25]):
            if u!=t+(j+1)*3600 or 'error' in b:break
            bars.append(dict(zip(('o','h','l','c','v'),b['frames']['1hour']['c']),t=u-3600))
        rec={'signal':t,'status':'GAP','actual':None}
        out.append(rec)
        if not bars:continue
        try:p=plan(bars[0]['o'],a['pending']['stop'],a['verdict'])
        except ValueError:
            rec['status']='CANCEL'
            continue
        rec['actual']=p
        rec['result']=simulate(p,bars)
        if rec['result']:rec['status']=rec['result']['reason']
        elif len(bars)==len(samples)-idx-1:rec['status']='OPEN'
    return out
