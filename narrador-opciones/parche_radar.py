#!/usr/bin/env python3
"""radar v1 — el Narrador (panel y CallPut Academy) marca en su gráfico las rupturas de 3 min del servicio radar:
⚡ en la vela de la ruptura, ✅ / ⚠ / ❌ en la 2.ª vela y, si se confirmó, líneas de entrada, objetivo (+1.5 ATR) y
stop (−1 ATR) hasta el resultado (🎯 / 🛑 / ⏱). Solo lee /oficina/radar/api/senales (panel) o api/radar (Academy).
Uso: python3 parche_radar.py [ruta index.html]   (idempotente; reemplazo exacto)
"""
import sys
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "radar v1"

JS = r"""// ---------- radar v1: rupturas de 3 min del servicio radar, marcadas en el gráfico ----------
const RADAR = { tk: null, at: 0, s: [], cargando: false };
const radarURL = (tk) => (location.pathname.startsWith('/oficina/') ? '/oficina/radar/api/senales?dias=3&tk=' : API + 'radar?tk=') + encodeURIComponent(tk);
async function radarCargar() {
  if (RADAR.cargando) return; RADAR.cargando = true; const tk = S.tk;
  try {
    const r = await fetch(radarURL(tk), { credentials: 'same-origin', cache: 'no-store' });
    if (r.ok) { const d = await r.json(); if (d && d.tk === tk) { RADAR.tk = tk; RADAR.s = d.senales || []; RADAR.at = Date.now(); render(); } }
  } catch (e) { /* sin radar: el resto del gráfico sigue igual */ }
  RADAR.cargando = false;
}
setInterval(() => { if (RADAR.tk !== S.tk || Date.now() - RADAR.at > 30000) radarCargar(); }, 3000);
function radarCapa(s, bars, cx, y, inY, ms, xr) {
  if (RADAR.tk !== S.tk || !RADAR.s.length || S.tf > 15) return;
  const idx = (seg) => { const t = seg * 1000; return bars.findIndex((b) => b.t <= t && t < b.t + ms); };
  const g = s.append('g').attr('class', 'radar').attr('pointer-events', 'none');
  const lab = (i, yv, txt, col, arriba) => {   // radar-etiquetas v2: pequeña, transparente y pegada a la vela
    const X = cx(bars[i]), Y = y(yv), w = txt.length * 6.1 + 8, h = 15, yy = arriba ? Y - h - 3 : Y + 3, x0 = Math.min(xr - w, Math.max(0, X - w / 2));
    g.append('rect').attr('x', x0).attr('y', yy).attr('width', w).attr('height', h).attr('rx', 3).attr('fill', col).attr('fill-opacity', 0.14).attr('stroke', col).attr('stroke-opacity', 0.7);
    g.append('text').attr('x', x0 + 4).attr('y', yy + 11).attr('font-size', 10.5).attr('font-weight', 700).attr('font-family', 'var(--display)').attr('fill', col).text(txt);
  };
  for (const r of RADAR.s) {
    const d = r.lado === 'CALL' ? 1 : -1, i = idx(r.t_ign + 179);
    const info = (r.tipo || 'SEÑAL') !== 'SEÑAL';   // radar salida v2: avisos informativos en azul
    if (i >= 0) lab(i, d > 0 ? bars[i].h : bars[i].l, r.tipo === 'ESTIRADA' ? 'ⓘ estirada' : (info ? 'ⓘ ' + r.tipo.toLowerCase() + ' ' : '⚡ ') + (+r.volr).toFixed(1) + '×', info ? '#7fa8ff' : '#f2c14e', d > 0);
    const j = r.t_conf ? idx(r.t_conf + 179) : -1;
    if (j >= 0) {
      const c = r.estado === 'CONFIRMADA' ? (d > 0 ? '#3fe08f' : '#ff5f7e') : r.estado === 'DÉBIL' ? '#f2c14e' : '#ff8a8a';
      lab(j, d > 0 ? bars[j].l : bars[j].h, r.estado === 'CONFIRMADA' ? '✅ ' + r.lado : r.estado === 'DÉBIL' ? '⚠ débil' : '❌ falló', c, d < 0);
    }
    if (r.estado !== 'CONFIRMADA' || j < 0) continue;
    let k = r.t_fin ? idx(r.t_fin - 1) : bars.length - 1; if (k < 0) k = bars.length - 1;
    const x0 = cx(bars[j]), x1 = Math.max(x0 + 20, cx(bars[k]));
    for (const [p, c, t] of [[r.px_conf, '#e8f5ef', 'entrada'], [r.stop, '#ff5f7e', 'stop']]) {
      if (p == null || !inY(p)) continue;
      g.append('line').attr('x1', x0).attr('x2', x1).attr('y1', y(p)).attr('y2', y(p)).attr('stroke', c).attr('stroke-width', 1.2).attr('stroke-opacity', 0.6).attr('stroke-dasharray', t === 'entrada' ? null : '6 3');
      g.append('text').attr('x', x1 + 4).attr('y', y(p) + 4).attr('font-size', 9.5).attr('font-family', 'var(--display)').attr('fill', c).attr('fill-opacity', 0.75).text(t + ' ' + p.toFixed(2));
    }
    if (r.resultado && r.t_fin && idx(r.t_fin - 1) >= 0)
      lab(k, r.px_fin, (r.resultado === 'SALIDA' ? '🚪 ' : r.resultado === 'STOP' ? '🛑 ' : r.resultado === 'OBJETIVO' ? '🎯 ' : '⏱ ') + (r.r > 0 ? '+' : '') + r.r.toFixed(2) + 'R', r.r > 0 ? '#3fe08f' : '#ff5f7e', r.r > 0 ? d > 0 : d < 0);
  }
}
"""

ANCLA_FUNC = "function draw() {\n"
ANCLA_CAPA = "  const st = Math.max(1, Math.ceil(bars.length / Math.max(2, Math.floor((xr - m.l) / 58))));\n"
CAPA = "  try { radarCapa(s, bars, cx, y, inY, ms, xr); } catch (e) { /* radar v1: sin capa si falla */ }\n"


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios (ya tiene", MARCA + ")")
        return
    for a in (ANCLA_FUNC, ANCLA_CAPA):
        if t.count(a) != 1:
            sys.exit(f"ABORTO: el texto de referencia aparece {t.count(a)} veces: {a.strip()[:60]}")
    t = t.replace(ANCLA_FUNC, JS + ANCLA_FUNC).replace(ANCLA_CAPA, CAPA + ANCLA_CAPA)
    RUTA.write_text(t, encoding="utf-8")
    print("radar v1 agregado al Narrador")


if __name__ == "__main__":
    main()
