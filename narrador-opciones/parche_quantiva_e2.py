#!/usr/bin/env python3
"""quantiva-e2 v1 — etapa 2 del Narrador estilo Quantiva: capas de flujo y niveles en el gráfico.
Delta por vela, operaciones grandes, ráfagas / absorción / desequilibrio, zonas de volumen (HVN), POC sin visitar y
footprint al acercar. Fuente del flujo: servicio `flujo` (Webull, solo panel, vía /oficina/flujo/), las operaciones que
la página ya lee (otros tickers) o Tradier en Academy (rotulado "estimado"). HVN y POC salen de las velas de 1 min.
Uso: python3 parche_quantiva_e2.py [ruta index.html]   (idempotente; respaldo .bak-quantiva2-* antes de escribir)
"""
import shutil
import sys
import time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
INI = "// ---------- quantiva-e2 v1"
FIN = "// ---------- fin quantiva-e2"
ANCLA_BLOQUE = "}\nif (window.ACADEMIA) document.querySelectorAll('.lvtf')"   # cierre de if (!GRID) { ... }
ANCLA_CAPA = "  try { radarCapa(s, bars, cx, y, inY, ms, xr); } catch (e) { /* radar v1: sin capa si falla */ }\n"
CAPA = "  try { if (typeof quantivaCapa === 'function') quantivaCapa(s, bars, cx, y, ms, xr, m.l, m.t, H - m.b, x.step()); } catch (e) { /* quantiva-e2 v1: sin capas si falla */ }\n"
ANCLA_IND = "['rsi', 'RSI 14 (panel)', 0], ['macd', 'MACD 12, 26, 9 (panel)', 0], ['atr', 'ATR 14 (panel)', 0]];"
IND_NUEVO = ("['rsi', 'RSI 14 (panel)', 0], ['macd', 'MACD 12, 26, 9 (panel)', 0], ['atr', 'ATR 14 (panel)', 0],\n"
             "  ['delta', 'Delta por vela', 0], ['grandes', 'Operaciones grandes', 0], ['evflujo', 'Ráfagas, absorción y desequilibrio', 0],\n"
             "  ['hvn', 'Zonas de volumen 24 h (HVN)', 0], ['pocv', 'POC sin visitar (5 días)', 0], ['fprint', 'Footprint (al acercar)', 0]]; // quantiva-e2 v1")
ANCLA_SEC = "if (i === 10) sec('PANELES ABAJO');"
SEC_NUEVA = "if (i === 10) sec('PANELES ABAJO'); if (i === 13) sec('FLUJO Y NIVELES'); /* quantiva-e2 v1 */"

