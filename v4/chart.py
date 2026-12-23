"""4H candle chart of one or more assets, drawn only from v4_state.json values."""
import glob
from datetime import datetime, timedelta

from PIL import Image, ImageDraw, ImageFont

K = 2                                   # drawn at 2x, saved at 1x
W, PH, TOP = 1200, 522, 84
BG, PANEL, GRID, INK, MUTE = (13, 18, 30), (19, 26, 42), (38, 48, 70), (232, 238, 248), (150, 163, 188)
UP, DOWN, SUP, RES, BOSC = (38, 194, 129), (235, 87, 87), (64, 140, 235), (226, 152, 52), (200, 170, 255)
def font(size, bold=False):
    f = glob.glob("/usr/share/fonts/**/DejaVuSans%s.ttf" % ("-Bold" if bold else ""), recursive=True)
    return ImageFont.truetype(f[0], size * K) if f else ImageFont.load_default(size * K)
F, FB, FT = font(17), font(17, True), font(26, True)
def num(x):
    t = f"{x:,.0f}" if abs(x) >= 10000 else f"{x:,.2f}"
    return t.replace(",", " ").replace(".", ",").replace(" ", ".")


def tsi(t):
    return datetime.strptime(t, "%Y-%m-%dT%H:%M:%SZ") + timedelta(hours=3)


def render(s, symbols, out):
    im = Image.new("RGB", (W * K, (TOP + len(symbols) * PH + 44) * K), BG)
    d = ImageDraw.Draw(im, "RGBA")
    def text(x, y, t, f=F, c=INK, a="lm"): d.text((x * K, y * K), t, font=f, fill=c, anchor=a)
    def box(x1, y1, x2, y2, c): d.rectangle((x1 * K, y1 * K, x2 * K, y2 * K), fill=c)
    def dash(x1, x2, y, c):
        while x1 < x2:
            d.line((x1 * K, y * K, min(x1 + 9, x2) * K, y * K), fill=c, width=2 * K); x1 += 15
    text(28, 40, "ATLAS V4 | 4 saatlik mumlar", FT)
    text(W - 28, 40, tsi(s["targetCloseUTC"]).strftime("%d.%m.%Y %H:%M TSİ"), F, MUTE, "rm")
    STAGE = {"WAIT": "BEKLE", "A1": "A1 erken uyarı", "A2": "A2 hazırlanıyor", "A3": "A3 sanal giriş"}
    for p, (n, a) in enumerate((n, s["assets"][n]) for n in symbols):
        y0 = TOP + p * PH
        box(16, y0, W - 16, y0 + PH - 14, PANEL)
        text(36, y0 + 28, n[:-4], FT)
        if a["status"] != "READY":
            text(W / 2, y0 + PH / 2, "Veri doğrulanamadı", FB, MUTE, "mm"); continue
        x4 = a["context"]["4H"]; ch = x4["changePct"]
        text(122, y0 + 28, num(a["close"]), FB)
        text(240, y0 + 28, ("▲ +" if ch >= 0 else "▼ −") + f"%{abs(ch):.2f}".replace(".", ","), FB, UP if ch >= 0 else DOWN)
        text(372, y0 + 28, f"RSI {x4['RSI14']:.0f}", F, MUTE)
        st = a["setup"]
        text(W - 36, y0 + 28, STAGE.get(a["stage"], a["stage"]) + (f" | {st['side']} | puan {st['score']}/100" if st else ""), FB, INK, "rm")
        c = a["candles4H"]; L, R, T, B, VT, VB = 36, 930, y0 + 62, y0 + 366, y0 + 384, y0 + 444
        lo, hi = min(q[3] for q in c), max(q[2] for q in c); span = hi - lo
        lines = [(st["bosLevel"], "BOS", BOSC)] if st else []
        trades = [("V4", a["openPaperTrade"])] + [(k, v["openPaperTrade"] or v["waitingOrder"]) for k, v in a["zoneEntries"].items()]
        for name, t in trades:
            if t: lines += [(t["entry"], name + " giriş", INK), (t["stop"], name + " stop", DOWN), (t["target"], name + " hedef", UP)]
        zones, far = [], []
        for k, col, nm in (("OB_resistance", RES, "OB direnç"), ("FVG_resistance", RES, "FVG direnç"), ("FVG_support", SUP, "FVG destek"), ("OB_support", SUP, "OB destek")):
            z = a["levels"]["4H"][k]
            if not z: continue
            if z[0] < hi + .3 * span and z[1] > lo - .3 * span: zones.append((z, col, nm))
            else: far.append(f"{nm} {num(z[0])}–{num(z[1])}")
        near = [q for q in lines if lo - .6 * span < q[0] < hi + .6 * span]
        far += [f"{q[1]} {num(q[0])}" for q in lines if q not in near]
        vals = [lo, hi] + [q[0] for q in near] + [v for z, _, _ in zones for v in (max(z[0], lo - .3 * span), min(z[1], hi + .3 * span))]
        lo, hi = min(vals), max(vals); pad = .04 * (hi - lo); lo -= pad; hi += pad
        Y = lambda v: B - (min(max(v, lo), hi) - lo) / (hi - lo) * (B - T)
        for i in range(5):
            v = lo + (hi - lo) * i / 4; d.line((L * K, Y(v) * K, R * K, Y(v) * K), fill=GRID, width=K); text(R + 8, Y(v), num(v), F, MUTE)
        labels = []
        for z, col, nm in zones:
            box(L, Y(z[1]), R, max(Y(z[0]), Y(z[1]) + 3), col + (58,)); labels.append([(Y(z[0]) + Y(z[1])) / 2, nm, col])
        for v, nm, col in near:
            dash(L, R, Y(v), col); labels.append([Y(v), nm, col])
        step = (R - L) / len(c); vm = max(q[5] for q in c) or 1
        for i, (t, o, h, l, cl, v) in enumerate(c):
            x = L + (i + .5) * step; col = UP if cl >= o else DOWN
            d.line((x * K, Y(h) * K, x * K, Y(l) * K), fill=col, width=2 * K)
            top, bot = Y(max(o, cl)), Y(min(o, cl)); box(x - step * .33, top, x + step * .33, max(bot, top + 2), col)
            box(x - step * .33, VB - (VB - VT) * v / vm, x + step * .33, VB, col + (150,))
            if tsi(t).hour == 3 and i < len(c) - 2: text(x, VB + 16, tsi(t).strftime("%d.%m"), F, MUTE, "mm")
        text(R + 8, (VT + VB) / 2, "Hacim", F, MUTE)
        labels.sort()
        for i in range(1, len(labels)): labels[i][0] = max(labels[i][0], labels[i - 1][0] + 22)
        over = labels[-1][0] - B if labels else 0
        for i in range(len(labels) - 1, -1, -1):
            if over > 0: labels[i][0] = min(labels[i][0], B - 22 * (len(labels) - 1 - i))
        for y, nm, col in labels:
            box(R + 104, y - 6, R + 114, y + 6, col); text(R + 122, y, nm, F, INK)
        if far: text(L, VB + 42, "Grafik dışında: " + ", ".join(far[:2]), font(14), MUTE)
    text(28, TOP + len(symbols) * PH + 12, "Sanal kayıt, yatırım tavsiyesi değildir. Veri: ATLAS V4 / GitHub", font(14), MUTE)
    im.resize((W, im.height // K), Image.LANCZOS).save(out)
