#!/usr/bin/env python3
"""ob-grafico v1 — order blocks del indicador "Aidesing Probabilistic Order Blocks Pro" en el gráfico, de forma suave:
  - misma lógica del indicador (BOS externo/interno, vela origen, score, duplicados, invalidación por cierre)
  - solo 3m y 5m con score ≥ 70 (los que mejor reaccionaron en el estudio), solo los vigentes
  - como mucho 2 por encima y 2 por debajo del precio (más el que contiene al precio), franjas muy tenues
    con una etiqueta chica a la derecha ("OB 5m ↑ 82"); los ya retesteados (TOMADO) más tenues todavía
  - se puede apagar en Indicadores ("Order blocks 3m/5m")
Uso: python3 parche_ob_grafico.py [ruta index.html]   (idempotente)
"""
import sys
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "ob-grafico v1"

JS = r"""
// ---------- ob-grafico v1: order blocks del indicador Aidesing OB Pro (3m y 5m, score ≥ 70) ----------
function obsIndicador(B, tfMin) {
  const n = B.length, o = B.map((b) => b.o), h = B.map((b) => b.h), l = B.map((b) => b.l), c = B.map((b) => b.c), v = B.map((b) => b.v || 0);
  if (n < 70) return [];
  const rmaA = (x, p) => { const r = []; let a = null; x.forEach((val, i) => { if (i < p - 1) { r.push(null); return; } a = i === p - 1 ? x.slice(0, p).reduce((s, y) => s + y, 0) / p : (a * (p - 1) + val) / p; r.push(a); }); return r; };
  const tr = h.map((_, i) => (i ? Math.max(h[i] - l[i], Math.abs(h[i] - c[i - 1]), Math.abs(l[i] - c[i - 1])) : h[0] - l[0])), atr = rmaA(tr, 14), e20 = ema(c, 20), e50 = ema(c, 50);
  const ru = rmaA(c.map((x, i) => (i ? Math.max(0, x - c[i - 1]) : 0)), 14), rd = rmaA(c.map((x, i) => (i ? Math.max(0, c[i - 1] - x) : 0)), 14);
  const hh = (i, p) => Math.max(...h.slice(i - p + 1, i + 1)), ll = (i, p) => Math.min(...l.slice(i - p + 1, i + 1));
  const act = { true: [], false: [] };
  for (let i = 60; i < n; i++) {
    if (atr[i] == null || ru[i] == null) continue;
    const rsi = rd[i] === 0 ? 100 : 100 - 100 / (1 + ru[i] / rd[i]), disp = atr[i] ? Math.abs(c[i] - o[i]) / atr[i] : 0;
    const vavg = v.slice(i - 19, i + 1).reduce((s, y) => s + y, 0) / 20, rv = vavg ? v[i] / vavg : 0;
    const extUp = c[i] > hh(i - 1, 5) && c[i - 1] <= hh(i - 2, 5), extDn = c[i] < ll(i - 1, 5) && c[i - 1] >= ll(i - 2, 5);
    const ih = Math.max(h[i - 1], h[i - 2], h[i - 3]), il = Math.min(l[i - 1], l[i - 2], l[i - 3]);
    for (const [bull, bos, ext] of [[true, extUp || (c[i] > ih && c[i - 1] <= ih && disp >= 0.6), extUp], [false, extDn || (c[i] < il && c[i - 1] >= il && disp >= 0.6), extDn]]) {
      if (!bos) continue; let org = 1;
      for (let j = 1; j <= 10; j++) { if (bull && c[i - j] < o[i - j] && l[i - j] < l[i - org]) org = j; if (!bull && c[i - j] > o[i - j] && h[i - j] > h[i - org]) org = j; }
      if (bull ? !(c[i - org] < o[i - org]) : !(c[i - org] > o[i - org])) continue;
      const top = h[i - org], bot = l[i - org], tb = c[i] > e20[i] && e20[i] > e50[i], ts = c[i] < e20[i] && e20[i] < e50[i];
      let sc = 48 + (rv >= 1.25 ? 13 : rv >= 1 ? 6 : -4) + (bull ? (tb ? 13 : ts ? -10 : 0) : (ts ? 13 : tb ? -10 : 0)) + (bull ? (rsi >= 52 ? 6 : rsi < 45 ? -5 : 0) : (rsi <= 48 ? 6 : rsi > 55 ? -5 : 0));
      sc += disp >= 1 ? 10 : disp >= 0.6 ? 5 : 0; sc += (bull && l[i] > h[i - 2]) || (!bull && h[i] < l[i - 2]) ? 8 : 0; sc = Math.max(1, Math.min(99, sc));
      if (!(ext || sc >= 60)) continue;
      const hg = Math.max(top - bot, 1e-9); if (act[bull].some((a) => Math.max(0, Math.min(top, a.top) - Math.max(bot, a.bot)) / Math.max(hg, a.top - a.bot) >= 0.75)) continue;
      act[bull].push({ bull, top, bot, sc, birth: i, t: B[i - org].t, tf: tfMin, taken: false }); if (act[bull].length > 12) act[bull].shift();
    }
    for (const bull of [true, false]) act[bull] = act[bull].filter((a) => { const inv = bull ? c[i] < a.bot : c[i] > a.top;
      if (i > a.birth && !a.taken && !inv && l[i] <= a.top && h[i] >= a.bot) a.taken = true; return !inv; });
  }
  return [...act.true, ...act.false].filter((a) => a.sc >= 70);
}
function obsCercanos(px) {
  const now = Date.now(), B = closedBars(), key = S.tk + '|' + (B.length ? B[B.length - 1].t : 0);
  if (!S.obc || S.obc.key !== key) { let L = [];
    for (const tf of [3, 5]) L = L.concat(obsIndicador(agg(B, tf).filter((b) => b.t + tf * 60000 <= now), tf));
    const U = []; for (const a of L.sort((x, y) => y.tf - x.tf || y.sc - x.sc)) { const d = U.find((u) => u.bull === a.bull && Math.max(0, Math.min(a.top, u.top) - Math.max(a.bot, u.bot)) / Math.max(a.top - a.bot, u.top - u.bot, 1e-9) >= 0.6); if (d) { if (!d.tfs.includes(a.tf)) d.tfs.push(a.tf); } else U.push({ ...a, tfs: [a.tf] }); }
    S.obc = { key, L: U }; }
  if (px == null) return [];
  const L = S.obc.L, dentro = L.filter((a) => a.bot <= px && a.top >= px), arriba = L.filter((a) => a.bot > px).sort((a, b) => a.bot - b.bot).slice(0, 2), abajo = L.filter((a) => a.top < px).sort((a, b) => b.top - a.top).slice(0, 2);
  return [...dentro, ...arriba, ...abajo];
}
"""

