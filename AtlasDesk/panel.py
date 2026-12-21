from html import escape as esc
from engine import *
from targets import levels_text
from datetime import timedelta

def tr(t):
    return (utc(t)+timedelta(hours=3)).strftime('%d.%m.%Y · %H:%M')

def fmt(x):
    return f'{x:,.2f}'.translate(str.maketrans(',.','.,'))

def graph(a):
    bars=a['history']
    f=a['frames']['4hour']
    lo=min(b[2] for b in bars)
    hi=max(b[1] for b in bars)
    gap=max(hi-lo,hi*.008)
    lo-=gap*.23
    hi+=gap*.23
    def y(v):return 12+202*(hi-v)/(hi-lo)
    g=['<svg viewBox="0 0 356 252" xmlns="http://www.w3.org/2000/svg" font-family="sans-serif" font-size="10">']
    def line(v,col,dash='',start=5):
        g.append(f'<path d="M{start} {y(v)} H280" stroke="{col}" stroke-dasharray="{dash or "none"}"/>')
    for n in range(5):
        v=lo+(hi-lo)*n/4
        line(v,'#233349')
        if abs(y(v)-y(bars[-1][3]))>14:
            g.append(f'<text x="352" y="{y(v)+3}" text-anchor="end" fill="#9badc0">{fmt(v)}</text>')
    for kind,side,l,h,*_ in f['zones']:
        if l>hi or h<lo:continue
        col=color(kind,side)
        top=y(min(h,hi))
        g.append(f'<rect x="222" width="58" y="{top}" height="{max(.8,y(max(lo,l))-top)}" fill="{col}" opacity=".35"/>')
    e=f['event']
    if e and lo<e['brokenLevel']<hi:
        line(e['brokenLevel'],'#ad9bfa','3,4',212)
    w=205/len(bars)
    for j,(o,h,l,c,v) in enumerate(bars):
        col='#38d8b7' if c>=o else '#ff7386'
        x=7+w*(j+.5)
        t=tr(f['end']-(len(bars)-1-j)*14400)
        g.append(f'<g><title>{t} TSİ · O {fmt(o)} H {fmt(h)} L {fmt(l)} C {fmt(c)}</title><path stroke="{col}" stroke-width="1.6" d="M{x} {y(h)} V{y(l)}"/><rect x="{x-w*.28}" width="{w*.56}" y="{min(y(o),y(c))}" height="{max(1,abs(y(c)-y(o)))}" fill="{col}"/></g>')
        if (len(bars)-1-j)%max(1,math.ceil(len(bars)/5))==0:
            g.append(f'<text x="{x}" y="234" text-anchor="middle" fill="#afc1d8">{t[-5:]}</text>')
    line(c,'#f7c85c','5,3')
    g.append(f'<text x="352" y="{y(c)+4}" text-anchor="end" font-weight="bold" fill="#f7c85c">{fmt(c)}</text></svg>')
    return ''.join(g)

def color(kind,side):
    return {('OB','bullish'):'#38d8b7',('OB','bearish'):'#ff8496',('FVG','bearish'):'#f5a65f',('FVG','bullish'):'#7cb5ff'}[kind,side]

def card(s,a):
    body=f'<div class="row"><strong>{s[:3]} <small>/ USDT</small></strong><b>{a["verdict"]}</b></div>'
    if 'error' in a:return '<article>'+body+'<p>'+esc(a['error'])+'</p></article>'
    f=a['frames']
    o,h,l,c,v=f['4hour']['c']
    pct=(c/o-1)*100
    col='#38d8b7' if pct>=0 else '#ff8496'
    body+=f"""<div class="row"><h2>{fmt(c)}</h2><span style="color:{col}">{pct:+.2f}%</span></div>
    <small>4H · {tr(f['4hour']['end'])} TSİ</small>
    <p>1H son kapanış &nbsp; {fmt(f['1hour']['c'][3])}</p>{graph(a)}
    <small>A {fmt(o)} &nbsp; Y {fmt(h)} &nbsp; D {fmt(l)} &nbsp; K {fmt(c)}</small>
    <h4>Yapı ve momentum</h4><table><tr><th>Dönem</th><th>RSI</th><th>MACD h.</th><th>Son kırılım</th></tr>"""
    for k,name in zip(TF,['1G','4H','1H']):
        i=f[k]['ind']
        e=f[k]['event']
        event=esc(e['event'])+(' ↑ ' if e['direction']=='bullish' else ' ↓ ')+fmt(e['brokenLevel']) if e else '—'
        body+=f'<tr><td>{name}</td><td>{fmt(i["RSI14"])}</td><td>{fmt(i["MACDHistogram"])}</td><td>{event}</td></tr>'
    body+='</table><h4>4H · En yakın bölgeler</h4>'
    for kind,side,l,h,state,n in f['4hour']['zones']:
        name=('Talep' if side=='bullish' else 'Arz') if kind=='OB' else ('Yukarı' if side=='bullish' else 'Aşağı')
        state_text=f'{n} test' if n is not None else esc(state)
        body+=f'<div class="row zone"><span style="color:{color(kind,side)}">{name} {kind}</span>{fmt(l)} – {fmt(h)}<small>{state_text}</small></div>'
    body+='<p>'+esc(a['reason'])+'</p>'
    if 'plan' in a:
        body+='<h4>Koşullu seviyeler · son 1H kapanışı</h4>'+levels_text(a['plan'])+'<p>Sonraki açılışta yeniden hesaplanır. Her hedefte üçte bir çıkış.</p>'
    else:body+='<small>Yeni giriş teyidi yok · TP oluşturulmadı</small>'
    return '<article>'+body+'</article>'

