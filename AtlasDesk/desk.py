"""Run python desk.py for offline demo. Live read-only: python desk.py --live."""
import argparse, webbrowser, secrets, sys
from concurrent.futures import ThreadPoolExecutor
from panel import *
from targets import levels_text, track

HOME=Path(__file__).resolve().parent

def database(path):
    db=sqlite3.connect(path)
    db.executescript('''
    CREATE TABLE IF NOT EXISTS runs(t INTEGER PRIMARY KEY, payload TEXT);
    CREATE TABLE IF NOT EXISTS log(t INTEGER, stage TEXT, detail TEXT);
    CREATE TABLE IF NOT EXISTS delivery(id TEXT PRIMARY KEY, status TEXT);
    ''')
    return db

def telegram(text,page):
    key=os.environ['ATLAS_BOT_TOKEN']
    dest=os.environ['ATLAS_CHAT_ID']
    boundary=secrets.token_hex(16)
    body=bytearray()
    for name,value in [('chat_id',dest),('caption',text),('document',page)]:
        extra='; filename="Atlas.html"\r\nContent-Type: text/html' if name=='document' else ''
        body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"{extra}\r\n\r\n{value}\r\n'.encode())
    body.extend(f'--{boundary}--\r\n'.encode())
    request=Request('https://api.telegram.org/bot'+key+'/sendDocument',bytes(body),
                    {'Content-Type':'multipart/form-data; boundary='+boundary})
    with urlopen(request,timeout=25) as r:
        result=read(r.read())
    require(result['ok'],'Telegram')
    return result['result']['message_id']

def notify(db,t,rows,page,folder,send=False):
    routine=t%(4*H)==0
    notices=[]
    if routine:
        notices.append(('daily' if t%(24*H)==0 else '4H',list(PAIRS)))
    alerts=[s for s,a in rows.items() if a['verdict'] in ('LONG','SHORT')]
    if alerts:notices.append(('1H-sanal',alerts))
    errors=[s for s,a in rows.items() if 'error' in a]
    if errors and not routine:notices.append(('veri',errors))
    for kind,assets in notices:
        name=f'{t}-{kind}'
        text=f'ATLAS · {kind} · {tr(t)} TSİ\n'+'\n'.join(s[:3]+' '+rows[s]['verdict']+('\nKoşullu · '+levels_text(rows[s]['plan']) if 'plan' in rows[s] else '') for s in assets)
        (folder/(name+'.txt')).write_text(text,encoding='utf8')
        if not send:continue
        with db:
            if not db.execute('INSERT OR IGNORE INTO delivery VALUES(?,?)',(name,'pending')).rowcount:continue
        try:
            status='sent:'+str(telegram(text,page))
        except Exception:
            status='unknown'
            print('Telegram teslimi doğrulanamadı. Tekrarı önlemek için kayıt tutuldu.',file=sys.stderr)
        with db:db.execute('UPDATE delivery SET status=? WHERE id=?',(status,name))

def cycle(folder,t,fixture=None,send=False,retries=0):
    folder.mkdir(exist_ok=True,parents=True)
    db=database(folder/'atlas.db')
    rows={}
    for attempt in range(retries+1):
        source=Source(t,fixture)
        for s in PAIRS:
            try:rows[s]=source.asset(s)
            except Exception as e:
                rows[s]={'error':type(e).__name__+' '+str(e)[:150]}
                with db:db.execute('INSERT INTO log VALUES(?,?,?)',(t,s,rows[s]['error']))
        if not any('error' in v for v in rows.values()) or attempt==retries:break
        time.sleep(60*(attempt+1))
    def check(k):
        if fixture:return None,'Geçmiş haber kaydı yok'
        try:return news(k,time.time())
        except Exception:return None,'Kaynağa erişilemedi'
    with ThreadPoolExecutor(4) as pool:
        feeds=dict(zip(FEEDS,pool.map(check,FEEDS)))
    decide(rows,t,feeds)
    if not fixture and time.time()>=t+H:
        for a in rows.values():a.update(error='Eski kapanış',verdict='DOĞRULANAMADI',reason='Eski kapanış')
    payload=json.dumps(dict(rows=rows,feeds=feeds,refs=source.refs),ensure_ascii=False,allow_nan=False)
    with db:
        db.execute('INSERT INTO runs VALUES(?,?) ON CONFLICT(t) DO NOTHING',(t,payload))
        db.execute('INSERT INTO log VALUES(?,?,?)',(t,'audit',json.dumps({s:r['verdict'] for s,r in rows.items()})))
    # Keep first observations immutable in the performance record.
    history=[(u,read(v)['rows']) for u,v in db.execute('SELECT t,payload FROM runs WHERE t<=? ORDER BY t',(t,))]
    stats={s:backtest([(u,data[s]) for u,data in history]) for s in PAIRS}
    for s in PAIRS:
        ledger=track([(u,data[s]) for u,data in history])
        stats[s]['ledger']=ledger
        (folder/(s[:3]+'-tp.json')).write_text(json.dumps(ledger),encoding='utf8')
    page=panel(t,rows,feeds,stats,source.refs,bool(fixture))
    out=folder/'ATLAS.html'
    tmp=out.with_suffix('.tmp')
    tmp.write_text(page,encoding='utf8')
    tmp.replace(out)
    (folder/f'{t}.json').write_text(payload,encoding='utf8')
    if not fixture:notify(db,t,rows,page,folder,send)
    source.doc.cache_clear()
    source.main.cache_clear()
    db.close()
    print(tr(t),'TSİ',[(s[:3],a['verdict']) for s,a in rows.items()],out,flush=True)
    return rows

def main():
    p=argparse.ArgumentParser(description='ATLAS · sanal izleme')
    p.add_argument('--live',action='store_true')
    p.add_argument('--watch',action='store_true')
    p.add_argument('--telegram',action='store_true')
    p.add_argument('--open',action='store_true')
    p.add_argument('--out',type=Path,default=Path.home()/'AtlasDesk')
    args=p.parse_args()
    if (args.watch or args.telegram) and not args.live:p.error('--live gerekli')
    if args.telegram and not all(os.getenv(k) for k in ('ATLAS_BOT_TOKEN','ATLAS_CHAT_ID')):p.error('Telegram ayarları eksik')
    fixture=None if args.live else HOME/'sample'
    if fixture and not fixture.exists():p.error('Örnek dosyalar yok. Canlı okuma için --live kullan.')
    folder=args.out/('monitor' if args.live else 'demo')
    first=True
    while True:
        now=int(time.time())
        t=now-now%H if args.live else 1797847200
        if args.watch and now-t<18*60:
            time.sleep(t+18*60-now)
        rows=cycle(folder,t,fixture,args.telegram,2 if args.live else 0)
        if args.open and first:webbrowser.open((folder/'ATLAS.html').resolve().as_uri())
        first=False
        if not args.watch:return int(any('error' in r for r in rows.values()))
        time.sleep(max(1,t+H+18*60-time.time()))

if __name__=='__main__':sys.exit(main())
