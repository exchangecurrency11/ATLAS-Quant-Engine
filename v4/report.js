/* ATLAS V4 4H report. Draws one pinned v4_state.json; it never recalculates a score.
   Host page: <div id="atlas" data-sha="..." data-prev="A2 LONG,WAIT,WAIT">
                <p data-k="ozet">...</p> <p data-k="BTC">...</p> <p data-haber="index in v4_news.json">...</p></div>
   The written comments are plain elements, not an inline script: they reach the report in every app, and stay readable if it fails.
   Older posts set window.ATLAS = {ozet, BTC, ETH, SOL, haber: [[index, summary]]} instead. */
(async () => {
  const root = document.getElementById("atlas"), note = { ...window.ATLAS };
  root.querySelectorAll("[data-k]").forEach(e => { note[e.dataset.k] = e.textContent.trim(); });
  const told = [...root.querySelectorAll("[data-haber]")].map(e => [+e.dataset.haber, e.textContent.trim()]);
  if (told.length) note.haber = told;
  const REPO = "exchangecurrency11/ATLAS-Quant-Engine", sha = root.dataset.sha;
  const esc = x => String(x).replace(/[&<>"']/g, c => "&#" + c.charCodeAt(0) + ";");
  const num = (x, d) => x == null ? "–" : Number(x).toLocaleString("tr-TR", { maximumFractionDigits: d ?? (Math.abs(x) >= 10000 ? 1 : 2) });
  const small = x => x == null ? "–" : Number(x).toLocaleString("tr-TR", { maximumSignificantDigits: 4 });
  const tsi = (t, o) => new Date(t).toLocaleString("tr-TR", { timeZone: "Europe/Istanbul", ...o });
  const OK = "var(--text-success)", BAD = "var(--text-danger)", FVG = "var(--text-accent)", OB = "var(--text-warning)";
  const STAGE = { WAIT: "BEKLE", A1: "BEKLE, erken uyarı", A2: "BEKLE, hazırlanıyor", A3: "Sanal giriş" };
  const POINT = { weekly: "Haftalık", daily: "Günlük", trend4H: "4H trend", bos: "BOS", volume4H: "Hacim", momentum4H: "RSI+MACD", fvg: "FVG", orderBlock: "OB", pullback: "Pullback" };
  const dir = v => v === 1 ? `<i style="background:${OK}"></i>Yükseliş` : v === -1 ? `<i style="background:${BAD}"></i>Düşüş` : "Karışık";
  let s;
  try {
    const r = await fetch(`https://cdn.jsdelivr.net/gh/${REPO}@${sha}/v4_state.json`);
    if (!r.ok) throw 0;
    s = await r.json();
  } catch { root.insertAdjacentHTML("afterbegin", "<p>Rapor verisi yüklenemedi.</p>"); return; }
  let news = [];
  if ((note.haber || []).length) try {
    const r = await fetch(`https://cdn.jsdelivr.net/gh/${REPO}@${sha}/v4_news.json`);
    const items = r.ok ? (await r.json()).items : [];
    news = note.haber.filter(q => items[q[0]]).map(q => ({ ...items[q[0]], ozet: q[1] }));
  } catch { /* the report stands without news */ }
  const all = Object.entries(s.assets).map(([k, a]) => ({ n: k.slice(0, -4), k, ...a }));
  const on = all.filter(a => a.status === "READY");
  const prev = (root.dataset.prev || "").split(",");
  const table = (head, rows) => `<div class="sc"><table><tr>${head.map(h => `<th>${h}</th>`).join("")}</tr>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</table></div>`;
  const stageText = a => a.stage === "A3" && a.setup ? "Sanal " + a.setup.side : a.stage === "A3" && a.openPaperTrade ? "Sanal " + a.openPaperTrade.side
    : a.stage === "A2" && a.setup ? `BEKLE, ${a.setup.side} hazırlanıyor` : STAGE[a.stage] || a.stage;

  const cards = all.map(a => {
    if (a.status !== "READY") return `<div class="card"><b>${a.k}</b><p>Veri doğrulanamadı</p><small>${esc(a.reason || "")}</small></div>`;
    const x = a.context["4H"], up = x.changePct >= 0, c = up ? OK : BAD;
    return `<div class="card"><b>${a.k}</b><div class="big" style="color:${c}">${num(x.close)}</div><div style="color:${c}">${up ? "▲" : "▼"} %${num(Math.abs(x.changePct), 2)}</div><hr>
      <dl>${[["Açılış", num(x.open)], ["Yüksek", num(x.high)], ["Düşük", num(x.low)], ["RSI14", num(x.RSI14, 1)], ["MACD hist.", small(x.MACDHistogram)]].map(q => `<dt>${q[0]}</dt><dd>${q[1]}</dd>`).join("")}</dl><hr><b>${a.stage} · ${stageText(a)}</b></div>`;
  }).join("");

  const frames = [["weekly", "Haftalık"], ["daily", "Günlük"], ["4H", "4H"], ["1H", "1H"]];
  const rows = frames.flatMap(([k, t]) => [
    ...(k === "weekly" ? [] : [[t + " yön", ...on.map(a => dir(a.context[k].bias))]]),
    [t + " trend", ...on.map(a => dir(a.context[k].trend))],
    [t + " RSI", ...on.map(a => num(a.context[k].RSI14, 1))]]);

  const vols = on.map(a => ({ n: a.n, v: a.context["4H"].volumeChangePct ?? 0, r: a.context["4H"].relativeVolume20, up: a.context["4H"].changePct >= 0 }));
  const vmax = Math.max(1, ...vols.map(q => Math.abs(q.v)));
  const volume = vols.map(q => `<div class="vol"><b>${q.n}</b><div><div class="bar"><span style="width:${100 * Math.abs(q.v) / vmax}%;background:${q.up ? OK : BAD}"></span></div><small>Ortalamanın ${num(q.r, 2)} katı</small></div><b style="color:${q.up ? OK : BAD}">${q.v >= 0 ? "+" : "−"}%${num(Math.abs(q.v), 1)}</b></div>`).join("");

  const engine = all.map((a, i) => {
    if (a.status !== "READY") return `<div><b>${a.k}</b><br>Veri doğrulanamadı</div>`;
    const was = (prev[i] || "").trim(), now = a.stage + (a.setup ? " " + a.setup.side : ""), t = a.setup;
    return `<div><b>${a.k}</b><br>${was && was !== now ? `<span class="mu">${esc(was)} →</span> ` : ""}<b>${a.stage} · ${stageText(a)}</b><br>${t
      ? `Puan: <b>${t.score}/100</b> (eşik ${s.minimumScore}) · BOS ${num(t.bosLevel)}<br><small>${Object.entries(t.points).filter(p => p[1]).map(p => `${POINT[p[0]] || p[0]} +${p[1]}`).join(" · ")}</small>`
      : "Puan: yok, geçerli BOS bekleniyor."}</div>`;
  }).join("<hr>");

  const lev = q => q ? `${num(q.level)} ${q.side === "bullish" ? "↑" : "↓"}${q.new ? " <b>yeni</b>" : ""}` : "–";
  const pair = l => `<div class="nw"><span class="lv">BOS</span>${lev(l.lastBOS)}</div><div class="nw"><span class="lv">CHoCH</span>${lev(l.lastCHoCH)}</div>`;
  // "Ana senaryo:" and "Karşıt senaryo:" in a comment become outlined boxes; any other text stays as written
  const scenario = text => { const [intro, ...q] = text.split(/(Ana senaryo|Karşıt senaryo):\s*/); let h = esc(intro.trim());
    for (let i = 0; i < q.length; i += 2) { const t = q[i + 1].trim(); h += `<span class="sn" style="border-color:${q[i] === "Ana senaryo" ? FVG : OB}"><b style="color:${q[i] === "Ana senaryo" ? FVG : OB}">${q[i]}</b><br>${esc(t.charAt(0).toLocaleUpperCase("tr-TR") + t.slice(1))}</span>`; }
    return h; };
  const said = all.filter(a => note[a.n]).map(a => `<p><b>${a.n}</b><br>${scenario(note[a.n])}</p>`).join("<hr>");
  const order = (t, wait) => t ? `<b>${t.side}</b>${wait ? " bekliyor" : ""}<br><small>Giriş ${num(t.entry)}<br>Stop ${num(t.stop)}<br>Hedef ${num(t.target)}</small>` : "Yok";
  const zone = z => z.openPaperTrade ? order(z.openPaperTrade) : order(z.waitingOrder, true);
  const books = a => [["V4", a.forward], ["FVG yakını", a.zoneEntries.FVG.forward], ["OB yakını", a.zoneEntries.OB.forward]];
  const record = on.length ? books(on[0]).map(([n], i) => { const f = on.map(a => books(a)[i][1]), t = k => f.reduce((q, z) => q + z[k], 0); return [n, t("trades"), t("wins"), num(t("netR"), 2) + "R"]; }) : [];
  const total = record.reduce((q, r) => q + r[1], 0);

  root.innerHTML = `<style>
#atlas{color:var(--text-primary);font-size:14px;line-height:1.5;padding:12px 16px}#atlas *{box-sizing:border-box;min-width:0}
#atlas h2{font-size:18px;margin:0}#atlas h3{font-size:15px;margin:22px 0 8px}#atlas p{margin:8px 0}
#atlas small,#atlas .mu,#atlas dt{color:var(--text-secondary)}#atlas hr{border:0;border-top:1px solid var(--border);margin:8px 0}
#atlas .cards{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}#atlas .card,#atlas .box{border:1px solid var(--border);border-radius:10px;padding:10px 12px}
#atlas .big{font-size:20px;font-weight:600}#atlas dl{display:grid;grid-template-columns:auto auto;justify-content:space-between;gap:2px 6px;margin:0}#atlas dd{margin:0;text-align:right}
#atlas i{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px}
#atlas .sc{overflow-x:auto}#atlas .lv{display:inline-block;width:58px;color:var(--text-secondary)}#atlas .nw{white-space:nowrap}#atlas .say p{margin:0}#atlas .sn{display:block;border:1.5px solid;border-radius:8px;padding:6px 10px;margin-top:8px}#atlas table{border-collapse:collapse;width:100%;color:inherit;font:inherit}#atlas a{color:var(--text-accent)}#atlas th,#atlas td{text-align:left;padding:6px 8px 6px 0;border-bottom:1px solid var(--border);vertical-align:top}#atlas th:last-child,#atlas td:last-child{padding-right:0}
#atlas .vol{display:grid;grid-template-columns:38px 1fr 76px;gap:10px;align-items:start;margin:8px 0}#atlas .vol>:last-child{text-align:right}
#atlas .bar{height:6px;margin-top:7px;border-radius:3px;background:var(--border)}#atlas .bar span{display:block;height:6px;border-radius:3px}
#atlas button{font:inherit;color:var(--text-secondary);background:none;border:0;border-radius:14px;padding:6px 14px;cursor:pointer}#atlas button[aria-pressed=true]{color:var(--text-primary);background:var(--surface-1);font-weight:600}
#atlas .row{display:flex;justify-content:space-between;gap:8px;padding:5px 0;border-bottom:1px solid var(--border)}#atlas svg{width:100%;height:auto;display:block}
#atlas .key{display:flex;flex-wrap:wrap;gap:4px 12px}#atlas .key i{border-radius:2px;margin-right:4px}
@media(max-width:460px){#atlas{font-size:13px;padding:12px 14px}#atlas .cards{gap:6px}#atlas .card{padding:8px}#atlas .big{font-size:15px}#atlas dl{display:block}#atlas dd{text-align:left}}
</style>
<h2>ATLAS V4 | Daily + 4H</h2>
<p><b>${tsi(s.targetCloseUTC, { day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" })} TSİ kapanışı</b><br>
<span style="color:${on.length === all.length ? OK : BAD}">${on.length}/${all.length} coinin verisi hazır</span> <small>· Üretim ${tsi(s.generatedAtUTC, { hour: "2-digit", minute: "2-digit" })}</small></p>
${note.ozet ? `<p>${esc(note.ozet)}</p>` : ""}
<h3>1. Piyasa görünümü (4H)</h3><div class="cards">${cards}</div>
<h3>2. Yorum</h3><div class="box say">${said || "Yorum yüklenemedi."}</div>
<h3>3. Zaman dilimi karşılaştırması</h3>${table(["Gösterge", ...on.map(a => a.n)], rows)}
<h3>4. 4H hacim değişimi</h3>${volume}
<h3>5. 4H mum grafiği</h3><div class="box" id="chart"></div>
<h3>6. V4 sinyal motoru</h3><div class="box">${engine}</div>
<h3>7. Son yapısal seviyeler</h3>${table(["Coin", "4H", "1H"], on.map(a => [`<b>${a.n}</b>`, pair(a.levels["4H"]), pair(a.levels["1H"])]))}
<h3>8. Sanal işlem takibi</h3>${table(["Coin", "V4", "FVG yakını", "OB yakını"], on.map(a => [a.n, order(a.openPaperTrade), zone(a.zoneEntries.FVG), zone(a.zoneEntries.OB)]))}
${total ? `<h3>Sanal karne</h3>${table(["Yöntem", "İşlem", "Kazanan", "Toplam"], record)}${total < 30 ? "<small>Henüz sonuç çıkarmak için az işlem var.</small>" : ""}` : ""}
${news.length ? `<h3>9. Haberler</h3>${news.map(n => `<p>${esc(n.ozet)}<br><small>${esc(n.sources.join(", "))} · ${tsi(n.publishedUTC, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}${/^https?:\/\//.test(n.link) ? ` · <a href="${esc(n.link)}" target="_blank" rel="noopener">Habere git</a>` : ""}</small></p>`).join("")}<small>Haberler bilgi içindir, V4 kararını değiştirmez.</small>` : ""}
<hr><p><small>Yalnızca sanal işlem takibi, gerçek emir yok. Yatırım tavsiyesi değildir. <a href="https://github.com/${REPO}/blob/${sha}/v4_state.json" target="_blank" rel="noopener">GitHub verisi</a></small></p>`;

  const box = root.querySelector("#chart");
  let pick = 0, wide = false;
  const chartWidth = () => Math.min(640, Math.max(260, box.clientWidth - 24));  // 1 unit = 1 px, so axis text stays readable on phones
  const draw = () => {
    const a = on[pick]; if (!a) return;
    const c = a.candles4H, z = a.levels["4H"], W = chartWidth(), H = W < 460 ? 270 : 330, R = W - 64, T = 12, B = H - 34;
    const zones = [["FVG_support", "FVG destek", FVG], ["FVG_resistance", "FVG direnç", FVG], ["OB_support", "OB destek", OB], ["OB_resistance", "OB direnç", OB]].filter(q => z[q[0]]);
    let lo = Math.min(...c.map(q => q[3])), hi = Math.max(...c.map(q => q[2]));
    const span = hi - lo, near = zones.filter(([k]) => wide || (z[k][0] < hi + .15 * span && z[k][1] > lo - .15 * span));
    const lines = [["V4", a.openPaperTrade], ["FVG", a.zoneEntries.FVG.openPaperTrade || a.zoneEntries.FVG.waitingOrder], ["OB", a.zoneEntries.OB.openPaperTrade || a.zoneEntries.OB.waitingOrder]]
      .filter(q => q[1]).flatMap(([n, t]) => [[t.entry, n + " giriş", "var(--text-primary)"], [t.stop, n + " stop", BAD], [t.target, n + " hedef", OK]]);
    const inside = lines.filter(q => wide || (q[0] < hi + .6 * span && q[0] > lo - .6 * span));
    lo = Math.min(lo, ...near.map(q => z[q[0]][0]), ...inside.map(q => q[0])); hi = Math.max(hi, ...near.map(q => z[q[0]][1]), ...inside.map(q => q[0]));
    const pad = .04 * (hi - lo); lo -= pad; hi += pad;
    const y = v => B - (v - lo) / (hi - lo) * (B - T), w = R / c.length;
    const grid = [0, 1, 2, 3, 4].map(i => lo + (hi - lo) * i / 4).map(v => `<line x1="0" x2="${R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--border)"/><text class="ts" x="${R + 6}" y="${y(v) + 4}">${num(v)}</text>`).join("");
    const bands = near.map(([k, , col]) => `<rect x="0" width="${R}" y="${y(z[k][1])}" height="${Math.max(3, y(z[k][0]) - y(z[k][1]))}" style="fill:${col}" fill-opacity=".2"/>`).join("");
    const marks = inside.map(([v, n, col]) => `<line x1="0" x2="${R}" y1="${y(v)}" y2="${y(v)}" stroke="${col}" stroke-dasharray="6 4"/><text class="ts" x="${n.startsWith("V4") ? 4 : n.startsWith("FVG") ? 90 : 180}" y="${y(v) - 4}">${n}</text>`).join("");
    const candles = c.map(([t, o, h, l, q], i) => { const col = q >= o ? OK : BAD, x = (i + .5) * w; return `<g><title>${tsi(t, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} · A ${num(o)} Y ${num(h)} D ${num(l)} K ${num(q)}</title><line x1="${x}" x2="${x}" y1="${y(h)}" y2="${y(l)}" stroke="${col}" stroke-width="1.5"/><rect x="${x - w * .33}" width="${w * .66}" y="${y(Math.max(o, q))}" height="${Math.max(1.5, Math.abs(y(o) - y(q)))}" style="fill:${col}"/></g>`; }).join("");
    const day = t => tsi(t, { day: "numeric", month: "long" });
    box.innerHTML = `${on.map((q, i) => `<button data-i="${i}" aria-pressed="${i === pick}">${q.n}</button>`).join("")}
<div class="row" style="border:0"><b>${a.k} · 4H</b><small>${c.length} mum</small></div>
<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${a.n} 4 saatlik mum grafiği">${grid}${bands}${candles}${marks}<text class="ts" x="0" y="${H - 8}">${day(c[0][0])}</text><text class="ts" x="${R}" y="${H - 8}" text-anchor="end">${day(c[c.length - 1][0])}</text></svg>
<div class="key"><span><i style="background:${OK}"></i>Yükseliş</span><span><i style="background:${BAD}"></i>Düşüş</span><span><i style="background:${FVG}"></i>FVG</span><span><i style="background:${OB}"></i>OB</span></div>
<label style="display:block;margin:8px 0"><input type="checkbox" ${wide ? "checked" : ""}> Tüm destek ve direnç bölgelerini göster</label>
${zones.map(([k, n]) => `<div class="row"><span>${n}</span><b>${num(z[k][0])} – ${num(z[k][1])}</b></div>`).join("")}`;
    box.querySelectorAll("button").forEach(b => b.onclick = () => { pick = +b.dataset.i; draw(); });
    box.querySelector("input").onchange = e => { wide = e.target.checked; draw(); };
  };
  draw();
  let last = chartWidth();
  addEventListener("resize", () => { const w = chartWidth(); if (w !== last) { last = w; draw(); } });
})();