def panel(t,rows,feeds,stats,refs,replay):
    page="""<!doctype html><html lang="tr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ATLAS • Gözlem</title>
<style>*{box-sizing:border-box}body{background:#08111f;color:#eaf2ff;font:15px system-ui;margin:0 auto;max-width:1400px;padding:3%;font-variant-numeric:tabular-nums}header,.row{display:flex;align-items:center;justify-content:space-between;gap:5px;flex-wrap:wrap}main{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}article,section{background:#101e31;border:1px solid #263951;border-radius:17px;padding:18px;min-width:0;overflow-wrap:anywhere}strong{font-size:21px}small,th,footer{font-size:12px;color:#adc0da;font-weight:400}b{color:#ffcd69;font-size:12px;background:#332e27;padding:6px 10px;border-radius:8px}h1{letter-spacing:3px}h2{font-size:32px;margin:18px 0 5px}h4{margin:20px 0 8px}svg{width:100%;display:block}table{width:100%;text-align:left;font-size:12px}td,th,.zone{padding:6px 0;border-bottom:1px solid #24344a}.zone{font-size:13px}section,footer{margin:18px 0;line-height:1.8}p{color:#bdd1ec;font-size:14px}button{background:#20334e;border:0;border-radius:8px;padding:10px 16px;color:white;cursor:pointer}button:hover{background:#31527d}footer{overflow-wrap:anywhere}@media(max-width:1050px){main{grid-template-columns:1fr}article{padding:16px}} </style>"""
    mode='GEÇMİŞ TESTİ' if replay else 'SANAL İZLEME'
    page+=f'<header><h1>ATLAS <small>QUANT ENGINE</small></h1><b>{mode}</b><span>{tr(t)} TSİ</span></header>'
    page+='<p>4H mumları · Sarı çizgi kapanışı, mor çizgi son kırılımı gösterir. Sağdaki bantlar güncel aday bölgelerdir. Ölçek dışındaki seviyeler tabloda yer alır.</p>'
    page+='<div class="row" style="justify-content:start;margin-bottom:14px">'+''.join(f'<button onclick="pick({n})">{v}</button>' for n,v in enumerate(['Tümü','BTC','ETH','SOL']))+'</div>'
    page+='<main>'+''.join(card(s,rows[s]) for s in PAIRS)+'</main>'
    page+='<section><strong>Haber kontrolü</strong><br>'+''.join(f'{k} · {esc(v[1])}<br>' for k,v in feeds.items())+'</section>'
    page+='<section><strong>Sanal performans · 1 saatlik test</strong><br>'
    for s,d in stats.items():
        desc=f"{d['count']} işlem · {d['wins']} kazanç · Net %{d['net']*100:.2f} · Maks. düşüş %{d['drawdown']*100:.2f}" if d['count'] else 'Yeterli kapanmış işlem yok'
        page+=s[:3]+' · '+desc+f" · {d['gaps']} veri boşluğu<br>"
    page+='</section><section><strong>TP takibi · 24 saat / sabit stop</strong><br>'
    for s,d in stats.items():
        ledger=d['ledger']
        closed=[r['result'] for r in ledger if r.get('result')]
        page+=s[:3]+' · '
        if not ledger:
            page+='Kayıtlı sinyal yok<br>'
            continue
        last=ledger[-1]
        page+=tr(last['signal'])+' TSİ · '+last['status']+'<br>'
        if last['actual']:page+=levels_text(last['actual'])+'<br>'
        if closed:
            page+=f"{len(closed)} kapanış · Toplam {sum(x['net'] for x in closed):+.2f}R · TP1/2/3 "+'/'.join(str(sum(x['hits']>=j for x in closed)) for j in [1,2,3])+'<br>'
    page+='</section><footer>Emir verilmez. Zamanlar TSİ. Kaynak sürümleri<br>'+esc(str(refs))+'</footer>'
    if not replay:page=page.replace('<title>', '<meta http-equiv="refresh" content="180"><title>')
    return page+"""<script>function pick(i){document.querySelectorAll('article').forEach((a,j)=>a.hidden=i>0&&j!==i-1);document.querySelector('main').style.gridTemplateColumns=i?'1fr':'';document.querySelector('main').style.maxWidth=i?'620px':''}</script></html>"""
