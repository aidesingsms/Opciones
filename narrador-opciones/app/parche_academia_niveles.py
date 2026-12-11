#!/usr/bin/env python3
"""academia-niveles v1 — solo en la página de CallPut Academy (tshim.js pone window.ACADEMIA = true):
  - quita del gráfico las líneas de apertura de 15m, 1h y 4h
  - soporte y resistencia calculados con velas de 15 min (antes 1 min), también en la fila de niveles
  - agrega la apertura del mercado (9:30) y el máximo y mínimo del día anterior
El Narrador del panel no cambia. Uso: python3 parche_academia_niveles.py [index.html] (idempotente; respalda antes de escribir)
"""
import shutil, sys, time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "academia-niveles v1"
HELPERS = r"""// ---------- academia-niveles v1: en CallPut Academy, S/R de 15m, apertura 9:30 y máx./mín. de ayer ----------
const ACAD = !!window.ACADEMIA;
function pivots15() { const now = Date.now(); return pivots(agg(S.bars, 15).filter((b) => b.t + 900000 <= now)); }
function diaRef() {
  const hoy = etDay(Date.now()), rth = (b) => etMin(b.t) >= 570 && etMin(b.t) < 960;
  const ab = S.bars.find((b) => etDay(b.t) === hoy && rth(b)), prev = S.bars.filter((b) => etDay(b.t) < hoy && rth(b));
  const pd = prev.length ? etDay(prev[prev.length - 1].t) : null, P = pd ? prev.filter((b) => etDay(b.t) === pd) : [];
  let pdh = null, pdl = null;
  if (P.length >= 300) { pdh = d3.max(P, (b) => b.h); pdl = d3.min(P, (b) => b.l); }
  else { const d = (S.db || []).filter((b) => etDay(b.t + 43200000) < hoy).pop(); if (d) { pdh = d.h; pdl = d.l; } } // diaria: +12 h evita el corte de medianoche UTC
  return { o930: ab ? ab.o : null, pdh, pdl };
}
function nivelesAcad(LV) {
  const p15 = pivots15(), R = diaRef(), ok = (v) => v != null && isFinite(v);
  for (let i = LV.length - 1; i >= 0; i--) { const k = LV[i][0];
    if (k === 't15' || k === 't60' || k === 't240') LV.splice(i, 1);
    else if (k === 'r') { if (ok(p15.r)) LV[i] = ['r', '15m R', p15.r, '#c98ba0', '4 4']; else LV.splice(i, 1); }
    else if (k === 's') { if (ok(p15.s)) LV[i] = ['s', '15m S', p15.s, '#8fbfa7', '4 4']; else LV.splice(i, 1); } }
  for (const l of [['o930', 'APERTURA 9:30', R.o930, '#e6edf7', '8 3'], ['pdh', 'MÁX AYER', R.pdh, '#ff9f5a', '10 4'], ['pdl', 'MÍN AYER', R.pdl, '#7fa8ff', '10 4']]) if (ok(l[2])) LV.push(l);
}
function orderBlock(B) {"""

CAMBIOS = [
    ("function orderBlock(B) {", HELPERS),
    ("&& !(hi1 && (l[0] === 'r' || l[0] === 's')));\n",
     "&& !(hi1 && (l[0] === 'r' || l[0] === 's')));\n  if (ACAD) nivelesAcad(LV); // academia-niveles v1\n"),
    ("  $('sup').textContent = '$' + f2(pv.s); $('res').textContent = '$' + f2(pv.r);",
     "  const pvF = ACAD ? pivots15() : pv; $('sup').textContent = pvF.s != null ? '$' + f2(pvF.s) : '—'; $('res').textContent = pvF.r != null ? '$' + f2(pvF.r) : '—'; // academia-niveles v1"),
    ('<div class="lvrow"><div>Soporte 1m <b class="up" id="sup">—</b></div><div>Resist. 1m <b class="down" id="res">—</b></div>',
     '<div class="lvrow"><div><span class="lvtf">Soporte 1m</span> <b class="up" id="sup">—</b></div><div><span class="lvtf">Resist. 1m</span> <b class="down" id="res">—</b></div>'),
]
FIN = "if (window.ACADEMIA) document.querySelectorAll('.lvtf').forEach((e) => { e.textContent = e.textContent.replace('1m', '15m'); }); // academia-niveles v1\n"


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: academia-niveles v1 ya está aplicado"); return 0
    for ref, nuevo in CAMBIOS:
        n = t.count(ref)
        if n != 1:
            print(f"ABORTO: la referencia aparece {n} veces: {ref[:80]!r}"); return 1
        t = t.replace(ref, nuevo)
    i = t.rfind("</script>")
    t = t[:i] + FIN + t[i:]
    resp = RUTA.with_name(RUTA.name + ".bak-academia-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp); RUTA.write_text(t, encoding="utf-8")
    print("academia-niveles v1 aplicado · respaldo:", resp.name); return 0


if __name__ == "__main__":
    sys.exit(main())
