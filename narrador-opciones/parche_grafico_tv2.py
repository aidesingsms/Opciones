#!/usr/bin/env python3
"""grafico-tv v2 — el gráfico del Narrador (y de CallPut Academy) más parecido a TradingView:
  - menú "Indicadores": por defecto los de siempre (Bollinger, VWAP, volumen, perfil de volumen); se pueden agregar
    EMA 9, EMA 21, EMA 50, SMA 200, VWAP como curva y paneles de RSI 14, MACD (12, 26, 9) y ATR 14 (se guarda la elección)
  - cambio de ticker en la esquina superior derecha del gráfico, como en TradingView
  - "Cuadrícula 4": abre una ventana aparte con 4 gráficos (cada uno con su ticker) que se puede llevar a otra pantalla;
    esos gráficos no hablan, el Narrador sigue narrando solo el ticker de la página principal
  - perfil de volumen más transparente y las velas llegan hasta el eje de precio, por encima del perfil
Uso: python3 parche_grafico_tv2.py [ruta index.html]   (idempotente)
"""
import sys
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "grafico-tv v2"

CSS = r"""/* grafico-tv v2 */
.indw{position:relative;display:inline-block}
.indm[hidden],.symm[hidden]{display:none!important}
.indm{position:absolute;right:0;top:110%;z-index:30;min-width:230px;background:#0b1c18;border:1px solid var(--line);border-radius:10px;padding:8px 10px;display:grid;gap:4px;box-shadow:0 10px 30px rgb(0 0 0/.5)}
.indm label{display:flex;gap:8px;align-items:center;font-size:13px;cursor:pointer}.indm .sec{font-size:11px;color:var(--muted);margin-top:4px;letter-spacing:.06em}
.indm .bot{display:flex;gap:6px;margin-top:6px}.indm .bot button{min-height:26px;font-size:12px}
.sym{position:absolute;top:6px;z-index:20}.sym>button{min-height:28px;padding:2px 10px;font:700 13px var(--display);background:rgb(6 18 16/.85)}
.symm{position:absolute;right:0;top:110%;z-index:30;width:220px;max-height:340px;overflow:auto;background:#0b1c18;border:1px solid var(--line);border-radius:10px;padding:6px;display:grid;gap:3px}
.symm input{background:#061210;border:1px solid var(--line);border-radius:6px;color:var(--ink);padding:6px 8px;font:13px var(--display)}
.symm button{text-align:left;min-height:28px}
body.solo main{max-width:none;padding:3px;display:block}
body.solo main>*:not(.colL){display:none!important}
body.solo .colL{display:block!important}
body.solo .colL>*:not(#chartc){display:none!important}
body.solo #chartc>*:not(.chead):not(#fig){display:none!important}
body.solo #chartc{padding:4px 6px;border-radius:8px}
body.solo .chead h2{font-size:14px}body.solo #gridb{display:none}
body.solo .tabs button{min-height:26px;padding:1px 6px;font-size:12px}
</style>"""

GRID = r"""<script>
const QS = new URLSearchParams(location.search), GRID = QS.get('cuadricula') === '1', SOLO = QS.get('solo') === '1';
if (GRID) { // grafico-tv v2: ventana con 4 gráficos; cada uno es la misma página en modo "solo gráfico" (sin voz)
  document.title = 'Cuadrícula · ' + document.title;
  const st = document.createElement('style');
  st.textContent = 'html,body{height:100%;margin:0;overflow:hidden;background:#061210}.grid4{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1fr 1fr;gap:4px;height:100vh;padding:4px;box-sizing:border-box}.grid4 iframe{width:100%;height:100%;border:1px solid #1d3a33;border-radius:8px;background:#061210}';
  document.head.append(st); const g = document.createElement('div'); g.className = 'grid4';
  ['SPY', 'QQQ', 'IWM', 'NVDA'].forEach((d, i) => { let tk = d; try { tk = localStorage.getItem('no-grid-' + i) || d; } catch (e) {} const f = document.createElement('iframe'); f.src = '?solo=1&slot=' + i + '&tk=' + encodeURIComponent(tk); f.title = 'Gráfico ' + (i + 1); g.append(f); });
  document.body.replaceChildren(g);
}
if (SOLO) document.body.classList.add('solo');
</script>
<script>
if (!GRID) {
const WB = 'Webull';"""

