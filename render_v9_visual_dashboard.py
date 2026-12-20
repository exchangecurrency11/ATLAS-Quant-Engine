#!/usr/bin/env python3
"""Render verified V9 close commentary as dark ATLAS SVG dashboard + SMC maps.

Only values already present in latest.json are drawn. No synthetic candles,
levels, indicators, order-book liquidity or trading signals are created.
"""
import argparse
import html
import json
from pathlib import Path

BG="#080d18"; PANEL="#111b2b"; GRID="#26364b"; TEXT="#e7eef8"; MUTED="#91a2b9"
GREEN="#31d69b"; RED="#ff647c"; BLUE="#59a9ff"; GOLD="#f4c76b"; PURPLE="#b69cff"


def esc(v):
    return html.escape(str(v))


def fmt(v):
    return f"{v:,.2f}"


def svg_text(x,y,s,size=16,color=TEXT,weight=400,anchor="start"):
    return f'<text x="{x}" y="{y}" fill="{color}" font-family="Inter,Arial,sans-serif" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{esc(s)}</text>'


def rect(x,y,w,h,fill,stroke="none",rx=12,opacity=1):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" opacity="{opacity}"/>'


def base_svg(width,height,title,subtitle):
    p=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
       rect(0,0,width,height,BG,rx=0),
       svg_text(42,48,title,27,TEXT,750),
       svg_text(42,76,subtitle,13,MUTED,400)]
    return p


def draw_asset_map(asset,data,out):
    tf=data["timeframes"]; price=tf["4hour"]["OHLCV"]["close"]
    smc=data.get("structureCommentary",{}).get("byTimeframe",{}).get("4hour",{})
    obs=smc.get("candidateOB",[]); fvgs=smc.get("openFVG",[]); liq=smc.get("chartLiquidity",[])
    levels=[price]
    for z in obs: levels += [z["body"]["low"],z["body"]["high"]]
    for z in fvgs: levels += [z["low"],z["high"]]
    for z in liq: levels += [z["level"]]
    lo=min(levels); hi=max(levels); span=max(hi-lo,price*0.005)
    lo-=span*.12; hi+=span*.12
    W,H=1400,820; p=base_svg(W,H,f"ATLAS // {asset} SMART MONEY MAP",
        f"4H close {tf['4hour']['closeUTC']} | OHLCV-derived candidates | not verified institutional order flow")
    p += [rect(32,100,1336,680,PANEL,rx=18)]
    # price axis and plot
    x0,x1=190,1040; y0,y1=150,710
    def yy(v): return y1-(v-lo)/(hi-lo)*(y1-y0)
    for i in range(6):
        val=lo+(hi-lo)*i/5; y=yy(val)
        p += [f'<line x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}" stroke="{GRID}" stroke-width="1"/>',
              svg_text(x0-18,y+5,fmt(val),12,MUTED,400,"end")]
    # zones: candidate OBs and FVGs are actual engine output, only those returned
    for z in obs:
        b=z["body"]; ytop=yy(b["high"]); ybot=yy(b["low"]); color=GREEN if z["side"]=="bullish" else RED
        p += [f'<rect x="{x0}" y="{ytop:.1f}" width="{x1-x0}" height="{max(3,ybot-ytop):.1f}" fill="{color}" opacity=".19" stroke="{color}" stroke-width="1.5"/>',
              svg_text(x0+12,ytop+17,f'{z["side"].upper()} OB · {z["state"].upper()} · {fmt(b["low"])}–{fmt(b["high"])}',11,color,650)]
    for z in fvgs:
        ytop=yy(z["high"]); ybot=yy(z["low"]); color=BLUE if z["side"]=="bullish" else PURPLE
        p += [f'<rect x="{x0+12}" y="{ytop:.1f}" width="{x1-x0-24}" height="{max(3,ybot-ytop):.1f}" fill="{color}" opacity=".17" stroke="{color}" stroke-dasharray="6 4"/>',
              svg_text(x1-12,ytop+15,f'{z["side"].upper()} FVG {fmt(z["low"])}–{fmt(z["high"])}',10,color,600,"end")]
    for z in liq:
        y=yy(z["level"])
        p += [f'<line x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}" stroke="{GOLD}" stroke-width="1.7" stroke-dasharray="3 6"/>',
              svg_text(x1-8,y-6,f'{z["kind"].replace("_"," ").upper()} {fmt(z["level"])}',10,GOLD,650,"end")]
    yp=yy(price)
    p += [f'<line x1="{x0}" y1="{yp:.1f}" x2="{x1}" y2="{yp:.1f}" stroke="#ffffff" stroke-width="2.2"/>',
          rect(x1+12,yp-17,150,34,"#f2f5fb",rx=7),
          svg_text(x1+87,yp+6,fmt(price),15,BG,750,"middle")]
    # right sidebar: 1H / 4H / daily indicator snapshots
    sx=1080
    p += [svg_text(sx,145,"TIMEFRAME MATRIX",14,TEXT,700)]
    for i,(key,label) in enumerate((("1hour","1H"),("4hour","4H"),("daily","DAILY"))):
        v=tf[key]; y=170+i*142; c=v["OHLCV"]
        p += [rect(sx,y,260,128,"#172438",rx=10),
              svg_text(sx+16,y+26,label,13,BLUE,750),
              svg_text(sx+16,y+53,f'Close {fmt(c["close"])}',16,TEXT,700),
              svg_text(sx+16,y+78,f'RSI {v["RSI14"]:.1f}  MACD H {v["MACDHistogram"]:+.3f}',11,MUTED),
              svg_text(sx+16,y+101,f'EMA20 {fmt(v["EMA20"])}',11,MUTED),
              svg_text(sx+16,y+119,f'EMA50 {fmt(v["EMA50"])}',11,MUTED)]
    # Last closed 4H candle anatomy: exact OHLC from the verified source.
    v4=tf["4hour"]; candle=v4["OHLCV"]
    p += [rect(sx,600,260,126,"#172438",rx=10),
          svg_text(sx+16,624,"LAST 4H CANDLE ANATOMY",11,TEXT,700)]
    crange=max(candle["high"]-candle["low"],1e-9)
    cy=lambda val: 638+(candle["high"]-val)/crange*54
    cx=sx+42
    color=GREEN if candle["close"]>=candle["open"] else RED
    p += [f'<line x1="{cx}" y1="{cy(candle["high"]):.1f}" x2="{cx}" y2="{cy(candle["low"]):.1f}" stroke="{color}" stroke-width="3"/>',
          f'<rect x="{cx-8}" y="{min(cy(candle["open"]),cy(candle["close"])):.1f}" width="16" height="{max(3,abs(cy(candle["open"])-cy(candle["close"]))):.1f}" fill="{color}" rx="2"/>',
          svg_text(sx+78,650,f'O {fmt(candle["open"])}  H {fmt(candle["high"])}',10,MUTED),
          svg_text(sx+78,669,f'L {fmt(candle["low"])}  C {fmt(candle["close"])}',10,MUTED),
          svg_text(sx+16,706,f'RSI {v4["RSI14"]:.1f}  ·  Volume change {candle.get("volumeChangePct",0):+.1f}%',10,BLUE,650)]
    # legend
    ly=744
    for x,color,label in ((210,GREEN,"Bullish OB"),(390,RED,"Bearish OB"),(565,BLUE,"Bullish FVG"),(755,PURPLE,"Bearish FVG"),(930,GOLD,"Chart liquidity")):
        p += [f'<rect x="{x}" y="{ly-12}" width="14" height="14" rx="3" fill="{color}"/>',svg_text(x+22,ly,label,11,MUTED)]
    p += [svg_text(42,804,"Zones and events are engine-derived chart heuristics. No live order-book liquidity is claimed.",11,MUTED),"</svg>"]
    out.parent.mkdir(parents=True,exist_ok=True); out.write_text("\n".join(p),encoding="utf-8")


