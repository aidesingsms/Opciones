#!/usr/bin/env python3
"""grafico-tv v1 — gráfico del Narrador Opciones estilo TradingView.

Cambia solo narrador-opciones/app/index.html (se sirve fresco: no hay que reiniciar nada):
  - cuadrícula vertical y horizontal, contador de la vela en el eje de precio, cruz con OHLC al pasar el mouse
  - arrastre con el mouse en las 4 direcciones (en el eje de precio: estirar/encoger), doble clic: vista automática
  - perfil de volumen del rango visible (compra/venta por precio, POC, VAH, VAL) pegado al eje de precio
  - arriba del gráfico: Call Wall, Put Wall, Imán principal, Barrera de liquidez, Vacíos de gamma,
    Lectura del momento, Próxima referencia, Probabilidad a 10 min, Absorción y Nodos (negativo / bache / imán)
    con la misma lógica que la página de Gatillos.
Cada texto de referencia debe aparecer exactamente 1 vez; si ya está el marcador, no cambia nada.
"""
import sys
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "grafico-tv v1"

CSS = r"""/* grafico-tv v1: mapa GEX, lectura del momento y gráfico estilo TradingView */
.gmap{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:6px;margin:6px 0 2px}
.gsec{font-size:11px;color:var(--muted);margin:6px 0 2px;letter-spacing:.03em}
.gc{background:#081613;border:1px solid var(--line);border-radius:9px;padding:6px 8px;font-size:11.5px;color:var(--muted);line-height:1.3;display:grid;gap:1px;align-content:start}
.gc .t{font-size:11px;color:var(--muted)}.gc .k{font:700 17px var(--display);color:var(--ink)}.gc .k.up{color:var(--up)}.gc .k.down{color:var(--down)}
.gc.cw{border-top:2px solid var(--up)}.gc.pw{border-top:2px solid var(--down)}.gc.im{border-top:2px solid var(--gold)}.gc.ba{border-top:2px solid var(--blue)}.gc.va{border-top:2px solid #b58cff}
.gc.nn{border-top:2px solid var(--down)}.gc.bc{border-top:2px solid var(--blue)}.gc.ni{border-top:2px solid var(--gold)}
.gc .v{color:var(--ink)}.gc .v.up{color:var(--up)}.gc .v.down{color:var(--down)}
.gbar{height:5px;border-radius:3px;background:var(--line);overflow:hidden;margin:2px 0}.gbar i{display:block;height:100%}
.gbar2{height:7px;border-radius:4px;background:var(--down);overflow:hidden;margin:3px 0}.gbar2 i{display:block;height:100%;background:var(--up)}
.gq{grid-column:1/-1;font-size:11px}
.lectg{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:6px}
.gnodes{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:6px;margin-bottom:6px}
.gpill{display:inline-block;border:1px solid currentColor;border-radius:999px;padding:0 8px;font:700 11px var(--display);justify-self:start}
.gpill.up{color:var(--up)}.gpill.down{color:var(--down)}.gpill.warn{color:var(--warn)}
.ghd{display:flex;justify-content:space-between;align-items:center;gap:6px}.ghd b{color:var(--ink);font-size:12.5px}
#fig{cursor:crosshair}#fig.drag{cursor:grabbing}
#cross{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
</style>"""

