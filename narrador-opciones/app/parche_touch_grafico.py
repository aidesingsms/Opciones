#!/usr/bin/env python3
"""touch-grafico v1 — el gráfico del Narrador (panel y CallPut Academy) se mueve también con el dedo, como TradingView:
  - 1 dedo o mouse: mueve en el tiempo y en el precio (arriba/abajo)
  - sobre la escala de precios: estira o encoge el precio
  - 2 dedos: pellizcar para acercar/alejar · rueda del mouse: igual
  - toque: cruz con el precio · doble toque o doble clic: vuelve a la vista automática
El gráfico toma los gestos (touch-action: none); la página se desplaza tocando fuera del gráfico.
Uso: python3 parche_touch_grafico.py [index.html] (idempotente; respalda antes de escribir)
"""
import shutil
import sys
import time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "touch-grafico v1"
VIEJO_INI = "{ let D = null; const fig = $('fig');\n  fig.addEventListener('pointerdown', (e) => { if (e.pointerType !== 'mouse' || e.button !== 0 || !S.chart) return;"
VIEJO_FIN = "  fig.addEventListener('dblclick', () => { S.view = { n: null, off: 0, yd: null }; render(); }); }\n"
NUEVO = r"""{ // touch-grafico v1: mouse y dedo · mover en tiempo y precio · escala: estirar · 2 dedos: zoom · toque: cruz · doble toque: vista automática
  let D = null, pinch = null, tap = 0; const fig = $('fig'), P = new Map();
  const reset = () => { S.view = { n: null, off: 0, yd: null }; render(); };
  fig.addEventListener('pointerdown', (e) => { if (!S.chart || (e.pointerType === 'mouse' && e.button !== 0)) return;
    P.set(e.pointerId, { x: e.clientX, y: e.clientY }); try { fig.setPointerCapture(e.pointerId); } catch (x) { /* sin captura */ }
    if (P.size === 1) { const r = fig.getBoundingClientRect();
      D = { x: e.clientX, y: e.clientY, off: S.view.off || 0, n: S.view.n || S.view.vis, dom: (S.view.yd || S.chart.y.domain()).slice(), eje: e.clientX - r.left > S.chart.xa, movY: !!S.view.yd, movio: false, tipo: e.pointerType };
      fig.classList.add('drag'); }
    else if (P.size === 2) { const [a, b] = [...P.values()]; pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, n: S.view.n || S.view.vis || 30 }; D = null; }
    e.preventDefault(); });
  fig.addEventListener('pointermove', (e) => { if (e.pointerType !== 'mouse') return; S.mouse = { clientX: e.clientX, clientY: e.clientY }; if (!D) cruz(S.mouse); });
  fig.addEventListener('pointerleave', (e) => { if (e.pointerType === 'mouse' && !D) { S.mouse = null; cruz(null); } });
  window.addEventListener('pointermove', (e) => { if (!P.has(e.pointerId) || !S.chart) return; P.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pinch && P.size >= 2) { const [a, b] = [...P.values()], d = Math.hypot(a.x - b.x, a.y - b.y) || 1; S.view.n = Math.max(3, Math.min(S.view.len || 999, pinch.n * pinch.d / d)); render(); return; }
    if (!D) return;
    const dx = e.clientX - D.x, dy = e.clientY - D.y; if (!D.movio && Math.hypot(dx, dy) < 6) return; D.movio = true;
    const span = D.dom[1] - D.dom[0], ppx = span / Math.max(1, S.chart.bot - S.chart.top);
    if (D.eje) { const f = Math.exp(dy * 0.006), mid = (D.dom[0] + D.dom[1]) / 2; S.view.yd = [mid - (span * f) / 2, mid + (span * f) / 2]; }
    else { S.view.off = Math.max(-Math.floor((S.view.n || S.view.vis || 30) * 0.8), D.off + Math.round(dx / Math.max(2, S.chart.step))); if (!S.view.n) S.view.n = D.n;
      if (D.movY || Math.abs(dy) > 6) { D.movY = true; S.view.yd = [D.dom[0] + dy * ppx, D.dom[1] + dy * ppx]; } }
    if (D.tipo !== 'mouse') { S.mouse = null; cruz(null); }
    render(); });
  const soltar = (e) => { if (!P.has(e.pointerId)) return; P.delete(e.pointerId);
    if (D && !D.movio && D.tipo !== 'mouse') { const t = Date.now();
      if (t - tap < 320) { tap = 0; S.mouse = null; cruz(null); reset(); }
      else { tap = t; S.mouse = S.mouse ? null : { clientX: e.clientX, clientY: e.clientY }; cruz(S.mouse); } }
    if (P.size < 2) pinch = null;
    if (!P.size) { D = null; fig.classList.remove('drag'); } };
  window.addEventListener('pointerup', soltar); window.addEventListener('pointercancel', soltar);
  fig.addEventListener('dblclick', reset); }
"""
CSS_VIEJO = "#fig{touch-action:pan-y;cursor:grab}"
CSS_NUEVO = "#fig{touch-action:none;cursor:grab}/* touch-grafico v1: el gráfico toma los gestos del dedo */"


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: touch-grafico v1 ya está aplicado")
        return 0
    if t.count(VIEJO_INI) != 1 or t.count(CSS_VIEJO) != 1:
        print("ABORTO: no encuentro el bloque de gestos o el CSS del gráfico (una sola vez cada uno)")
        return 1
    i = t.index(VIEJO_INI)
    j = t.index(VIEJO_FIN, i) + len(VIEJO_FIN)
    t = t[:i] + NUEVO + t[j:]
    t = t.replace(CSS_VIEJO, CSS_NUEVO)
    resp = RUTA.with_name(RUTA.name + ".bak-touch-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp)
    RUTA.write_text(t, encoding="utf-8")
    print("touch-grafico v1 aplicado · respaldo:", resp.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
