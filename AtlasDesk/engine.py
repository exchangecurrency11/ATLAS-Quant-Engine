"""ATLAS Desk. Read-only GitHub inputs, independent per-asset checks."""
import functools, sqlite3, xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
from checks import *
from targets import plan

API='https://api.github.com/repos/exchangecurrency11/ATLAS-Quant-Engine/'
TF=('daily','4hour','1hour')
MAIN='market_data.json'
STRUCT='market_structure_data.json'

def download(url,github=False):
    headers={'User-Agent':'AtlasDesk/1.0'}
    if github:
        headers['Accept']='application/vnd.github.raw+json'
        if os.getenv('GITHUB_TOKEN'):
            headers['Authorization']='Bearer '+os.environ['GITHUB_TOKEN']
    with urlopen(Request(url,headers=headers),timeout=12) as r:
        return r.read(4000000)

class Source:
    def __init__(self,t,folder=None):
        self.t,self.folder,self.refs=t,folder,{}
        if folder:
            self.refs=read((folder/'refs.json').read_bytes())

    def fetch(self,path,branch):
        if self.folder:
            return (self.folder/path).read_bytes()
        key=path if branch=='main' else 'v7'
        if key not in self.refs:
            q=dict(sha=branch,per_page=1)
            if branch=='main':
                q['path']=path
            d=read(download(API+'commits?'+urlencode(q),True))[0]
            date=stamp(d['commit']['committer']['date'])
            require(self.t<=date<=time.time()+90,key+' commit zamanı uyuşmuyor')
            self.refs[key]=d['sha']
        return download(API+'contents/'+path+'?ref='+self.refs[key],True)

    @functools.lru_cache(maxsize=4)
    def main(self,path):
        data=self.fetch(path,'main')
        return read(data),hashlib.sha256(data).hexdigest()

    @functools.lru_cache(maxsize=36)
    def doc(self,eth,t):
        path=('forward/eth/' if eth else 'forward/')+'snapshots/'+utc(t).strftime('%Y-%m-%dT%H-00Z.json')
        return snapshot(self.fetch(path,V7),t,eth)

    def rawbar(self,s,k,t):
        r=self.doc(s==ETH,t)['marketContext'][s]['timeframes'][k]
        return candle(r,t,k,s+' '+k)

    def asset(self,s):
        t=self.t
        d=self.doc(s==ETH,t)
        self.rawbar(s,'1hour',t-H)
        frames=d['marketContext'][s]['timeframes']
        if s!=ETH:
            m,digest=self.main(MAIN)
            require(m['ok'] is True and m['provider']=='Coinalyze' and m['exchange']=='Binance'
                    and m['market']=='Perpetual Futures','Kaynak hatası')
            require(t<=stamp(m['checkedAtUTC'])<min(t+H,time.time()+91),'Eski fiyat')
            require(digest==d['inputSHA256']['main'],'SHA256 uyuşmuyor')
            levels=self.main(STRUCT)[0]
            def row(data,k):
                result,=[r for r in data['results'] if r['symbol']==s and r['interval']==k]
                require(result['status']=='READY',k+' hazır değil')
                return result
        result={}
        for k in TF:
            f=frames[k]
            c=candle(f,t,k,s)
            if s!=ETH:
                other=row(m,k)
                compare(c,candle(other,t,k,s),k)
                require(other['indicators']==f['indicators'],'Gösterge uyuşmazlığı')
                st=row(levels,k)
            else:
                st=f['structureData']
            structure(st,t,k,s)
            end=t-t%PERIOD[k]
            if end!=t:
                compare(c,self.rawbar(s,k,end),k)
            elif k!='1hour':
                small,n=('4hour',6) if k=='daily' else ('1hour',4)
                seq=[self.rawbar(s,small,t-i*PERIOD[small]) for i in reversed(range(n))]
                compare(c,(seq[0][0],max(b[1] for b in seq),min(b[2] for b in seq),
                           seq[-1][3],sum(b[4] for b in seq)),k)
            result[k]=technical(f,st,c,end,k)
        history=[result['4hour']['c']]
        for j in range(1,12):
            try:
                history.insert(0,self.rawbar(s,'4hour',t-t%(4*H)-j*4*H))
            except Exception:
                break
        state=d['results'][s]['V7_signal_filter']['currentPaperState']
        return dict(frames=result,history=history,pending=state['pendingNextOpenPaperEntry'],
                    occupied=bool(state['openHypotheticalPosition']))