JS_MAPA = r"""
// ---------- grafico-tv v1: mapa GEX, nodos y lectura del momento (misma lógica que la página de Gatillos) ----------
function gexLevels() {
  const G = S.gex, spot = S.last.p; if (!G || !G.strikes || !G.strikes.length || !spot) return null;
  const st = G.strikes, near = st.filter((x) => Math.abs(x.strike - spot) / spot <= 0.03), lv = levels();
  const mxCOI = d3.max(st, (x) => x.callOI) || 1, mxPOI = d3.max(st, (x) => x.putOI) || 1;
  const mxCG = d3.max(st, (x) => x.callGex || 0) || 1, mxPG = d3.max(st, (x) => -(x.putGex || 0)) || 1;
  const nivel = (sc) => (sc >= 70 ? 'ALTA' : sc >= 45 ? 'MEDIA' : 'BAJA');
  const wall = (k, call) => {
    const x = st.find((r) => r.strike === k); if (!x) return null;
    const tot = x.callOI + x.putOI || 1, share = (call ? x.callOI : x.putOI) / tot;
    const sc = 40 * (call ? x.callOI / mxCOI : x.putOI / mxPOI) + 40 * (call ? Math.max(0, x.callGex || 0) / mxCG : Math.max(0, -(x.putGex || 0)) / mxPG) + 20 * share;
    const oi = call ? x.callOI : x.putOI, ver = oi >= 0.25 * (call ? mxCOI : mxPOI) && share >= 0.5;
    return { k, score: Math.round(sc), level: nivel(sc), callOI: x.callOI, putOI: x.putOI, callPct: Math.round((x.callOI / tot) * 100), dist: (k - spot) / spot, ver };
  };
  const pos = near.filter((x) => x.net > 0).sort((a, b) => b.net - a.net)[0] || near.slice().sort((a, b) => Math.abs(b.net) - Math.abs(a.net))[0];
  const mxNet = d3.max(near, (x) => Math.abs(x.net)) || 1;
  const barrier = (up) => {
    const side = near.filter((x) => (up ? x.strike > spot : x.strike < spot)).sort((a, b) => (up ? a.strike - b.strike : b.strike - a.strike));
    const big = d3.max(side, (x) => Math.abs(x.net)) || 0, b = side.find((x) => Math.abs(x.net) >= 0.5 * big);
    return b ? { k: b.strike, score: Math.round((Math.abs(b.net) / mxNet) * 100), net: b.net, dist: (b.strike - spot) / spot } : null;
  };
  return { call: lv.call != null ? wall(lv.call, true) : null, put: lv.put != null ? wall(lv.put, false) : null,
    magnet: pos ? { k: pos.strike, net: pos.net, dist: (pos.strike - spot) / spot, score: Math.round((Math.abs(pos.net) / mxNet) * 100) } : null,
    up: barrier(true), dn: barrier(false), spot, voids: gexVoids(st, spot) };
}
// Vacíos: primer tramo (2+ strikes) arriba y abajo, a ±2.5%, con |GEX neto| menor al 12% del nodo más grande de la ventana.
function gexVoids(st, spot) {
  const w = st.filter((x) => Math.abs(x.strike - spot) / spot <= 0.025).sort((a, b) => a.strike - b.strike);
  const mx = d3.max(w, (x) => Math.abs(x.net)) || 0; if (w.length < 4 || !mx) return { up: null, dn: null };
  const upA = w.filter((x) => x.strike > spot), dnA = w.filter((x) => x.strike < spot).reverse();
  const run = (arr) => {
    let cur = [];
    for (const x of arr) { if (Math.abs(x.net) < 0.12 * mx) cur.push(x); else if (cur.length >= 2) break; else cur = []; }
    if (cur.length < 2) return null;
    const ks = cur.map((x) => x.strike), lo = d3.min(ks), hi = d3.max(ks), m = d3.mean(cur, (x) => Math.abs(x.net));
    return { lo, hi, score: Math.round(100 * (1 - m / mx)), dist: ((arr === upA ? lo : hi) - spot) / spot };
  };
  return { up: run(upA), dn: run(dnA) };
}
// Nodos a ±1.5%: picos de |GEX neto| (IMÁN si es positivo, NODO NEGATIVO si es negativo) y BACHE (hueco entre dos nodos).
function gexNodes() {
  const G = S.gex, px = S.last.p; if (!G || !G.strikes || !px) return [];
  const st = G.strikes.filter((x) => Math.abs(x.strike - px) / px <= 0.015).sort((a, b) => a.strike - b.strike); if (st.length < 3) return [];
  const a = st.map((x) => Math.abs(x.net)), mx = d3.max(a) || 1, out = [];
  for (let i = 0; i < st.length; i++) {
    const s = st[i], L = a.slice(Math.max(0, i - 3), i), R = a.slice(i + 1, i + 4), lm = d3.max(L) || 0, rm = d3.max(R) || 0;
    const peak = a[i] >= 0.4 * mx && a[i] >= (a[i - 1] ?? 0) && a[i] >= (a[i + 1] ?? 0);
    if (peak) out.push({ k: s.strike, type: s.net >= 0 ? 'IMÁN' : 'NODO NEGATIVO', net: s.net, str: Math.round((a[i] / mx) * 100) });
    else if (L.length && R.length && Math.min(lm, rm) >= 0.3 * mx && a[i] <= 0.35 * Math.min(lm, rm)) out.push({ k: s.strike, type: 'BACHE', net: s.net, str: Math.round((1 - a[i] / Math.min(lm, rm)) * 100) });
  }
  for (const n of out) n.dist = (n.k - px) / px;
  return out.sort((p, q) => Math.abs(p.dist) - Math.abs(q.dist)).slice(0, 6);
}
const NODE_TXT = { 'IMÁN': 'gamma positiva: atrae y frena el precio', 'NODO NEGATIVO': 'gamma negativa: zona volátil, acelera al cruzarla', 'BACHE': 'hueco entre dos nodos: el precio suele pausar o sostenerse aquí; si se pierde, viaja rápido al siguiente nodo' };
const RG_TXT = { PIN: 'GEX positivo y precio a menos de 0.3% del imán: espera rango', TENDENCIA: 'GEX negativo y ADX 15 min ≥ 25: favorece continuación', GRIND: 'sin imán cercano ni tendencia fuerte: chop' };
function atr3() { const B = agg(closedBars(), 3).slice(-15); if (B.length < 5) return null; let s = 0; for (let i = 1; i < B.length; i++) { const b = B[i], p = B[i - 1]; s += Math.max(b.h - b.l, Math.abs(b.h - p.c), Math.abs(b.l - p.c)); } return s / (B.length - 1) || null; }
function adx(B, n = 14) {
  if (!B || B.length < 2 * n + 1) return null; let tr = 0, pd = 0, nd = 0; const dx = [];
  for (let i = 1; i < B.length; i++) {
    const b = B[i], p = B[i - 1], up = b.h - p.h, dn = p.l - b.l, t = Math.max(b.h - b.l, Math.abs(b.h - p.c), Math.abs(b.l - p.c));
    const P = up > dn && up > 0 ? up : 0, N = dn > up && dn > 0 ? dn : 0;
    if (i <= n) { tr += t; pd += P; nd += N; } else { tr = tr - tr / n + t; pd = pd - pd / n + P; nd = nd - nd / n + N; }
    if (i >= n && tr) { const a = (100 * pd) / tr, c = (100 * nd) / tr; dx.push(a + c ? (100 * Math.abs(a - c)) / (a + c) : 0); }
  }
  if (dx.length < n) return null; let r = d3.mean(dx.slice(0, n)); for (let i = n; i < dx.length; i++) r = (r * (n - 1) + dx[i]) / n; return r;
}
function sigmaAnual() {
  if (S.gex && S.gex.iv > 0.01) return { s: S.gex.iv, src: 'IV ' + (S.gex.iv * 100).toFixed(1) + '%' };
  const D = S.db; if (D && D.length > 21) { const c = D.slice(-21).map((r) => r.c), lr = c.slice(1).map((x, i) => Math.log(x / c[i])); return { s: d3.deviation(lr) * Math.sqrt(252), src: 'HV 20d' }; }
  return null;
}
function absorcion() {
  const raw = closedBars(), A = atr3(); if (raw.length < 16 || !A) return null;
  const w = raw.slice(-15), vol = d3.sum(w, (r) => r.v) || 1;
  const dl = d3.sum(w, (r) => { const rg = r.h - r.l; return rg > 0 ? (r.v * ((r.c - r.l) - (r.h - r.c))) / rg : 0; }) / vol;
  const mv = (w[w.length - 1].c - raw[raw.length - 16].c) / A;
  const avg = d3.mean(raw.slice(-75, -15), (r) => r.v) || 0, rv = avg ? vol / 15 / avg : 1;
  if (rv >= 1.2 && dl >= 0.25 && mv <= 0.2) return { type: 'VENDEDORA', note: 'presión compradora ' + d3.format('+.0%')(dl) + ' con volumen ' + rv.toFixed(1) + '× y el precio no avanza (' + d3.format('+.1f')(mv) + ' ATR): alguien vende en la subida' };
  if (rv >= 1.2 && dl <= -0.25 && mv >= -0.2) return { type: 'COMPRADORA', note: 'presión vendedora ' + d3.format('+.0%')(dl) + ' con volumen ' + rv.toFixed(1) + '× y el precio no cae (' + d3.format('+.1f')(mv) + ' ATR): alguien compra en la bajada' };
  return { type: null, note: 'sin absorción · presión 15 min ' + d3.format('+.0%')(dl) + ', volumen ' + rv.toFixed(1) + '×, precio ' + d3.format('+.1f')(mv) + ' ATR' };
}
function refLevels(L) {
  const out = [], add = (k, name) => { if (k != null && isFinite(k)) out.push({ k, name }); }, gx = S.ctx && S.ctx.gex;
  if (L) {
    if (L.call) add(L.call.k, 'Call Wall'); if (L.put) add(L.put.k, 'Put Wall'); if (L.magnet) add(L.magnet.k, 'Imán');
    if (L.up) add(L.up.k, 'Barrera ↑'); if (L.dn) add(L.dn.k, 'Barrera ↓');
    if (L.voids && L.voids.up) add(L.voids.up.lo, 'Inicio vacío superior'); if (L.voids && L.voids.dn) add(L.voids.dn.hi, 'Inicio vacío inferior');
  }
  add(S.gex && S.gex.flip != null ? S.gex.flip : gx && gx.zero_gamma, 'Flip gamma');
  const p15 = S.bars.length ? pivots(serieBaja(15)) : {}, p60 = pivots(serieAlta(60) || []);
  add(p15.r, 'Máx. swing 15 min'); add(p15.s, 'Mín. swing 15 min'); add(p60.r, 'Máx. swing 1 h'); add(p60.s, 'Mín. swing 1 h');
  const B = S.bars, day = B.length ? etDay(B[B.length - 1].t) : null, T = B.filter((b) => etDay(b.t) === day);
  if (T.length) { add(d3.max(T, (b) => b.h), 'Máximo del día'); add(d3.min(T, (b) => b.l), 'Mínimo del día'); }
  return out;
}
function lectura(L) {
  const px = S.last.p; if (px == null || S.bars.length < 20) return null;
  const T = tendencias(), v = (t) => (!t ? 0 : t.lado === 'alcista' ? 1 : t.lado === 'bajista' ? -1 : 0), why = [], nom = (t) => (t ? t.lado : '—');
  const s5 = T['5m'], s15 = T['15m'], h1 = T['1h'], sb = v(s5) + v(s15) + 0.5 * v(h1), bs = sb >= 1.5 ? 'CALL' : sb <= -1.5 ? 'PUT' : 'MIXTO', trans = s5 && s15 && v(s5) !== v(s15);
  let sc = 0;
  if (bs !== 'MIXTO') { sc += bs === 'CALL' ? 1 : -1; why.push('tendencia ' + bs); } else why.push(trans ? 'transición: 5 min ' + nom(s5) + ' contra 15 min ' + nom(s15) : 'sin dirección clara');
  const P = pressure(), fl = S.ctx && S.ctx.flujo; let f = 0;
  if (P) f += P.bp >= 0.56 ? 1 : P.bp <= 0.44 ? -1 : 0;
  if (fl && fl.z != null) f += fl.z >= 1 ? 1 : fl.z <= -1 ? -1 : 0;
  if (f) { sc += f > 0 ? 1 : -1; why.push('flujo ' + (f > 0 ? 'comprador' : 'vendedor')); }
  const gx = S.ctx && S.ctx.gex, flip = S.gex && S.gex.flip != null ? S.gex.flip : gx && gx.zero_gamma;
  if (flip != null) { const a = px >= flip; sc += a ? 0.5 : -0.5; why.push('precio ' + (a ? 'sobre' : 'bajo') + ' el flip'); }
  const B = S.bars, day = B.length ? etDay(B[B.length - 1].t) : null, V = withVwap(B.filter((b) => etDay(b.t) === day)), vw = V.length ? V[V.length - 1].vwap : null;
  if (vw != null) { sc += px >= vw ? 0.5 : -0.5; why.push((px >= vw ? 'sobre' : 'bajo') + ' VWAP'); }
  const ab = absorcion(); if (ab && ab.type) { sc += ab.type === 'COMPRADORA' ? 0.5 : -0.5; why.push('absorción ' + ab.type.toLowerCase()); }
  const side = sc >= 2 ? 'CALL' : sc <= -2 ? 'PUT' : 'ESPERAR';
  const R = refLevels(L), eps = px * 0.0005;
  const up = R.filter((r) => r.k > px + eps).sort((a, b) => a.k - b.k)[0] || null, dn = R.filter((r) => r.k < px - eps).sort((a, b) => b.k - a.k)[0] || null;
  const sg = sigmaAnual(), sd = sg ? (sg.s / Math.sqrt(252)) * Math.sqrt(10 / 390) : null;
  const tp = (k) => (sd && k ? Math.min(1, 2 * (1 - Phi(Math.abs(Math.log(k / px)) / sd))) : null);
  let first = null; if (up && dn) { const du = Math.log(up.k / px), dd = Math.log(px / dn.k); first = { up: dd / (du + dd), dn: du / (du + dd) }; }
  const inv = side === 'CALL' ? (dn ? 'Cierre de 15 min debajo de ' + f2(dn.k) + ' (' + dn.name + ') invalida' : '—') : side === 'PUT' ? (up ? 'Cierre de 15 min encima de ' + f2(up.k) + ' (' + up.name + ') invalida' : '—')
    : 'Sin sesgo: espera cierre de 15 min ' + (up ? 'sobre ' + f2(up.k) : '') + (up && dn ? ' o ' : '') + (dn ? 'bajo ' + f2(dn.k) : '');
  const tot = S.gex ? S.gex.total : null, mag = L && L.magnet && L.magnet.net > 0 ? Math.abs(L.magnet.dist) : null, ax = S.bars.length ? adx(serieBaja(15)) : null;
  const rg = tot == null ? null : tot >= 0 && mag != null && mag <= 0.003 ? 'PIN' : tot < 0 && ax != null && ax >= 25 ? 'TENDENCIA' : 'GRIND';
  return { px, side, sc, why, up, dn, pUp: tp(up && up.k), pDn: tp(dn && dn.k), first, src: sg ? sg.src : null, inv, ab, rg, A: atr3() };
}
function renderMapa() {
  const box = $('gmap'), lb = $('lect'), nb = $('gnodes'); if (!box || !lb || !nb) return;
  const L = gexLevels(), pc = (d) => d3.format('+.2f')(d * 100) + '%', pct = (p) => (p == null ? '—' : Math.round(p * 100) + '%');
  const gm = (n) => (n == null ? '—' : (n < 0 ? '−' : '') + money(Math.abs(n)));
  const card = (title, k, cls, lines, score, col, kcls) => {
    const c = el('div', 'gc ' + cls); c.append(el('div', 't', title), el('div', 'k num' + (kcls ? ' ' + kcls : ''), k == null ? '—' : f2(k)));
    if (score != null) { const b = el('div', 'gbar'), i = el('i'); i.style.width = Math.max(0, Math.min(100, score)) + '%'; i.style.background = col; b.append(i); c.append(b); }
    for (const l of lines) c.append(typeof l === 'string' ? el('div', null, l) : l); return c;
  };
  if (!L) box.replaceChildren(el('div', 'gc gq', S.gexErr ? 'GEX de ' + S.tk + ': ' + S.gexErr : 'Esperando el GEX de ' + S.tk + '…'));
  else {
    const vt = (x) => (x.ver ? 'OI verificado: defensa probable' : 'OI débil: defensa no verificable'), w = L.call, p = L.put, m = L.magnet, u = L.up, d = L.dn, V = L.voids || {};
    const vz = (z) => (z ? (z.lo === z.hi ? f2(z.lo) : f2(z.lo) + '–' + f2(z.hi)) + ' · intensidad ' + z.score + '/100 · ' + pc(z.dist) : '—');
    const G = S.gex, ok = G.nOk, n = G.n, ageMin = S.gexAt ? (Date.now() - S.gexAt) / 60000 : null, cov = n ? ok / n : 0;
    const nearS = G.strikes.filter((x) => Math.abs(x.strike - L.spot) / L.spot <= 0.02), nearOk = nearS.filter((x) => x.callOI + x.putOI > 0).length, nc = nearS.length ? nearOk / nearS.length : 0;
    const q = cov >= 0.8 && nc >= 0.8 && (ageMin == null || ageMin <= 10) ? 'COMPLETA' : cov >= 0.5 && nc >= 0.5 && (ageMin == null || ageMin <= 30) ? 'PARCIAL' : 'INCOMPLETA';
    box.replaceChildren(
      card('Call Wall', w && w.k, 'cw', w ? ['Fuerza ' + w.score + '/100 · ' + w.level + ' · ' + vt(w), 'OI CALL ' + d3.format(',')(w.callOI) + ' (' + w.callPct + '%) · PUT ' + d3.format(',')(w.putOI), 'Distancia ' + pc(w.dist)] : ['Sin muro arriba'], w && w.score, 'var(--up)', 'up'),
      card('Put Wall', p && p.k, 'pw', p ? ['Fuerza ' + p.score + '/100 · ' + p.level + ' · ' + vt(p), 'OI PUT ' + d3.format(',')(p.putOI) + ' (' + (100 - p.callPct) + '%) · CALL ' + d3.format(',')(p.callOI), 'Distancia ' + pc(p.dist)] : ['Sin muro abajo'], p && p.score, 'var(--down)', 'down'),
      card('Imán principal', m && m.k, 'im', m ? ['Fuerza ' + m.score + '/100 · GEX neto ' + gm(m.net) + (m.net > 0 ? ' · atrae y frena el precio' : ' · zona de aceleración'), 'Distancia ' + pc(m.dist)] : ['—'], m && m.score, 'var(--gold)'),
      card('Barrera de liquidez ↑↓', u ? u.k : d && d.k, 'ba', [u ? 'Arriba ' + f2(u.k) + ' · fuerza ' + u.score + '/100 · ' + pc(u.dist) : 'Arriba: —', d ? 'Abajo ' + f2(d.k) + ' · fuerza ' + d.score + '/100 · ' + pc(d.dist) : 'Abajo: —'], null),
      card('Vacíos de gamma', null, 'va', ['Superior: ' + vz(V.up), 'Inferior: ' + vz(V.dn), 'Sin gamma que frene: si el precio entra, suele correr hasta el siguiente nodo'], null),
      el('div', 'gq ' + (q === 'COMPLETA' ? 'up' : q === 'PARCIAL' ? 'warn' : 'down'), 'GEX total ' + gm(G.total) + ' · flip ' + (G.flip != null ? f2(G.flip) : 'sin cambio de signo a ±4%') + ' · Calidad del mapa: ' + q + ' · ' + ok + '/' + n + ' contratos con OI e IV · ' + nearOk + '/' + nearS.length + ' strikes a ±2% con OI · ' + (ageMin == null ? 'GEX sin hora' : 'GEX hace ' + Math.round(ageMin) + ' min') + ' · Webull'));
  }
  const N = gexNodes();
  nb.replaceChildren(...(N.length ? N.map((x) => card(x.type + (x.k > (S.last.p || 0) ? ' ↑' : ' ↓'), x.k, x.type === 'BACHE' ? 'bc' : x.type === 'IMÁN' ? 'ni' : 'nn', [pc(x.dist) + ' · GEX ' + gm(x.net) + ' · fuerza ' + x.str + '/100', NODE_TXT[x.type]], null)) : [el('div', 'gc gq', L ? 'Sin nodos marcados a ±1.5% del precio.' : 'Nodos: esperando el GEX…')]));
  const X = lectura(L);
  if (!X) { lb.replaceChildren(el('div', 'gc gq', 'Lectura del momento: esperando precio y velas…')); return; }
  const c1 = el('div', 'gc'), hd = el('div', 'ghd');
  hd.append(el('b', null, 'Lectura del momento · ' + S.tk), el('span', 'gpill ' + (X.side === 'CALL' ? 'up' : X.side === 'PUT' ? 'down' : 'warn'), X.side === 'ESPERAR' ? 'ESPERAR' : 'SESGO ' + X.side));
  c1.append(hd, el('div', null, etFmt.format(new Date()) + ' ET · puntaje ' + d3.format('+.1f')(X.sc) + ' (±2 da sesgo) · solo informativo'), el('div', 'v', X.why.join(' · ')));
  if (X.rg) c1.append(el('div', null, 'Régimen ' + X.rg + ': ' + RG_TXT[X.rg]));
  c1.append(el('div', X.side === 'ESPERAR' ? null : 'warn', X.inv));
  const dist = (r) => (r ? f2(r.k) + ' · ' + r.name + ' · ' + d3.format('+.2f')(r.k - X.px) + (X.A ? ' (' + d3.format('+.1f')((r.k - X.px) / X.A) + ' ATR)' : '') : '—');
  const c2 = el('div', 'gc'); c2.append(el('div', 't', 'Próxima referencia'), el('div', null, 'Arriba'), el('div', 'v up', dist(X.up)), el('div', null, 'Abajo'), el('div', 'v down', dist(X.dn)));
  const c3 = el('div', 'gc'); c3.append(el('div', 't', 'Probabilidad a 10 min (' + (X.src || 'sin volatilidad') + ', sin tendencia)'));
  if (X.first) { const b = el('div', 'gbar2'), i = el('i'); i.style.width = Math.round(X.first.up * 100) + '%'; b.append(i); const r = el('div'); r.append(el('span', 'up', 'CALL ' + pct(X.first.up) + ' a ' + f2(X.up.k)), el('span', null, ' · '), el('span', 'down', 'PUT ' + pct(X.first.dn) + ' a ' + f2(X.dn.k))); c3.append(el('div', 'v', 'Llega primero:'), b, r); }
  c3.append(el('div', null, 'Tocar en 10 min: arriba ' + pct(X.pUp) + ' · abajo ' + pct(X.pDn)));
  const c4 = el('div', 'gc'); c4.append(el('div', 't', 'Absorción (15 min)'));
  if (!X.ab) c4.append(el('div', null, 'Esperando velas…'));
  else { if (X.ab.type) c4.append(el('span', 'gpill ' + (X.ab.type === 'COMPRADORA' ? 'up' : 'down'), 'ABSORCIÓN ' + X.ab.type)); c4.append(el('div', X.ab.type ? 'v' : null, X.ab.note)); }
  lb.replaceChildren(c1, c2, c3, c4);
}
// contador de la vela en curso de la temporalidad elegida (null si no hay vela abierta)
function velaRestante(lb, ms, now) {
  const r = rthNow(now);
  if (S.tf >= 1440) return r ? sessEnd(now) - now : null;
  let e = lb.t + ms; if (S.tf >= 60 && r) e = Math.min(e, sessEnd(now));
  return e > now ? e - now : null;
}
const hmss = (ms) => { const s = Math.max(0, Math.floor(ms / 1000)), h = Math.floor(s / 3600), mm = String(Math.floor((s % 3600) / 60)).padStart(2, '0'), ss = String(s % 60).padStart(2, '0'); return h ? h + ':' + mm + ':' + ss : mm + ':' + ss; };
// cruz del mouse con precio, hora y OHLC de la vela (capa aparte: no redibuja el gráfico)
function cruz(e) {
  const C = S.chart, sv = $('cross'); if (!sv) return; const s = d3.select(sv); s.selectAll('*').remove(); if (!C || !e) return;
  const r = $('fig').getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top; s.attr('viewBox', `0 0 ${C.W} ${C.H}`);
  if (px < C.x0 || px > C.xa + C.axW || py < C.top || py > C.bot) return;
  let b = null, bd = 1e9; for (const q of C.bars) { const d = Math.abs(C.cx(q) - px); if (d < bd) { bd = d; b = q; } }
  const enEje = px > C.xa, xx = b && !enEje ? C.cx(b) : px, v = C.y.invert(py), lc = '#9fb8ae';
  s.append('line').attr('x1', C.x0).attr('x2', C.xa).attr('y1', py).attr('y2', py).attr('stroke', lc).attr('stroke-dasharray', '4 4').attr('stroke-opacity', 0.7);
  if (!enEje) s.append('line').attr('x1', xx).attr('x2', xx).attr('y1', C.top).attr('y2', C.bot).attr('stroke', lc).attr('stroke-dasharray', '4 4').attr('stroke-opacity', 0.7);
  s.append('rect').attr('x', C.xa + 1).attr('y', py - 9).attr('width', C.axW - 2).attr('height', 18).attr('rx', 2).attr('fill', '#2b4a42');
  s.append('text').attr('x', C.xa + C.axW / 2).attr('y', py).attr('dy', '0.35em').attr('text-anchor', 'middle').attr('font-size', 11).attr('font-weight', 700).attr('font-family', 'var(--display)').attr('fill', '#e8f5ef').text(Math.abs(v) >= 1000 ? d3.format(',.1f')(v) : f2(v));
  if (!b || enEje) return;
  const tl = (S.tf >= 1440 ? '' : etFmt.format(new Date(b.t)) + ' · ') + new Intl.DateTimeFormat('es', { timeZone: 'America/New_York', weekday: 'short', day: '2-digit', month: 'short' }).format(new Date(b.t)), tw = tl.length * 6.6 + 12;
  s.append('rect').attr('x', Math.max(C.x0, Math.min(C.xa - tw, xx - tw / 2))).attr('y', C.H - 18).attr('width', tw).attr('height', 17).attr('rx', 2).attr('fill', '#2b4a42');
  s.append('text').attr('x', Math.max(C.x0, Math.min(C.xa - tw, xx - tw / 2)) + tw / 2).attr('y', C.H - 9.5).attr('dy', '0.35em').attr('text-anchor', 'middle').attr('font-size', 11).attr('font-family', 'var(--display)').attr('fill', '#e8f5ef').text(tl);
  const ch = b.c - b.o, col = velaCol(b), vt = b.v ? (b.v >= 1e6 ? (b.v / 1e6).toFixed(2) + 'M' : b.v >= 1e3 ? (b.v / 1e3).toFixed(1) + 'K' : String(b.v)) : '—';
  s.append('text').attr('x', C.x0 + 4).attr('y', C.top + 24).attr('font-size', 11).attr('font-family', 'var(--display)').attr('fill', col)
    .text('O ' + f2(b.o) + '  H ' + f2(b.h) + '  L ' + f2(b.l) + '  C ' + f2(b.c) + '  ' + (ch >= 0 ? '+' : '−') + f2(Math.abs(ch)) + ' (' + d3.format('+.2f')((ch / b.o) * 100) + '%)  V ' + vt);
}
"""

