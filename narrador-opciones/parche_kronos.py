#!/usr/bin/env python3
"""kronos-grafico v1 — dibuja en el gráfico del Narrador (y en CallPut Academy) la trayectoria diaria de Kronos
(SPY y QQQ, calculada a las 8:30 ET): media proyectada, banda P10–P90 y rango min–max, con espacio a la derecha
para la parte del día que todavía no ocurre. Botón "Kronos" para mostrar u ocultar. Solo dibuja: no cambia la guía.

Uso: python3 parche_kronos.py [ruta index.html]   (idempotente: si ya está el marcador no cambia nada)
"""
import sys
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "kronos-grafico v1"

JS = r"""
// ---------- kronos-grafico v1: trayectoria diaria de Kronos (8:30 ET) para SPY y QQQ ----------
function etAEpoch(s) { // 'YYYY-MM-DD HH:MM' en hora de Nueva York -> ms
  const [d, hm] = s.split(' '), [h, mi] = hm.split(':').map(Number), g = Date.parse(d + 'T' + hm + ':00Z');
  let dif = etMin(g) - (h * 60 + mi); if (dif > 720) dif -= 1440; if (dif < -720) dif += 1440; return g - dif * 60000;
}
async function cargarKronos(tk, g) {
  try { const r = await fetch(API + 'kronos?tk=' + encodeURIComponent(tk), { cache: 'no-store' }); const d = r.ok ? await r.json() : null;
    if (g === gen) S.kron = d && d.t && d.media ? { tk, d, pts: d.t.map((t, i) => ({ t: etAEpoch(t), m: d.media[i], a: d.p10[i], b: d.p90[i], lo: d.min[i], hi: d.max[i] })) } : null;
  } catch (e) { if (g === gen) S.kron = null; }
}
function kronosHoy(dia) { const K = S.kron; if (!K || K.tk !== S.tk || S.kronOff) return null; const p = K.pts.filter((x) => etDay(x.t) === dia); return p.length ? { d: K.d, pts: p } : null; }
"""