def technical(f,st,c,end,k):
    i=f['indicators']
    direction=1 if c[3]>i['EMA20']>i['EMA50'] else -1 if c[3]<i['EMA20']<i['EMA50'] else 0
    events=[e for e in st['structure'] if stamp(e.get('confirmedAt',e['at']+PERIOD[k]))<=end]
    event=events[-1] if events else {}
    if event:
        require(event['event'] in ('BOS','CHoCH') and event['direction'] in ('bullish','bearish') and number(event['brokenLevel']),'Geçersiz kırılım')
    zones=[]
    for kind,items in [('OB',st.get('candidateOrderBlocks',st.get('orderBlocks',[]))),
                       ('FVG',st.get('openFVG',st.get('fvg',[])))]:
        for z in items:
            if z['state'] in ('filled','invalidated') or z.get('invalidatedAt'):continue
            if z.get('confirmedAt',0)>end:continue
            require(z['side'] in ('bullish','bearish'),'Geçersiz taraf')
            area=z.get('body',z)
            lo,hi=area['low'],area['high']
            require(number(lo) and number(hi) and 0<lo<=hi,'Bölge sınırı')
            zones.append((kind,z['side'],lo,hi,z['state'],z.get('retests')))
    zones.sort(key=lambda z:max(z[2]-c[3],c[3]-z[3],0))
    near={}
    for z in zones:near.setdefault(z[:2],z)
    return dict(c=c,ind=i,trend=direction,event=event,zones=list(near.values()),end=end)

FEEDS={'BTC':'https://bitcoincore.org/en/rss.xml','ETH':'https://blog.ethereum.org/feed.xml',
       'SOL':'https://status.solana.com/api/v2/status.json','FED':'https://www.federalreserve.gov/feeds/press_monetary.xml'}

def news(key,now):
    data=download(FEEDS[key])
    if key=='SOL':
        d=read(data)['status']
        return d['indicator']!='none',d['description']
    root=ET.fromstring(data)
    for item in root.iter():
        if item.tag.split('}')[-1] not in ('item','entry'):continue
        fields={e.tag.split('}')[-1]:e.text for e in item}
        title=fields['title'][:180]
        dt=parsedate_to_datetime(fields['pubDate']).timestamp() if 'pubDate' in fields else stamp(fields.get('published') or fields['updated'])
        require(dt<=now+90,'Yayın zamanı')
        if now-dt<86400 and re.search('critical|incident|security alert|exploit|halt|FOMC statement',title,re.I):
            return True,title
    require(any(e.tag.split('}')[-1] in ('item','entry') for e in root.iter()),'Boş akış')
    return False,'Kritik başlık saptanmadı'

def risk(asset,t,blocked):
    if blocked:return 'Haber kontrolü eksik veya kritik olay var'
    if asset['occupied']:return 'V7 sanal pozisyonu açık'
    p=asset['pending']
    if not p:return 'V7 yeni giriş teyidi yok'
    if not isinstance(p,dict) or p.get('retestKnownUTC')!=t or p.get('side') not in ('bullish','bearish'):return 'Güncel teyit yok'
    side=1 if p['side']=='bullish' else -1
    close=asset['frames']['1hour']['c'][3]
    stop=p.get('stop')
    if not number(stop) or not .001<=side*(close-stop)/close<=.04:return 'Stop mesafesi uygun değil'
    return ''

def decide(rows,t,feeds):
    candidates=[]
    for s,a in rows.items():
        if 'error' in a:
            a.update(verdict='DOĞRULANAMADI',reason=a['error'])
            continue
        reason=risk(a,t,any(feeds[k][0] is not False for k in (s[:3],'FED')))
        if not a['pending'] and not a['occupied']:reason='V7 yeni giriş teyidi yok'
        a['risk']=reason or 'Uygun'
        if not reason:
            side=1 if a['pending']['side']=='bullish' else -1
            if all(a['frames'][k]['trend']==side for k in TF):
                candidates.append(s)
            else:reason='Zaman dilimleri uyumsuz'
        a.update(verdict='BEKLE',reason=reason)
    for s in candidates:
        a=rows[s]
        if len(candidates)>1 or any(x.get('occupied') or 'error' in x for x in rows.values()):
            a['reason']='Portföy kontrolü yeni riski engelledi'
        else:
            a.update(verdict='LONG' if a['pending']['side']=='bullish' else 'SHORT',
                     reason='V7 teyidi ve üç dönem uyumlu · sanal')
            a['plan']=plan(a['frames']['1hour']['c'][3],a['pending']['stop'],a['verdict'])

def backtest(samples,bps=9):
    # One-hour diagnostic only. Enter at next open, stop first, else exit at close.
    profits=[]
    gaps=0
    for (t,a),(u,b) in zip(samples,samples[1:]):
        if a['verdict'] not in ('LONG','SHORT'):continue
        if u!=t+H or 'error' in b:
            gaps+=1
            continue
        o,h,l,c,v=b['frames']['1hour']['c']
        sign=1 if a['verdict']=='LONG' else -1
        stop=a['pending']['stop']
        if not .001<=sign*(o-stop)/o<=.04:continue
        x=stop if (l<=stop if sign>0 else h>=stop) else c
        profits.append((sign*(x-o)-(x+o)*bps/10000)/o)
    balance=peak=1
    dd=0
    for r in profits:
        balance*=1+r
        peak=max(peak,balance)
        dd=max(dd,1-balance/peak)
    return dict(count=len(profits),gaps=gaps,net=balance-1,drawdown=dd,wins=sum(x>0 for x in profits))