JS = r"""
// ---------- grafico-tv v2: indicadores, cambio de ticker y cuadrícula ----------
const IND_DEF = [['bb', 'Bandas de Bollinger (15, 2)', 1], ['vwap', 'VWAP (nivel)', 1], ['vol', 'Volumen', 1], ['vp', 'Perfil de volumen', 1],
  ['ema9', 'EMA 9', 0], ['ema21', 'EMA 21', 0], ['ema50', 'EMA 50', 0], ['sma200', 'SMA 200', 0], ['vwapc', 'VWAP (curva)', 0],
  ['rsi', 'RSI 14 (panel)', 0], ['macd', 'MACD 12, 26, 9 (panel)', 0], ['atr', 'ATR 14 (panel)', 0]];
const IND_COL = { ema9: '#f2c14e', ema21: '#4cc3ff', ema50: '#ff9f43', sma200: '#e8f5ef', vwapc: '#4fd1c5' };
const IND = Object.fromEntries(IND_DEF.map(([k, , d]) => [k, !!d]));
try { Object.assign(IND, JSON.parse(localStorage.getItem('no-ind') || '{}')); } catch (e) {}
function guardarInd() { try { localStorage.setItem('no-ind', JSON.stringify(IND)); } catch (e) {} }
function sma(vals, n) { let s = 0; return vals.map((v, i) => { s += v; if (i >= n) s -= vals[i - n]; return i >= n - 1 ? s / n : null; }); }
function rsiArr(c, n = 14) { const out = c.map(() => null); let g = 0, l = 0; for (let i = 1; i < c.length; i++) { const d = c[i] - c[i - 1], up = Math.max(0, d), dn = Math.max(0, -d);
  if (i <= n) { g += up; l += dn; if (i === n) { g /= n; l /= n; out[i] = l ? 100 - 100 / (1 + g / l) : 100; } } else { g = (g * (n - 1) + up) / n; l = (l * (n - 1) + dn) / n; out[i] = l ? 100 - 100 / (1 + g / l) : 100; } } return out; }
function atrArr(B, n = 14) { const out = B.map(() => null); let a = null; for (let i = 1; i < B.length; i++) { const t = Math.max(B[i].h - B[i].l, Math.abs(B[i].h - B[i - 1].c), Math.abs(B[i].l - B[i - 1].c));
  a = i < n ? null : i === n ? (a == null ? t : a) : (a * (n - 1) + t) / n; if (i === n) { let s = 0; for (let j = 1; j <= n; j++) s += Math.max(B[j].h - B[j].l, Math.abs(B[j].h - B[j - 1].c), Math.abs(B[j].l - B[j - 1].c)); a = s / n; } out[i] = a; } return out; }
function indicadores(full) {
  const c = full.map((b) => b.c), M = {}, put = (k, arr) => { const mp = new Map(); full.forEach((b, i) => { if (arr[i] != null && isFinite(arr[i])) mp.set(b.t, arr[i]); }); M[k] = mp; };
  if (IND.ema9) put('ema9', ema(c, 9)); if (IND.ema21) put('ema21', ema(c, 21)); if (IND.ema50) put('ema50', ema(c, 50)); if (IND.sma200) put('sma200', sma(c, 200));
  if (IND.vwapc) put('vwapc', full.map((b) => (b.vwap != null ? b.vwap : null)));
  if (IND.rsi) put('rsi', rsiArr(c));
  if (IND.macd) { const e12 = ema(c, 12), e26 = ema(c, 26), mc = e12.map((v, i) => v - e26[i]), sg = ema(mc, 9); put('macd', mc); put('macds', sg); put('macdh', mc.map((v, i) => v - sg[i])); }
  if (IND.atr) put('atr', atrArr(full));
  return M;
}
function pintarMenuInd() {
  const m = $('indm'); if (!m) return; m.replaceChildren();
  const sec = (t) => m.append(el('div', 'sec', t));
  IND_DEF.forEach(([k, n], i) => { if (i === 0) sec('POR DEFECTO'); if (i === 4) sec('SOBRE EL PRECIO'); if (i === 9) sec('PANELES ABAJO');
    const l = el('label'), cb = el('input'); cb.type = 'checkbox'; cb.checked = !!IND[k]; cb.addEventListener('change', () => { IND[k] = cb.checked; guardarInd(); render(); }); l.append(cb, el('span', null, n)); m.append(l); });
  const bot = el('div', 'bot'), r = el('button', null, 'Restablecer'); r.addEventListener('click', () => { for (const [k, , d] of IND_DEF) IND[k] = !!d; guardarInd(); pintarMenuInd(); render(); }); bot.append(r); m.append(bot);
}
function pintarSym() {
  const b = $('symb'); if (b) b.textContent = S.tk + ' ▾';
  const box = $('symm'); if (!box || box.hidden) return; const q = ($('symq') && $('symq').value || '').toUpperCase(), lst = $('syml'); if (!lst) return;
  lst.replaceChildren(...TKS.filter((t) => !q || t.includes(q)).map((t) => { const x = el('button', null, t); if (t === S.tk) x.setAttribute('aria-pressed', 'true'); x.addEventListener('click', () => { box.hidden = true; selectTk(t); }); return x; }));
}
"""