JS = INI + r""": capas de flujo y niveles ----------
const QE2 = (() => {
  const paso = (p) => (p < 50 ? 0.01 : p < 200 ? 0.05 : p < 1000 ? 0.10 : 0.25);
  const nivel = (p, ps = paso(p)) => Math.round(Math.round(p / ps) * ps * 100) / 100;
  function fuenteFlujo(tk, grabados, academia) { return academia ? 'estimado' : (grabados || []).includes(tk) ? 'servicio' : 'pagina'; }
  function deltaDesdeTicks(ticks, ms) {   // ticks {t, p, v, s: 1 | -1 | 0} -> Map(inicio de vela -> {compra, venta, delta, hueco, niveles})
    const m = new Map();
    for (const x of ticks) {
      if (!x.s) continue;
      const k = x.t - (x.t % ms); let d = m.get(k);
      if (!d) { d = { compra: 0, venta: 0, delta: 0, hueco: false, niveles: {} }; m.set(k, d); }
      const nv = (d.niveles[nivel(x.p)] = d.niveles[nivel(x.p)] || [0, 0]);
      if (x.s > 0) { d.compra += x.v; nv[0] += x.v; } else { d.venta += x.v; nv[1] += x.v; }
      d.delta = d.compra - d.venta;
    }
    return new Map([...m.entries()].sort((a, b) => a[0] - b[0]));
  }
  function sumarVelas(velas, ms) {   // velas de 1 min del servicio -> velas de la temporalidad del gráfico
    const m = new Map();
    for (const v of velas || []) {
      const k = v.t - (v.t % ms); let d = m.get(k);
      if (!d) { d = { compra: 0, venta: 0, delta: 0, hueco: false, niveles: {} }; m.set(k, d); }
      d.compra += v.compra; d.venta += v.venta; d.delta = d.compra - d.venta; d.hueco = d.hueco || !!v.hueco;
      for (const [p, cv] of Object.entries(v.niveles || {})) { const n = (d.niveles[p] = d.niveles[p] || [0, 0]); n[0] += cv[0]; n[1] += cv[1]; }
    }
    return m;
  }
  function perfil(bars, ps) {   // volumen repartido entre los niveles que tocó cada vela
    const niv = new Map();
    for (const b of bars || []) {
      if (!(b.v > 0) || b.h == null || b.l == null) continue;
      const a = nivel(b.l, ps), z = nivel(b.h, ps), n = Math.max(1, Math.round((z - a) / ps) + 1);
      for (let i = 0; i < n; i++) { const k = Math.round((a + i * ps) * 100) / 100; niv.set(k, (niv.get(k) || 0) + b.v / n); }
    }
    if (!niv.size) return { niveles: niv, poc: null, hvn: [] };
    let poc = null, mx = -1; for (const [k, v] of [...niv.entries()].sort((a, b) => a[0] - b[0])) if (v > mx) { mx = v; poc = k; }
    const media = [...niv.values()].reduce((a, b) => a + b, 0) / niv.size, r = (k) => Math.round(k * 100) / 100;
    const hvn = [...niv.entries()].filter(([k, v]) => v >= 1.5 * media && v >= (niv.get(r(k - ps)) || 0) && v >= (niv.get(r(k + ps)) || 0))
      .sort((a, b) => b[1] - a[1]).slice(0, 5).map(([k]) => k);
    return { niveles: niv, poc, hvn };
  }
  function pocsNoVisitados(barsPorDia, hoyBars) {
    const out = [];
    barsPorDia.forEach((d, i) => {
      const ref = d.bars.find((b) => b.c != null), ps = ref ? paso(ref.c) : 0.1, poc = perfil(d.bars, ps).poc; if (poc == null) return;
      const despues = [...barsPorDia.slice(i + 1).flatMap((x) => x.bars), ...(hoyBars || [])];
      if (!despues.some((b) => b.l <= poc && poc <= b.h)) out.push({ dia: d.dia, poc });
    });
    return out;
  }
  const corto = (n) => (n >= 1e6 ? (n / 1e6).toFixed(1) + 'M' : n >= 1e3 ? (n / 1e3).toFixed(1) + 'k' : String(Math.round(n))).replace('.0', '');
  const textoFootprint = (c, v) => corto(c) + '×' + corto(v);
  return { paso, nivel, fuenteFlujo, deltaDesdeTicks, sumarVelas, perfil, pocsNoVisitados, textoFootprint };
})();
if (typeof QE1 !== 'undefined') {   // los modos de la etapa 1 encienden también las capas nuevas
  QE1.MODOS.flujo = { vol: 1, vwap: 1, delta: 1, grandes: 1, evflujo: 1, fprint: 1 };
  QE1.MODOS.niveles = { vp: 1, vwap: 1, ob: 1, hvn: 1, pocv: 1 };
}
const Q2S = { grabados: [], serv: { tk: null, velas: [], ev: [], at: 0 }, tk: null, ticks: [], vistos: new Set(), m5: { tk: null, bars: [], at: 0 } };
const UMBRAL_GRANDE = { SPY: 1e6, QQQ: 1e6, IWM: 5e5 };
function quantivaCapa(s, bars, cx, y, ms, xr, x0, top, bot, bw) {
  const ON = ['delta', 'grandes', 'evflujo', 'hvn', 'pocv', 'fprint'].filter((k) => IND[k]); if (!ON.length || !bars.length) return;
  const g = s.append('g').attr('class', 'qe2').attr('pointer-events', 'none'), t0 = bars[0].t, t1 = bars[bars.length - 1].t + ms;
  const enY = (p) => { const v = y(p); return v >= top && v <= bot ? v : null; }, barDe = (t) => bars.find((b) => b.t <= t && t < b.t + ms);
  const fuente = QE2.fuenteFlujo(S.tk, Q2S.grabados, !!window.ACADEMIA), serv = fuente === 'servicio' && Q2S.serv.tk === S.tk;
  const datos = serv ? QE2.sumarVelas(Q2S.serv.velas, ms) : QE2.deltaDesdeTicks(Q2S.tk === S.tk ? Q2S.ticks : [], ms);
  const txt = (x, yy, t, col, sz = 10, anchor = 'start') => g.append('text').attr('x', x).attr('y', yy).attr('font-size', sz).attr('font-weight', 700).attr('font-family', 'var(--display)').attr('text-anchor', anchor).attr('fill', col).text(t);
  const flujoOn = IND.delta || IND.grandes || IND.evflujo || IND.fprint;
  if (flujoOn) txt(x0 + 4, bot - 4, 'Flujo: ' + (fuente === 'servicio' ? (serv ? 'Webull' : 'Webull (cargando)') : fuente === 'pagina' ? 'desde que abriste la página' : 'estimado (Tradier)'), 'var(--muted)', 9.5);
  if (IND.hvn || IND.pocv) {
    const ref = S.bars[S.bars.length - 1], ps = ref ? QE2.paso(ref.c) : 0.1, dia = (t) => etDay(t), hoy = ref ? dia(ref.t) : '';
    if (IND.hvn) { const desde = Date.now() - 864e5, P = QE2.perfil(S.bars.filter((b) => b.t >= desde), ps);
      for (const h of P.hvn) { const a = y(h + ps / 2), b = y(h - ps / 2); if (b < top || a > bot) continue;
        g.append('rect').attr('x', x0).attr('width', xr - x0).attr('y', Math.max(top, a)).attr('height', Math.max(3, Math.min(bot, b) - Math.max(top, a))).attr('fill', '#4fd1c5').attr('fill-opacity', 0.09);
        txt(xr - 2, Math.max(top + 9, a + 9), 'HVN ' + f2(h), '#4fd1c5', 9, 'end'); } }
    if (IND.pocv) { const porDia = new Map(), B5 = Q2S.m5.tk === S.tk && Q2S.m5.bars.length ? Q2S.m5.bars : S.bars; for (const b of B5) { const d = dia(b.t); if (d !== hoy) { if (!porDia.has(d)) porDia.set(d, []); porDia.get(d).push(b); } }
      const dias = [...porDia.keys()].sort().slice(-5).map((d) => ({ dia: d, bars: porDia.get(d) }));
      for (const p of QE2.pocsNoVisitados(dias, [...B5, ...S.bars].filter((b) => dia(b.t) === hoy))) { const yy = enY(p.poc); if (yy == null) continue;
        g.append('line').attr('x1', x0).attr('x2', xr).attr('y1', yy).attr('y2', yy).attr('stroke', '#b58cff').attr('stroke-dasharray', '6 4').attr('stroke-opacity', 0.8);
        txt(xr - 2, yy - 3, 'POC ' + p.dia.slice(5) + ' ' + f2(p.poc), '#b58cff', 9, 'end'); } }
  }
  if (IND.delta && datos.size) {
    const vis = bars.map((b) => datos.get(b.t)).filter(Boolean), mx = Math.max(1, ...vis.map((d) => Math.abs(d.delta))), base = top + 20;
    txt(x0 + 4, top + 9, 'Delta', 'var(--muted)', 9);
    for (const b of bars) { const d = datos.get(b.t); if (!d || !d.delta) continue; const h = 16 * Math.abs(d.delta) / mx;
      g.append('rect').attr('x', cx(b) - bw * 0.35).attr('width', bw * 0.7).attr('y', d.delta > 0 ? base - h : base).attr('height', Math.max(1, h))
        .attr('fill', d.delta > 0 ? 'var(--up)' : 'var(--down)').attr('fill-opacity', d.hueco ? 0.25 : 0.75); }
  }
  if (IND.grandes) {
    const L = serv ? Q2S.serv.ev.filter((e) => e.tipo === 'GRANDE') : (Q2S.tk === S.tk ? Q2S.ticks : []).filter((x) => x.p * x.v >= (UMBRAL_GRANDE[S.tk] || 2.5e5)).map((x) => ({ t: x.t, precio: x.p, lado: x.s, valor: x.p * x.v }));
    const vis = L.filter((e) => e.t >= t0 && e.t < t1), mx = Math.max(1, ...vis.map((e) => e.valor));
    for (const e of vis) { const b = barDe(e.t), yy = enY(e.precio); if (!b || yy == null) continue;
      g.append('circle').attr('cx', cx(b)).attr('cy', yy).attr('r', 3 + 9 * Math.sqrt(e.valor / mx)).attr('fill', e.lado > 0 ? 'var(--up)' : e.lado < 0 ? 'var(--down)' : 'var(--gold)').attr('fill-opacity', 0.25)
        .attr('stroke', e.lado > 0 ? 'var(--up)' : e.lado < 0 ? 'var(--down)' : 'var(--gold)').attr('stroke-opacity', 0.8); }
  }
  if (IND.evflujo && serv) {
    const SIM = { RAFAGA: '⚡', ABSORCION: '◆', DESEQUILIBRIO: '▮' };
    for (const e of Q2S.serv.ev) { if (!SIM[e.tipo] || e.t < t0 || e.t >= t1) continue; const b = barDe(e.t), yy = enY(e.precio); if (!b || yy == null) continue;
      txt(cx(b) + bw * 0.45, yy + 4, SIM[e.tipo], e.lado > 0 ? 'var(--up)' : 'var(--down)', 12); }
  }
  if (IND.fprint && bw >= 60) {
    for (const b of bars) { const d = datos.get(b.t); if (!d) continue;
      for (const [p, cv] of Object.entries(d.niveles)) { const yy = enY(+p); if (yy == null) continue;
        txt(cx(b), yy + 3, QE2.textoFootprint(cv[0], cv[1]), cv[0] >= cv[1] ? 'var(--up)' : 'var(--down)', 9, 'middle'); } }
  }
}
if (typeof document !== 'undefined') (() => {   // lectura de datos: servicio flujo (panel) u operaciones que ya lee la página
  for (const k of ['delta', 'grandes', 'evflujo', 'hvn', 'pocv', 'fprint']) if (!(k in IND)) IND[k] = false;
  const leer = async (u) => { try { const r = await fetch(u, { credentials: 'same-origin', cache: 'no-store' }); return r.ok ? await r.json() : null; } catch (e) { return null; } };
  async function salud() { if (!ENPANEL || window.ACADEMIA) return; const d = await leer('/oficina/flujo/salud'); Q2S.grabados = (d && d.tickers) || []; }
  async function servicio() {
    if (QE2.fuenteFlujo(S.tk, Q2S.grabados, !!window.ACADEMIA) !== 'servicio') return;
    const tk = S.tk, [a, b] = await Promise.all([leer('/oficina/flujo/api/flujo?tk=' + tk), leer('/oficina/flujo/api/eventos?tk=' + tk)]);
    if (tk === S.tk && a) { Q2S.serv = { tk, velas: a.velas || [], ev: (b && b.eventos) || [], at: Date.now() }; render(); }
  }
  function acumular() {
    if (Q2S.tk !== S.tk) { Q2S.tk = S.tk; Q2S.ticks = []; Q2S.vistos = new Set(); }
    for (const x of S.ticks || []) { const k = x.t + '|' + x.p + '|' + x.v + '|' + x.s; if (Q2S.vistos.has(k)) continue; Q2S.vistos.add(k); Q2S.ticks.push({ t: x.t, p: x.p, v: x.v, s: x.s }); }
    if (Q2S.ticks.length > 300000) { Q2S.ticks = Q2S.ticks.slice(-200000); Q2S.vistos = new Set(Q2S.ticks.map((x) => x.t + '|' + x.p + '|' + x.v + '|' + x.s)); }
  }
  async function velas5() {   // 6 días de velas de 5 min para los POC sin visitar (la página solo trae ~2 días de 1 min)
    if (!IND.pocv || (Q2S.m5.tk === S.tk && Date.now() - Q2S.m5.at < 600000)) return;
    const tk = S.tk; Q2S.m5.at = Date.now();
    try { const b = wbBars(await call(WB, 'get_stock_bars', { symbols: [tk], category: ETF.has(tk) ? 'US_ETF' : 'US_STOCK', timespan: 'M5', count: 500, trading_sessions: 'RTH' }), tk);
      if (tk === S.tk) { Q2S.m5 = { tk, bars: b || [], at: Date.now() }; render(); } } catch (e) { /* sin velas de 5 min: se usan las de 1 min */ }
  }
  salud(); setInterval(salud, 60000); setInterval(velas5, 5000);
  let ult = '';
  setInterval(() => { acumular(); const k = S.tk; if (k !== ult || Date.now() - Q2S.serv.at > 15000) { ult = k; servicio(); } }, 4000);
})();
""" + FIN + "\n"