def draw_dashboard(report,out):
    assets=report["assets"]; W,H=1500,830
    p=base_svg(W,H,"ATLAS QUANT ENGINE // MARKET CLOSE DASHBOARD",
       f"BTC · ETH · SOL | 4H close {report['asOf4HCloseTSI']} | Daily close {report['asOfDailyCloseTSI']} | verified commentary, not an entry signal")
    cards=[("BTC","#f4c76b"),("ETH","#8b9cff"),("SOL","#b69cff")]
    for i,(a,accent) in enumerate(cards):
        x=40+i*480; r=assets[a]; v=r["timeframes"]["4hour"]; d=r["timeframes"]["daily"]; c=v["OHLCV"]
        p += [rect(x,112,450,230,PANEL,rx=18),
              rect(x,112,450,7,accent,rx=3),
              svg_text(x+24,151,a,18,accent,750),
              svg_text(x+24,207,fmt(c["close"]),37,TEXT,750),
              svg_text(x+24,235,f'4H RSI {v["RSI14"]:.1f}  ·  MACD H {v["MACDHistogram"]:+.3f}',13,MUTED),
              svg_text(x+24,267,f'Daily RSI {d["RSI14"]:.1f}  ·  MACD H {d["MACDHistogram"]:+.3f}',13,MUTED),
              svg_text(x+24,306,f'4H {v["emaContext"]}  /  Daily {d["emaContext"]}',12,accent,650)]
        # Compact RSI gauge; marker position is calculated from the verified RSI value.
        gauge_x=x+24; gauge_y=322; gauge_w=300
        marker_x=gauge_x+gauge_w*max(0,min(100,v["RSI14"]))/100
        p += [svg_text(gauge_x,gauge_y-5,"4H RSI",9,MUTED,600),
              f'<line x1="{gauge_x}" y1="{gauge_y+5}" x2="{gauge_x+gauge_w}" y2="{gauge_y+5}" stroke="{GRID}" stroke-width="5" stroke-linecap="round"/>',
              f'<circle cx="{marker_x:.1f}" cy="{gauge_y+5}" r="6" fill="{accent}"/>',
              svg_text(gauge_x+gauge_w+16,gauge_y+9,f'{v["RSI14"]:.1f}',10,accent,700),
              svg_text(gauge_x,346,f'4H volume vs prior: {c.get("volumeChangePct",0):+.1f}%',10,MUTED,500)]
        smc=r.get("structureCommentary",{}).get("byTimeframe",{}).get("4hour",{})
        ev=smc.get("latestBOSorCHoCH")
        ey=388+i*0
        p += [rect(x,365,450,275,"#101a2a",rx=16),
              svg_text(x+22,401,"4H SMART MONEY SNAPSHOT",13,TEXT,700)]
        if ev:
            p += [svg_text(x+22,436,f'{ev["event"]} {ev["direction"].upper()} @ {fmt(ev["brokenLevel"])}',14,accent,700)]
        else:
            p += [svg_text(x+22,436,"No confirmed BOS / CHoCH",13,MUTED)]
        obs=smc.get("candidateOB",[])[:2]; gaps=smc.get("openFVG",[])[:2]; liq=smc.get("chartLiquidity",[])[:2]
        yy0=472
        for z in obs:
            b=z["body"]; color=GREEN if z["side"]=="bullish" else RED
            p += [svg_text(x+22,yy0,f'{z["side"].upper()} OB {fmt(b["low"])}–{fmt(b["high"])} · {z["state"]}',11,color,600)]
            yy0+=25
        for z in gaps:
            color=BLUE if z["side"]=="bullish" else PURPLE
            p += [svg_text(x+22,yy0,f'{z["side"].upper()} FVG {fmt(z["low"])}–{fmt(z["high"])}',11,color,600)]
            yy0+=25
        for z in liq:
            p += [svg_text(x+22,yy0,f'{z["kind"].replace("_"," ").upper()} {fmt(z["level"])}',11,GOLD,600)]
            yy0+=25
        if yy0==472:p += [svg_text(x+22,yy0,"No active candidate zones returned",11,MUTED)]
    sol_price=assets["SOL"]["timeframes"]["4hour"]["OHLCV"]["close"]
    p += [rect(40,665,1410,104,"#172438",rx=12),
          svg_text(60,695,"SOL 10x RISK LENS",14,GOLD,750),
          svg_text(60,722,f"Reference price {fmt(sol_price)} USDT · illustrative sensitivity, not an entry signal",11,MUTED)]
    for i,(move,loss) in enumerate(((0.5,5),(1,10),(2,20),(5,50))):
        x=520+i*220
        p += [rect(x,684,194,62,"#202c40",rx=9),
              svg_text(x+97,708,f"{move:g}% adverse move",12,TEXT,650,"middle"),
              svg_text(x+97,733,f"≈ -{loss}% margin",15,RED,750,"middle")]
    p += [rect(40,785,1410,30,"#111b2b",rx=8),
          svg_text(58,805,"DATA POLICY: timestamp-aligned verified outputs only · OB/FVG are OHLCV heuristics · liquidity ≠ live order-book orders · leverage excludes fees/funding/slippage",10,MUTED),
          "</svg>"]
    out.parent.mkdir(parents=True,exist_ok=True); out.write_text("\n".join(p),encoding="utf-8")


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",default="forward/v9_close_commentary/latest.json")
    p.add_argument("--outdir",default="forward/v9_close_commentary/visuals")
    a=p.parse_args()
    report=json.loads(Path(a.input).read_text(encoding="utf-8"))
    if report.get("status")!="V9_VERIFIED_DAILY_4H_INTERPRETATIONS_ONLY" or set(report.get("assets",{}))!={"BTC","ETH","SOL"}:
        raise ValueError("Refusing to draw an unverified or incomplete three-asset report")
    dest=Path(a.outdir); dest.mkdir(parents=True,exist_ok=True)
    draw_dashboard(report,dest/"dashboard.svg")
    for asset in ("BTC","ETH","SOL"):
        draw_asset_map(asset,report["assets"][asset],dest/f"{asset.lower()}_smc_map.svg")
    print("ATLAS_VISUAL_REPORT_READY",*[str(x) for x in sorted(dest.glob("*.svg"))])


if __name__=="__main__":
    main()