# (referencia exacta, reemplazo)
CAMBIOS = [
    ("</style>", CSS),
    ('  <div class="fig" id="fig"><svg id="svg" role="img" aria-label="Velas con niveles y eventos"></svg></div>',
     '  <div class="fig" id="fig"><svg id="svg" role="img" aria-label="Velas con niveles y eventos"></svg><svg id="cross" aria-hidden="true"></svg></div>\n'
     '  <div class="gsec">MAPA GEX · muros, imán, barreras y vacíos</div><div class="gmap" id="gmap"></div>\n'
     '  <div class="gsec">NODOS A ±1.5% DEL PRECIO</div><div class="gnodes" id="gnodes"></div>\n'
     '  <div class="lectg" id="lect"></div>'),
    # GEX: guardar GEX de CALL y PUT por strike, IV ATM y conteo de contratos
    ("const s = by.get(r.strike) || { strike: r.strike, callOI: 0, putOI: 0, net: 0 }; const gx = r.gamma * r.oi * u * (r.type === 'CALL' ? 1 : -1); s.net += gx; if (r.type === 'CALL') s.callOI += r.oi; else s.putOI += r.oi; by.set(r.strike, s); }",
     "const s = by.get(r.strike) || { strike: r.strike, callOI: 0, putOI: 0, net: 0, callGex: 0, putGex: 0 }; const gx = r.gamma * r.oi * u * (r.type === 'CALL' ? 1 : -1); s.net += gx; if (r.type === 'CALL') { s.callOI += r.oi; s.callGex += gx; } else { s.putOI += r.oi; s.putGex += gx; } by.set(r.strike, s); }"),
    ("if (g === gen) { S.gex = { strikes, flip, total: d3.sum(strikes, (s) => s.net) };",
     "const eIv = exps.find((d) => d > today) || exps[0], atm = ok.filter((r) => r.exp === eIv && Math.abs(r.strike - spot) / spot <= 0.01), iv = atm.length ? d3.mean(atm, (r) => r.iv) : d3.median(ok, (r) => r.iv);\n"
     "    if (g === gen) { S.gex = { strikes, flip, total: d3.sum(strikes, (s) => s.net), iv: iv || null, n: legs.length, nOk: ok.length };"),
    # escala de precio: manual si el usuario arrastró en vertical
    ("  const pad = (hi - lo) * 0.08 || 0.1, y = d3.scaleLinear([lo - pad, hi + pad], [H - m.b, m.t]), inY = (v) => v >= lo - pad && v <= hi + pad;",
     "  let pad = (hi - lo) * 0.08 || 0.1; if (S.view.yd) { lo = S.view.yd[0]; hi = S.view.yd[1]; pad = 0; }\n"
     "  const y = d3.scaleLinear([lo - pad, hi + pad], [H - m.b, m.t]), inY = (v) => v >= lo - pad && v <= hi + pad;"),
    # cuadrícula vertical (como TradingView)
    ("    s.append('line').attr('x1', xa).attr('x2', xa).attr('y1', m.t).attr('y2', H - m.b).attr('stroke', 'var(--line)');\n  }",
     "    s.append('line').attr('x1', xa).attr('x2', xa).attr('y1', m.t).attr('y2', H - m.b).attr('stroke', 'var(--line)');\n"
     "    const stG = Math.max(1, Math.ceil(bars.length / Math.max(2, Math.floor((xr - m.l) / 58))));\n"
     "    if (!S.zoom) bars.forEach((b, i) => { if (i % stG === 0) s.append('line').attr('x1', cx(b)).attr('x2', cx(b)).attr('y1', m.t).attr('y2', H - m.b).attr('stroke', 'var(--line)').attr('stroke-opacity', 0.35); });\n"
     "    if (S.gex) { const L = gexLevels(), V = (L && L.voids) || {}; // vacíos de gamma como franja tenue\n"
     "      for (const z of [V.up, V.dn]) if (z) { const a = Math.max(z.lo, lo - pad), c = Math.min(z.hi === z.lo ? z.hi + 0.0005 * z.hi : z.hi, hi + pad); if (c > a) { s.append('rect').attr('x', m.l).attr('width', xa - m.l).attr('y', y(c)).attr('height', Math.max(2, y(a) - y(c))).attr('fill', '#b58cff').attr('fill-opacity', 0.07); s.append('text').attr('x', m.l + 4).attr('y', y(a) - 3).attr('font-size', 9.5).attr('font-family', 'var(--display)').attr('fill', '#b58cff').text('VACÍO γ'); } }\n"
     "      for (const nd of gexNodes()) if (nd.type !== 'IMÁN' && inY(nd.k)) { const c = nd.type === 'BACHE' ? 'var(--blue)' : 'var(--down)'; s.append('line').attr('x1', m.l).attr('x2', xa).attr('y1', y(nd.k)).attr('y2', y(nd.k)).attr('stroke', c).attr('stroke-dasharray', '1 4').attr('stroke-opacity', 0.6); s.append('text').attr('x', xa - 4).attr('y', y(nd.k) - 3).attr('text-anchor', 'end').attr('font-size', 9.5).attr('font-family', 'var(--display)').attr('fill', c).text((nd.type === 'BACHE' ? 'BACHE ' : 'NODO − ') + f2(nd.k)); }\n"
     "    }\n  }"),
    # aviso de vista manual
    ("  if (S.view.n || S.view.off) s.append('text')",
     "  if (S.view.n || S.view.off || S.view.yd) s.append('text')"),
    ("text(bars.length + ' velas' + (S.view.off ? ' · −' + S.view.off : '') + ' · doble clic: restablecer');",
     "text(bars.length + ' velas' + (S.view.off ? ' · −' + S.view.off : '') + (S.view.yd ? ' · precio manual' : '') + ' · doble clic: restablecer');"),
    # perfil de volumen del rango visible + volumen más visible
    ("  const vmax = d3.max(bars, (b) => b.v) || 1;\n  for (const b of bars) s.append('rect').attr('x', x(b.t)).attr('width', x.bandwidth()).attr('y', H - m.b - 22 * (b.v / vmax)).attr('height', 22 * (b.v / vmax)).attr('fill', velaCol(b)).attr('fill-opacity', 0.22);",
     "  { // perfil de volumen del rango visible: compra (sube) y venta (baja) por precio, POC y área de valor 70%\n"
     "    const [d0, d1] = y.domain(), NB = Math.max(24, Math.min(80, Math.round((H - m.b - m.t) / 6))), bs = (d1 - d0) / NB, up = new Float64Array(NB), dn = new Float64Array(NB);\n"
     "    for (const b of bars) { const v = b.v || 0; if (!v || !(b.h >= b.l)) continue; const i0 = Math.floor((b.l - d0) / bs), i1 = Math.floor((b.h - d0) / bs), nn = i1 - i0 + 1, A = b.c >= b.o ? up : dn;\n"
     "      for (let i = Math.max(0, i0); i <= Math.min(NB - 1, i1); i++) A[i] += v / nn; }\n"
     "    const tot = Array.from(up, (u2, i) => u2 + dn[i]), mx = d3.max(tot) || 0;\n"
     "    if (mx > 0) { const poc = tot.indexOf(mx), all = d3.sum(tot); let a = poc, z = poc, acc = tot[poc];\n"
     "      while (acc < 0.7 * all && (a > 0 || z < NB - 1)) { const na = a > 0 ? tot[a - 1] : -1, nz = z < NB - 1 ? tot[z + 1] : -1; if (nz >= na) acc += tot[++z]; else acc += tot[--a]; }\n"
     "      const maxW = Math.min((xa - m.l) * 0.3, 280), hb = Math.max(1, (H - m.b - m.t) / NB - 1);\n"
     "      for (let i = 0; i < NB; i++) { if (!tot[i]) continue; const yy = y(d0 + (i + 1) * bs), wU = (maxW * up[i]) / mx, wD = (maxW * dn[i]) / mx, op = i >= a && i <= z ? 0.26 : 0.12;\n"
     "        s.append('rect').attr('x', xa - wU - wD).attr('y', yy).attr('width', wU).attr('height', hb).attr('fill', '#4fd1c5').attr('fill-opacity', op);\n"
     "        s.append('rect').attr('x', xa - wD).attr('y', yy).attr('width', wD).attr('height', hb).attr('fill', '#ff5f7e').attr('fill-opacity', op); }\n"
     "      for (const [nm, pv2, c, dash] of [['POC', d0 + (poc + 0.5) * bs, '#f2c14e', null], ['VAH', d0 + (z + 1) * bs, '#7fa8ff', '3 3'], ['VAL', d0 + a * bs, '#7fa8ff', '3 3']]) {\n"
     "        s.append('line').attr('x1', m.l).attr('x2', xa).attr('y1', y(pv2)).attr('y2', y(pv2)).attr('stroke', c).attr('stroke-dasharray', dash).attr('stroke-opacity', nm === 'POC' ? 0.75 : 0.45);\n"
     "        s.append('text').attr('x', xa - maxW - 4).attr('y', y(pv2) - 3).attr('text-anchor', 'end').attr('font-size', 9.5).attr('font-family', 'var(--display)').attr('fill', c).attr('fill-opacity', 0.9).text(nm + ' ' + f2(pv2)); } }\n"
     "  }\n"
     "  const vmax = d3.max(bars, (b) => b.v) || 1, vh = Math.max(22, (H - m.b - m.t) * 0.14);\n"
     "  for (const b of bars) s.append('rect').attr('x', x(b.t)).attr('width', x.bandwidth()).attr('y', H - m.b - vh * (b.v / vmax)).attr('height', vh * (b.v / vmax)).attr('fill', velaCol(b)).attr('fill-opacity', 0.28);"),
    # precio actual con el contador de la vela abajo (como TradingView)
    ("  if (inY(lb.c)) { const up = lb.c >= lb.o, col2 = up ? 'var(--up)' : 'var(--down)', yy = y(lb.c), hh = narrow ? 18 : 20;",
     "  { const lb = all[all.length - 1]; if (inY(lb.c)) { const up = lb.c >= lb.o, col2 = up ? 'var(--up)' : 'var(--down)', yy = y(lb.c), hh = narrow ? 18 : 20, rest = velaRestante(lb, ms, now);\n"
     "    if (rest != null) { s.append('rect').attr('x', xa + 1).attr('y', yy + hh / 2 - 1).attr('width', axW - 2).attr('height', narrow ? 15 : 16).attr('rx', 2).attr('fill', col2).attr('fill-opacity', 0.75);\n"
     "      s.append('text').attr('x', xa + axW / 2).attr('y', yy + hh / 2 + (narrow ? 6.5 : 7)).attr('dy', '0.35em').attr('text-anchor', 'middle').attr('font-size', narrow ? 10 : 11).attr('font-weight', 700).attr('font-family', 'var(--display)').attr('fill', '#04110c').text(hmss(rest)); }"),
    ("f2(lb.c)); }\n  const tags", "f2(lb.c)); } }\n  const tags"),
    ("attr('x', xr - 4).attr('y', m.t + 10).attr('text-anchor', 'end')", "attr('x', xr - 4).attr('y', H - m.b - 4).attr('text-anchor', 'end')"),
    # guardar escalas para la cruz y el arrastre
    ("  $('sup').textContent = '$' + f2(pv.s);",
     "  S.chart = { y, W, H, xa, axW, x0: m.l, top: m.t, bot: H - m.b, step: x.step(), bars, cx }; if (S.mouse) cruz(S.mouse);\n"
     "  $('sup').textContent = '$' + f2(pv.s);"),
    # funciones nuevas antes del gráfico
    ("// ---------- gráfico ----------\nfunction draw() {",
     JS_MAPA + "\n// ---------- gráfico ----------\nfunction draw() {"),
    # render: mapa después del gráfico, sin que un error lo tumbe
    ("renderCtx(); pintarTend(); draw(); }); };",
     "renderCtx(); pintarTend(); draw(); try { renderMapa(); } catch (e) { const b = $('gmap'); if (b) b.textContent = 'Mapa GEX: ' + ((e && e.message) || 'error'); } }); };"),
    # arrastre en 4 direcciones; en el eje de precio estira o encoge; doble clic vuelve a automático
    ("{ let dx = null, off0 = 0; const fig = $('fig');\n"
     "  fig.addEventListener('pointerdown', (e) => { if (e.pointerType !== 'mouse') return; dx = e.clientX; off0 = S.view.off || 0; fig.classList.add('drag'); });\n",
     "{ let D = null; const fig = $('fig');\n"
     "  fig.addEventListener('pointerdown', (e) => { if (e.pointerType !== 'mouse' || e.button !== 0 || !S.chart) return; const r = fig.getBoundingClientRect();\n"
     "    D = { x: e.clientX, y: e.clientY, off: S.view.off || 0, n: S.view.n || S.view.vis, dom: (S.view.yd || S.chart.y.domain()).slice(), eje: e.clientX - r.left > S.chart.xa, movY: !!S.view.yd }; fig.classList.add('drag'); e.preventDefault(); });\n"
     "  fig.addEventListener('pointermove', (e) => { if (e.pointerType !== 'mouse') return; S.mouse = { clientX: e.clientX, clientY: e.clientY }; if (!D) cruz(S.mouse); });\n"
     "  fig.addEventListener('pointerleave', () => { S.mouse = null; cruz(null); });\n"
     "  window.addEventListener('pointermove', (e) => { if (!D || !S.chart) return; const dy = e.clientY - D.y, span = D.dom[1] - D.dom[0], ppx = span / Math.max(1, S.chart.bot - S.chart.top);\n"
     "    if (D.eje) { const f = Math.exp(dy * 0.006), mid = (D.dom[0] + D.dom[1]) / 2; S.view.yd = [mid - (span * f) / 2, mid + (span * f) / 2]; }\n"
     "    else { S.view.off = Math.max(0, D.off + Math.round((e.clientX - D.x) / Math.max(2, S.chart.step))); if (!S.view.n) S.view.n = D.n; if (D.movY || Math.abs(dy) > 6) { D.movY = true; S.view.yd = [D.dom[0] + dy * ppx, D.dom[1] + dy * ppx]; } }\n"
     "    render(); });\n"
     "  window.addEventListener('pointerup', () => { if (!D) return; D = null; fig.classList.remove('drag'); });\n"
     "  fig.addEventListener('dblclick', () => { S.view = { n: null, off: 0, yd: null }; render(); }); }\n"
     "/* arrastre anterior (solo horizontal), desactivado por grafico-tv v1:\n"
     "{ let dx = null, off0 = 0; const fig = $('fig');\n"
     "  fig.addEventListener('pointerdown', (e) => { if (e.pointerType !== 'mouse') return; dx = e.clientX; off0 = S.view.off || 0; fig.classList.add('drag'); });\n"),
    ("  fig.addEventListener('dblclick', () => { S.view = { n: null, off: 0 }; render(); }); }\n",
     "  fig.addEventListener('dblclick', () => { S.view = { n: null, off: 0 }; render(); }); }\n*/\n"),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: grafico-tv v1 ya está aplicado")
        return 0
    for ref, nuevo in CAMBIOS:
        n = t.count(ref)
        if n != 1:
            print(f"ABORTO: la referencia aparece {n} veces (debe ser 1): {ref[:90]!r}")
            return 1
        t = t.replace(ref, nuevo)
    RUTA.write_text(t, encoding="utf-8")
    print("grafico-tv v1 aplicado en", RUTA)
    return 0


if __name__ == "__main__":
    sys.exit(main())