CAMBIOS = [
    ("</style>", CSS),
    ("<script>\n{\nconst WB = 'Webull';", GRID),
    # modo solo gráfico: ticker de la URL, sin voz, sin guardar el ticker de la página principal
    ("try { S.voice = localStorage.getItem('no-voz') === '1'; const t = localStorage.getItem('no-tk'); if (TKS.includes(t)) S.tk = t; } catch (e) {}",
     "try { S.voice = localStorage.getItem('no-voz') === '1'; const t = localStorage.getItem('no-tk'); if (TKS.includes(t)) S.tk = t; } catch (e) {}\n"
     "if (SOLO) { S.voice = false; const t = (QS.get('tk') || '').toUpperCase(); if (TKS.includes(t)) S.tk = t; }"),
    ("function say(title, text, key, prio) {", "function say(title, text, key, prio) {\n  if (SOLO) return;"),
    ("  S.tk = tk; try { localStorage.setItem('no-tk', tk); } catch (e) {}",
     "  S.tk = tk; try { if (SOLO) localStorage.setItem('no-grid-' + (QS.get('slot') || '0'), tk); else localStorage.setItem('no-tk', tk); } catch (e) {}"),
    ("function loop(fn, ms, g) { const run = async () => {",
     "function loop(fn, ms, g) { if (SOLO) ms = Math.max(ms * 6, 12000); /* cuadrícula: menos consultas */ const run = async () => {"),
    ("  setInterval(seguro(escanear), 5000); setInterval(seguro(async () => vigilarBB3()), 5000); setInterval(seguro(grandesOpciones), 10000); setInterval(pintarVivo, 1000);",
     "  if (!SOLO) { setInterval(seguro(escanear), 5000); setInterval(seguro(async () => vigilarBB3()), 5000); setInterval(seguro(grandesOpciones), 10000); setInterval(pintarVivo, 1000); }"),
    # funciones nuevas
    ("// ---------- gráfico ----------\nfunction draw() {", JS + "\n// ---------- gráfico ----------\nfunction draw() {"),
    # alto del gráfico (en la cuadrícula llena su ventana) y paneles de indicadores abajo
    ("  const narrow = W < 520, big = W >= 760, H = narrow ? 330 : big ? Math.round(Math.min(640, Math.max(420, W * 0.5))) : 380, now = Date.now(), lv = levels(), E = events();",
     "  const PAN = ['rsi', 'macd', 'atr'].filter((k) => IND[k] && !S.zoom), PH = W < 520 ? 70 : 86;\n"
     "  const narrow = W < 520, big = W >= 760, H = SOLO ? Math.max(220, Math.round(innerHeight - $('fig').getBoundingClientRect().top - 8 - PAN.length * PH)) : narrow ? 330 : big ? Math.round(Math.min(640, Math.max(420, W * 0.5))) : 380, now = Date.now(), lv = levels(), E = events(), HT = H + PAN.length * PH;"),
    # velas hasta el eje de precio (como TradingView); los avisos del narrador flotan sobre el gráfico
    (", lane = Math.max(narrow ? 92 : 140, Math.min(big ? 230 : 1e9, (pr - m.l) * 0.27)), xr = pr - lane;",
     ", lane = Math.max(narrow ? 92 : 140, Math.min(big ? 230 : 1e9, (pr - m.l) * 0.27)), xr = pr - 10;"),
    (", cw = lane - 8, lx = xr + 5,", ", cw = lane - 8, lx = pr - lane - 4,"),
    ("const s = d3.select(svg).attr('viewBox', `0 0 ${W} ${H}`);", "const s = d3.select(svg).attr('viewBox', `0 0 ${W} ${HT}`);"),
    # indicadores por defecto que se pueden apagar
    ("    const pts = bars.filter((b) => b.bu != null);", "    const pts = IND.bb ? bars.filter((b) => b.bu != null) : [];"),
    ("  { // perfil de volumen del rango visible: compra (sube) y venta (baja) por precio, POC y área de valor 70%",
     "  if (IND.vp) { // perfil de volumen del rango visible: compra (sube) y venta (baja) por precio, POC y área de valor 70%"),
    ("op = i >= a && i <= z ? 0.26 : 0.12;", "op = i >= a && i <= z ? 0.13 : 0.06;"),
    ("  for (const b of bars) s.append('rect').attr('x', x(b.t)).attr('width', x.bandwidth()).attr('y', H - m.b - vh",
     "  if (IND.vol) for (const b of bars) s.append('rect').attr('x', x(b.t)).attr('width', x.bandwidth()).attr('y', H - m.b - vh"),
    ("['vwap', 'VWAP', lb.vwap, 'var(--accent)', '2 3']", "['vwap', 'VWAP', IND.vwap ? lb.vwap : null, 'var(--accent)', '2 3']"),
    # medias sobre el precio y paneles (RSI, MACD, ATR)
    ("  if (S.view.n || S.view.off || S.view.yd) s.append('text')",
     "  { const MI = indicadores(full), leg = [];\n"
     "    for (const k of ['ema9', 'ema21', 'ema50', 'sma200', 'vwapc']) { const mp = MI[k]; if (!mp) continue; const q = bars.filter((b) => mp.has(b.t) && inY(mp.get(b.t)));\n"
     "      if (q.length > 1) s.append('path').attr('d', d3.line().x((b) => cx(b)).y((b) => y(mp.get(b.t)))(q)).attr('fill', 'none').attr('stroke', IND_COL[k]).attr('stroke-width', 1.4).attr('stroke-opacity', 0.95);\n"
     "      const u = mp.get(lb.t); if (u != null) leg.push([IND_COL[k], IND_DEF.find((d) => d[0] === k)[1] + ' ' + f2(u)]); }\n"
     "    { let lx2 = m.l + 4; for (const [c, t] of leg) { s.append('text').attr('x', lx2).attr('y', m.t + 24).attr('font-size', 10.5).attr('font-family', 'var(--display)').attr('fill', c).text(t); lx2 += t.length * 6.4 + 12; } }\n"
     "    PAN.forEach((k, j) => { const top = H - m.b + 6 + j * PH, bot = top + PH - 10, vis = bars.filter((b) => MI[k] && MI[k].has(b.t));\n"
     "      s.append('line').attr('x1', m.l).attr('x2', xa + axW).attr('y1', top - 3).attr('y2', top - 3).attr('stroke', 'var(--line)');\n"
     "      s.append('line').attr('x1', xa).attr('x2', xa).attr('y1', top - 3).attr('y2', bot + 4).attr('stroke', 'var(--line)');\n"
     "      if (!vis.length) return; const val = (b) => MI[k].get(b.t), lbl = (t, v) => s.append('text').attr('x', xa + 6).attr('y', v).attr('dy', '0.35em').attr('font-size', 10).attr('font-family', 'var(--display)').attr('fill', 'var(--muted)').text(t);\n"
     "      let yy, nom;\n"
     "      if (k === 'rsi') { yy = d3.scaleLinear([0, 100], [bot, top]); for (const r of [30, 70]) { s.append('line').attr('x1', m.l).attr('x2', xa).attr('y1', yy(r)).attr('y2', yy(r)).attr('stroke', 'var(--muted)').attr('stroke-dasharray', '3 4').attr('stroke-opacity', 0.5); lbl(r, yy(r)); }\n"
     "        s.append('path').attr('d', d3.line().x((b) => cx(b)).y((b) => yy(val(b)))(vis)).attr('fill', 'none').attr('stroke', '#b58cff').attr('stroke-width', 1.4); nom = 'RSI 14 · ' + d3.format('.1f')(val(vis[vis.length - 1])); }\n"
     "      else if (k === 'macd') { const H2 = vis.filter((b) => MI.macdh.has(b.t)), mx = d3.max(vis, (b) => Math.max(Math.abs(val(b)), Math.abs(MI.macds.get(b.t) || 0), Math.abs(MI.macdh.get(b.t) || 0))) || 1; yy = d3.scaleLinear([-mx, mx], [bot, top]);\n"
     "        for (const b of H2) { const v = MI.macdh.get(b.t); s.append('rect').attr('x', x(b.t)).attr('width', x.bandwidth()).attr('y', Math.min(yy(0), yy(v))).attr('height', Math.max(1, Math.abs(yy(v) - yy(0)))).attr('fill', v >= 0 ? 'var(--up)' : 'var(--down)').attr('fill-opacity', 0.45); }\n"
     "        s.append('path').attr('d', d3.line().x((b) => cx(b)).y((b) => yy(val(b)))(vis)).attr('fill', 'none').attr('stroke', '#4cc3ff').attr('stroke-width', 1.3);\n"
     "        const sg = vis.filter((b) => MI.macds.has(b.t)); if (sg.length > 1) s.append('path').attr('d', d3.line().x((b) => cx(b)).y((b) => yy(MI.macds.get(b.t)))(sg)).attr('fill', 'none').attr('stroke', '#ff9f43').attr('stroke-width', 1.2);\n"
     "        lbl('0', yy(0)); nom = 'MACD 12, 26, 9 · ' + d3.format('.3f')(val(vis[vis.length - 1])) + ' / ' + d3.format('.3f')(MI.macds.get(vis[vis.length - 1].t) || 0); }\n"
     "      else { const lo2 = d3.min(vis, val), hi2 = d3.max(vis, val); yy = d3.scaleLinear([lo2 * 0.95, hi2 * 1.05 || 1], [bot, top]);\n"
     "        s.append('path').attr('d', d3.line().x((b) => cx(b)).y((b) => yy(val(b)))(vis)).attr('fill', 'none').attr('stroke', '#f2c14e').attr('stroke-width', 1.4); lbl(f2(hi2), yy(hi2)); lbl(f2(lo2), yy(lo2)); nom = 'ATR 14 · ' + f2(val(vis[vis.length - 1])); }\n"
     "      s.append('text').attr('x', m.l + 4).attr('y', top + 9).attr('font-size', 10.5).attr('font-family', 'var(--display)').attr('fill', 'var(--muted)').text(nom); });\n"
     "  }\n"
     "  if (S.view.n || S.view.off || S.view.yd) s.append('text')"),
    ("attr('y', H - 6).attr('text-anchor', 'middle')", "attr('y', HT - 6).attr('text-anchor', 'middle')"),
    ("  S.chart = { y, W, H, xa, axW,", "  pintarSym();\n  S.chart = { y, W, H: HT, xa, axW,"),
    # botones: indicadores y cuadrícula; cambio de ticker arriba a la derecha del gráfico
    ('<button id="kron" aria-pressed="true"',
     '<span class="indw"><button id="indb" aria-expanded="false">Indicadores ▾</button><div class="indm" id="indm" hidden></div></span>'
     '<button id="gridb" title="Abre 4 gráficos en una ventana aparte (se puede llevar a otra pantalla)">Cuadrícula 4</button><button id="kron" aria-pressed="true"'),
    ('<div class="fig" id="fig"><svg id="svg"',
     '<div class="fig" id="fig"><div class="sym" id="symw"><button id="symb" aria-haspopup="true">SPY ▾</button><div class="symm" id="symm" hidden><input id="symq" placeholder="Buscar ticker" autocomplete="off"><div id="syml" style="display:grid;gap:3px"></div></div></div><svg id="svg"'),
    ("$('zoom').addEventListener('click'",
     "$('indb').addEventListener('click', (e) => { e.stopPropagation(); const m = $('indm'); m.hidden = !m.hidden; $('indb').setAttribute('aria-expanded', String(!m.hidden)); if (!m.hidden) pintarMenuInd(); });\n"
     "$('gridb').addEventListener('click', () => window.open(location.pathname + '?cuadricula=1', 'cp-cuadricula', 'width=1600,height=900'));\n"
     "$('symw').addEventListener('pointerdown', (e) => e.stopPropagation());\n"
     "$('symb').addEventListener('click', (e) => { e.stopPropagation(); const m = $('symm'); m.hidden = !m.hidden; if (!m.hidden) { $('symq').value = ''; pintarSym(); setTimeout(() => $('symq').focus(), 0); } });\n"
     "$('symq').addEventListener('input', pintarSym);\n"
     "$('symq').addEventListener('keydown', (e) => { if (e.key === 'Enter') { const q = $('symq').value.toUpperCase(), t = TKS.find((x) => x === q) || TKS.find((x) => x.includes(q)); if (t) { $('symm').hidden = true; selectTk(t); } } });\n"
     "document.addEventListener('click', (e) => { if (!e.target.closest('.indw')) $('indm').hidden = true; if (!e.target.closest('#symw')) $('symm').hidden = true; });\n"
     "$('zoom').addEventListener('click'"),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: grafico-tv v2 ya está aplicado")
        return 0
    for ref, nuevo in CAMBIOS:
        n = t.count(ref)
        if n != 1:
            print(f"ABORTO: la referencia aparece {n} veces: {ref[:80]!r}")
            return 1
        t = t.replace(ref, nuevo)
    # posición del botón de ticker: a la izquierda del eje de precio
    t = t.replace(".sym{position:absolute;top:6px;z-index:20}", ".sym{position:absolute;top:6px;right:68px;z-index:20}", 1)
    RUTA.write_text(t, encoding="utf-8")
    print("grafico-tv v2 aplicado en", RUTA)
    return 0


if __name__ == "__main__":
    sys.exit(main())
