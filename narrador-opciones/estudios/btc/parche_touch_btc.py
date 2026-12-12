#!/usr/bin/env python3
"""touch-btc v1 — el gráfico del Narrador BTC (/oficina/narrador/, aidesing.html en el servidor del Narrador) se mueve como
el de CallPut Academy, con mouse y con el dedo:
  - 1 dedo o mouse: mueve en el tiempo y en el precio (arriba/abajo); puede dejar espacio vacío a la derecha
  - sobre la escala de precios: estira o encoge el precio
  - 2 dedos o rueda: acercar/alejar · toque: cruz con el precio · doble toque, doble clic o ↺: vista automática
Solo cambia la página (se sirve fresca del disco: no hay que reiniciar pm-sombra). No toca la señal ni el bot.
Uso: python3 parche_touch_btc.py [ruta aidesing.html] (idempotente; respalda antes de escribir)
"""
import shutil
import sys
import time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/polymarket/aidesing.html")
MARCA = "touch-btc v1"
CAMBIOS = [
    (".fig{position:relative;margin-top:2px;touch-action:pan-y;cursor:crosshair;",
     ".fig{position:relative;margin-top:2px;touch-action:none;cursor:crosshair;"),
    ("  V.off = S.zoom ? 0 : Math.max(0, Math.min(all.length - n, Math.round(V.off || 0)));\n"
     "  const fin = all.length - V.off, bars = all.slice(Math.max(0, fin - n), fin),",
     "  V.off = S.zoom ? 0 : Math.max(-Math.floor(n * 0.8), Math.min(all.length - n, Math.round(V.off || 0))); // touch-btc v1: espacio vacío a la derecha\n"
     "  const vac = Math.max(0, -V.off), fin = all.length - Math.max(0, V.off), bars = all.slice(Math.max(0, fin - (n - vac)), fin),"),
    ("  for (const l of LV) if (!V.off && (", "  for (const l of LV) if (V.off <= 0 && !V.yd && ("),
    ("const pad = (hi - lo) * 0.08 || 0.1, Y0 = lo - pad, Y1 = hi + pad,",
     "const pad = (hi - lo) * 0.08 || 0.1, Y0 = V.yd ? V.yd[0] : lo - pad, Y1 = V.yd ? V.yd[1] : hi + pad,"),
    ("step = (xr - m.l) / Math.max(1, bars.length)", "step = (xr - m.l) / Math.max(1, bars.length + vac)"),
    ("  svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.replaceChildren();",
     "  svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.replaceChildren();\n  S.chart = { Y0, Y1, top: m.t, bot: H - m.b, xa, step }; // touch-btc v1"),
    ("  if (V.n || V.off) sv(svg, 'text',", "  if (V.n || V.off || V.yd) sv(svg, 'text',"),
    ("  const st = Math.max(1, Math.ceil(bars.length / Math.max(2, Math.floor((xr - m.l) / 58))));",
     "  const st = Math.max(1, Math.ceil((bars.length + vac) / Math.max(2, Math.floor((xr - m.l) / 58))));"),
    ("(V.off ? ' · ' + V.off + ' atrás' : '')", "(V.off > 0 ? ' · ' + V.off + ' atrás' : V.off < 0 ? ' · espacio a la derecha' : '')"),
]
GESTOS_INI = "{ // rueda: acercar/alejar · arrastrar: moverse en el tiempo · dos dedos: zoom"
GESTOS_FIN = "  $('zres').addEventListener('click', () => { S.view = { n: null, off: 0 }; S.cross = null; render(); });\n}\n"
GESTOS = r"""{ // touch-btc v1: 1 dedo o mouse: mover en tiempo y precio · escala: estirar · 2 dedos o rueda: zoom · toque: cruz · doble toque/clic o ↺: vista automática
  const fig = $('fig'), P = new Map(); let D = null, pinch = null, tap = 0;
  const toSvg = (e) => { const sg = $('svg'), r = sg.getBoundingClientRect(), vb = sg.viewBox.baseVal; return { x: (e.clientX - r.left) * vb.width / r.width, y: (e.clientY - r.top) * vb.height / r.height }; };
  const escala = () => { const sg = $('svg'), r = sg.getBoundingClientRect(); return sg.viewBox.baseVal.width / Math.max(1, r.width); };
  const zoomBy = (f) => { const cur = S.view.n || S.view.vis || 30; S.view.n = Math.max(5, Math.min(S.view.len || 999, cur * f)); render(); };
  const reset = () => { S.view = { n: null, off: 0, yd: null }; S.cross = null; render(); };
  fig.addEventListener('wheel', (e) => { e.preventDefault(); zoomBy(e.deltaY > 0 ? 1.18 : 1 / 1.18); }, { passive: false });
  fig.addEventListener('pointerdown', (e) => { if (!S.chart || (e.pointerType === 'mouse' && e.button !== 0)) return;
    P.set(e.pointerId, { x: e.clientX, y: e.clientY }); try { fig.setPointerCapture(e.pointerId); } catch (x) { /* sin captura */ }
    if (P.size === 1) { const k = escala(), r = $('svg').getBoundingClientRect();
      D = { x: e.clientX, y: e.clientY, k, off: S.view.off || 0, n: S.view.n || S.view.vis, dom: S.view.yd ? S.view.yd.slice() : [S.chart.Y0, S.chart.Y1],
            eje: (e.clientX - r.left) * k > S.chart.xa, movY: !!S.view.yd, movio: false, tipo: e.pointerType };
      if (e.pointerType === 'mouse') fig.classList.add('drag'); }
    else if (P.size === 2) { const [a, b] = [...P.values()]; pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, n: S.view.n || S.view.vis || 30 }; D = null; }
    e.preventDefault(); });
  window.addEventListener('pointermove', (e) => {
    if (!P.has(e.pointerId)) { if (e.pointerType === 'mouse' && fig.contains(e.target)) { S.cross = toSvg(e); render(); } return; }
    P.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pinch && P.size >= 2) { const [a, b] = [...P.values()], d = Math.hypot(a.x - b.x, a.y - b.y) || 1; S.view.n = Math.max(5, Math.min(S.view.len || 999, pinch.n * pinch.d / d)); S.cross = null; render(); return; }
    if (!D || !S.chart) return;
    const dx = (e.clientX - D.x) * D.k, dy = (e.clientY - D.y) * D.k; if (!D.movio && Math.hypot(dx, dy) < 6) return; D.movio = true;
    const span = D.dom[1] - D.dom[0], ppx = span / Math.max(1, S.chart.bot - S.chart.top);
    if (D.eje) { const f = Math.exp(dy * 0.006), mid = (D.dom[0] + D.dom[1]) / 2; S.view.yd = [mid - (span * f) / 2, mid + (span * f) / 2]; }
    else { S.view.off = Math.max(-Math.floor((S.view.n || S.view.vis || 30) * 0.8), D.off + Math.round(dx / Math.max(2, S.chart.step))); if (!S.view.n) S.view.n = D.n;
      if (D.movY || Math.abs(dy) > 6) { D.movY = true; S.view.yd = [D.dom[0] + dy * ppx, D.dom[1] + dy * ppx]; } }
    S.cross = null; render(); });
  const soltar = (e) => { if (!P.has(e.pointerId)) return; P.delete(e.pointerId);
    if (D && !D.movio && D.tipo !== 'mouse') { const t = Date.now();
      if (t - tap < 320) { tap = 0; reset(); } else { tap = t; S.cross = S.cross ? null : toSvg(e); render(); } }
    if (P.size < 2) pinch = null;
    if (!P.size) { D = null; fig.classList.remove('drag'); } };
  window.addEventListener('pointerup', soltar); window.addEventListener('pointercancel', soltar);
  fig.addEventListener('pointerleave', (e) => { if (e.pointerType === 'mouse' && !P.size) { S.cross = null; render(); } });
  fig.addEventListener('dblclick', reset);
  $('zmin').addEventListener('click', () => zoomBy(1.4)); $('zmas').addEventListener('click', () => zoomBy(1 / 1.4));
  $('zres').addEventListener('click', reset);
}
"""


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: touch-btc v1 ya está aplicado")
        return 0
    for ref, nuevo in CAMBIOS:
        if t.count(ref) != 1:
            print(f"ABORTO: la referencia aparece {t.count(ref)} veces: {ref[:90]!r}")
            return 1
        t = t.replace(ref, nuevo)
    if t.count(GESTOS_INI) != 1:
        print("ABORTO: no encuentro el bloque de gestos")
        return 1
    i = t.index(GESTOS_INI)
    j = t.index(GESTOS_FIN, i) + len(GESTOS_FIN)
    t = t[:i] + GESTOS + t[j:]
    resp = RUTA.with_name(RUTA.name + ".bak-touch-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp)
    RUTA.write_text(t, encoding="utf-8")
    print("touch-btc v1 aplicado · respaldo:", resp.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