CAMBIOS = [
    ("['vp', 'Perfil de volumen', 1],", "['vp', 'Perfil de volumen', 1], ['ob', 'Order blocks 3m/5m (score ≥ 70)', 1],"),
    ("if (i === 4) sec('SOBRE EL PRECIO'); if (i === 9) sec('PANELES ABAJO');", "if (i === 5) sec('SOBRE EL PRECIO'); if (i === 10) sec('PANELES ABAJO');"),
    ("const ob = orderBlock(B1); if (ob && S.tf === 1 && inY(ob.lo) && inY(ob.hi)) s.append('rect')",
     "const ob = orderBlock(B1); if (ob && S.tf === 1 && !IND.ob && inY(ob.lo) && inY(ob.hi)) s.append('rect')"),
    ("// ---------- gráfico ----------\nfunction draw() {", JS + "\n// ---------- gráfico ----------\nfunction draw() {"),
    ("  if (IND.vp) { // perfil de volumen",
     "  if (IND.ob && !hi1) { // order blocks suaves: franja tenue y etiqueta chica a la derecha\n"
     "    let cercanos = []; try { cercanos = obsCercanos(S.last.p); } catch (e) { cercanos = []; }\n"
     "    const dom = new Set(x.domain());\n"
     "    for (const a of cercanos) { const t1 = Math.max(lo - pad, a.bot), t2 = Math.min(hi + pad, a.top); if (t2 <= t1) continue;\n"
     "      const kb = Math.floor(a.t / ms) * ms, x0 = dom.has(kb) ? x(kb) : m.l, col = a.bull ? '#3fe08f' : '#ff5f7e', op = a.taken ? 0.035 : 0.07;\n"
     "      s.append('rect').attr('x', x0).attr('width', Math.max(4, xa - x0)).attr('y', y(t2)).attr('height', Math.max(2, y(t1) - y(t2))).attr('fill', col).attr('fill-opacity', op).attr('stroke', col).attr('stroke-opacity', a.taken ? 0.18 : 0.35).attr('stroke-width', 0.8).attr('stroke-dasharray', '2 3');\n"
     "      s.append('text').attr('x', xa - 4).attr('y', y(t2) + 9).attr('text-anchor', 'end').attr('font-size', 9.5).attr('font-family', 'var(--display)').attr('fill', col).attr('fill-opacity', a.taken ? 0.5 : 0.85)\n"
     "        .text('OB ' + a.tfs.sort((p, q) => p - q).map((t) => t + 'm').join('+') + (a.bull ? ' ↑ ' : ' ↓ ') + Math.round(a.sc) + (a.taken ? ' · tomado' : '')); }\n"
     "  }\n"
     "  if (IND.vp) { // perfil de volumen"),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: ob-grafico v1 ya está aplicado")
        return 0
    for ref, nuevo in CAMBIOS:
        n = t.count(ref)
        if n != 1:
            print(f"ABORTO: la referencia aparece {n} veces: {ref[:90]!r}")
            return 1
        t = t.replace(ref, nuevo)
    RUTA.write_text(t, encoding="utf-8")
    print("ob-grafico v1 aplicado en", RUTA)
    return 0


if __name__ == "__main__":
    sys.exit(main())