def insertar(t: str, a: str, b: str, despues: bool = False) -> str:
    if t.count(a) != 1:
        sys.exit(f"ABORTO: el texto de referencia aparece {t.count(a)} veces: {a.strip()[:70]}")
    return t.replace(a, a + b if despues else b + a)


def main():
    t = RUTA.read_text(encoding="utf-8")
    if INI in t:   # se reemplaza la versión anterior en el mismo lugar
        a, b = t.index(INI), t.index(FIN)
        nuevo = t[:a] + JS + t[t.index("\n", b) + 1:]
    else:
        base = insertar(t, ANCLA_CAPA, CAPA, despues=True)
        base = base.replace(ANCLA_IND, IND_NUEVO) if base.count(ANCLA_IND) == 1 else sys.exit("ABORTO: IND_DEF no encontrado")
        base = base.replace(ANCLA_SEC, SEC_NUEVA) if base.count(ANCLA_SEC) == 1 else sys.exit("ABORTO: sección de indicadores no encontrada")
        nuevo = insertar(base, ANCLA_BLOQUE, JS)
    if nuevo == t:
        print("sin cambios (quantiva-e2 al día)")
        return
    shutil.copy2(RUTA, RUTA.with_name(RUTA.name + ".bak-quantiva2-" + time.strftime("%Y%m%d-%H%M%S")))
    RUTA.write_text(nuevo, encoding="utf-8")
    print("quantiva-e2 aplicado al Narrador")


if __name__ == "__main__":
    main()