CAMBIOS = [
    ('<button id="zoom" aria-pressed="false">Últimas 3</button>',
     '<button id="zoom" aria-pressed="false">Últimas 3</button><button id="kron" aria-pressed="true" title="Trayectoria proyectada por Kronos (8:30 ET, solo SPY y QQQ). Experimental.">Kronos</button>'),
    ("$('zoom').addEventListener('click'",
     "try { S.kronOff = localStorage.getItem('no-kron') === '0'; } catch (e) {}\n"
     "$('kron').setAttribute('aria-pressed', String(!S.kronOff));\n"
     "$('kron').addEventListener('click', () => { S.kronOff = !S.kronOff; $('kron').setAttribute('aria-pressed', String(!S.kronOff)); try { localStorage.setItem('no-kron', S.kronOff ? '0' : '1'); } catch (e) {} render(); });\n"
     "$('zoom').addEventListener('click'"),
    ("  loop(async () => { await cargarCtx(tk, g); render(); }, 60000, g);",
     "  loop(async () => { await cargarCtx(tk, g); render(); }, 60000, g);\n"
     "  if (tk === 'SPY' || tk === 'QQQ') loop(async () => { await cargarKronos(tk, g); render(); }, 600000, g); else S.kron = null;"),
    ("// ---------- gráfico ----------\nfunction draw() {", JS + "\n// ---------- gráfico ----------\nfunction draw() {"),
    # rango de precio: incluye la media proyectada si está cerca
    ("  let pad = (hi - lo) * 0.08 || 0.1; if (S.view.yd)",
     "  const KR = !hi1 && S.tf <= 15 ? kronosHoy(etDay(lb.t)) : null;\n"
     "  if (KR) for (const p of KR.pts) if (Math.abs(p.m - lb.c) <= sp * 2) { lo = Math.min(lo, p.m); hi = Math.max(hi, p.m); }\n"
     "  let pad = (hi - lo) * 0.08 || 0.1; if (S.view.yd)"),
    # eje de tiempo: espacio a la derecha para la parte del día que falta
    ("const x = d3.scaleBand(bars.map((b) => b.t), [m.l, xr]).padding(S.zoom ? 0.55 : 0.28), cx = (b) => x(b.t) + x.bandwidth() / 2;",
     "const extra = []; if (KR && !S.view.off && !S.zoom) { const fin = KR.pts[KR.pts.length - 1].t, lim = Math.max(4, Math.round(bars.length * 0.8)); for (let t = lb.t + ms; t <= fin && extra.length < lim; t += ms) extra.push(t); }\n"
     "  const x = d3.scaleBand(bars.map((b) => b.t).concat(extra), [m.l, xr]).padding(S.zoom ? 0.55 : 0.28), cx = (b) => x(b.t) + x.bandwidth() / 2;"),
    # dibujo de la trayectoria (antes de las velas)
    ("  const vmax = d3.max(bars, (b) => b.v) || 1, vh",
     "  if (KR) { // trayectoria de Kronos: banda min–max, banda P10–P90 y media\n"
     "    const dom = new Set(x.domain()), por = new Map(); for (const p of KR.pts) { const k = Math.floor(p.t / ms) * ms; if (dom.has(k)) por.set(k, p); }\n"
     "    const P = [...por.entries()].sort((a, b) => a[0] - b[0]).map(([k, p]) => ({ ...p, x: x(k) + x.bandwidth() / 2 })), cl = (v) => y(Math.max(lo - pad, Math.min(hi + pad, v)));\n"
     "    if (P.length > 1) {\n"
     "      s.append('path').attr('d', d3.area().x((p) => p.x).y0((p) => cl(p.lo)).y1((p) => cl(p.hi))(P)).attr('fill', '#b58cff').attr('fill-opacity', 0.05);\n"
     "      s.append('path').attr('d', d3.area().x((p) => p.x).y0((p) => cl(p.a)).y1((p) => cl(p.b))(P)).attr('fill', '#b58cff').attr('fill-opacity', 0.13);\n"
     "      s.append('path').attr('d', d3.line().x((p) => p.x).y((p) => cl(p.m))(P)).attr('fill', 'none').attr('stroke', '#c9a8ff').attr('stroke-width', 1.7).attr('stroke-dasharray', '5 3');\n"
     "      const u = P[P.length - 1], d = KR.d, tx = 'Kronos ' + (d.calculado || '').slice(11) + ' · media ' + f2(u.m) + ' · ' + Math.round((d.arriba || 0) * 100) + '% arriba (experimental)';\n"
     "      s.append('text').attr('x', Math.min(u.x, xr - 4)).attr('y', Math.max(m.t + 24, cl(u.m) - 7)).attr('text-anchor', 'end').attr('font-size', 10.5).attr('font-family', 'var(--display)').attr('fill', '#c9a8ff').text(tx);\n"
     "      if (extra.length) { const xa0 = x(extra[0]) - (x.step() - x.bandwidth()) / 2; s.append('line').attr('x1', xa0).attr('x2', xa0).attr('y1', m.t).attr('y2', H - m.b).attr('stroke', '#c9a8ff').attr('stroke-dasharray', '2 4').attr('stroke-opacity', 0.6);\n"
     "        s.append('text').attr('x', xa0 + 4).attr('y', H - m.b - 6).attr('font-size', 10).attr('font-family', 'var(--display)').attr('fill', '#c9a8ff').text('proyección'); }\n"
     "    }\n"
     "  }\n"
     "  const vmax = d3.max(bars, (b) => b.v) || 1, vh"),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: kronos-grafico v1 ya está aplicado")
        return 0
    for ref, nuevo in CAMBIOS:
        n = t.count(ref)
        if n != 1:
            print(f"ABORTO: la referencia aparece {n} veces: {ref[:80]!r}")
            return 1
        t = t.replace(ref, nuevo)
    RUTA.write_text(t, encoding="utf-8")
    print("kronos-grafico v1 aplicado en", RUTA)
    return 0


if __name__ == "__main__":
    sys.exit(main())
