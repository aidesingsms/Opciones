#!/usr/bin/env python3
"""academia-5m v1 — (CallPut Academy) soporte y resistencia de 5 min, igual que los de 15 min:
  - líneas "5m R" / "5m S" en el gráfico (velas de 1 a 15 min), con los pivotes de las velas de 5 min cerradas
  - avisos al CERRAR una vela de 5 min por encima de la resistencia o por debajo del soporte de 5 min, en los 16 tickers
Requiere academia-niveles v1 y avisos-15m v1. Uso: python3 parche_academia_5m.py [index.html] (idempotente; respalda)
"""
import shutil, sys, time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "academia-5m v1"
CAMBIOS = [
    # gráfico: líneas de 5 min
    ("function pivots15() { const now = Date.now(); return pivots(agg(S.bars, 15).filter((b) => b.t + 900000 <= now)); }",
     "function pivots15() { const now = Date.now(); return pivots(agg(S.bars, 15).filter((b) => b.t + 900000 <= now)); }\n"
     "function pivots5() { const now = Date.now(); return pivots(agg(S.bars, 5).filter((b) => b.t + 300000 <= now)); } // academia-5m v1"),
    ("  for (const l of [['o930', 'APERTURA 9:30', R.o930, '#e6edf7', '8 3'],",
     "  if (S.tf <= 15) { const p5 = pivots5(); if (ok(p5.r)) LV.push(['r5', '5m R', p5.r, '#e0a3b5', '2 3']); if (ok(p5.s)) LV.push(['s5', '5m S', p5.s, '#a3d9bd', '2 3']); } // academia-5m v1\n"
     "  for (const l of [['o930', 'APERTURA 9:30', R.o930, '#e6edf7', '8 3'],"),
    # avisos: la función de 15 min pasa a servir para 5 y 15
    ("async function vigilarSR15() {\n  if (!ACAD || !rthNow(Date.now())) return;\n  const now = Date.now(), fin = Math.floor(now / 900000) * 900000;   // cierre de la última vela de 15 min",
     "async function vigilarSR15(tf = 15) { // academia-5m v1: tf = 5 o 15\n  if (!ACAD || !rthNow(Date.now())) return;\n  const ms = tf * 60000, now = Date.now(), fin = Math.floor(now / ms) * ms;   // cierre de la última vela de tf min"),
    ("    if (AV.sr[tk] === fin) continue;", "    if (AV.sr[tf + tk] === fin) continue;"),
    ("timespan: 'M15', count: 120, trading_sessions: 'RTH' }), tk)", "timespan: 'M' + tf, count: 120, trading_sessions: 'RTH' }), tk)"),
    ("    const C = B.filter((b) => b.t + 900000 <= now), L = C[C.length - 1];\n    if (!L || L.t !== fin - 900000) continue;",
     "    const C = B.filter((b) => b.t + ms <= now), L = C[C.length - 1];\n    if (!L || L.t !== fin - ms) continue;"),
    ("    AV.sr[tk] = fin;", "    AV.sr[tf + tk] = fin;"),
    ("      avisar('🔺 ROMPE RESISTENCIA 15m · ' + tk, tk + ' cerró la vela de 15 minutos de las ' + hh + ' en ' + f2(L.c) + ', por encima de la resistencia de 15 minutos ' + f2(pv.r) + '.",
     "      avisar('🔺 ROMPE RESISTENCIA ' + tf + 'm · ' + tk, tk + ' cerró la vela de ' + tf + ' minutos de las ' + hh + ' en ' + f2(L.c) + ', por encima de la resistencia de ' + tf + ' minutos ' + f2(pv.r) + '."),
    ("'sr15' + tk + fin, tk, 'u', L.c);", "'sr' + tf + tk + fin, tk, 'u', L.c);"),
    ("      avisar('🔻 ROMPE SOPORTE 15m · ' + tk, tk + ' cerró la vela de 15 minutos de las ' + hh + ' en ' + f2(L.c) + ', por debajo del soporte de 15 minutos ' + f2(pv.s) + '.",
     "      avisar('🔻 ROMPE SOPORTE ' + tf + 'm · ' + tk, tk + ' cerró la vela de ' + tf + ' minutos de las ' + hh + ' en ' + f2(L.c) + ', por debajo del soporte de ' + tf + ' minutos ' + f2(pv.s) + '."),
    ("'sr15' + tk + fin, tk, 'd', L.c);", "'sr' + tf + tk + fin, tk, 'd', L.c);"),
    ("setInterval(seguro(vigilarSR15), 20000);",
     "setInterval(seguro(() => vigilarSR15(15)), 20000); setInterval(seguro(() => vigilarSR15(5)), 20000);"),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: academia-5m v1 ya está aplicado"); return 0
    for ref, nuevo in CAMBIOS:
        n = t.count(ref)
        if n != 1:
            print(f"ABORTO: la referencia aparece {n} veces: {ref[:90]!r}"); return 1
        t = t.replace(ref, nuevo)
    resp = RUTA.with_name(RUTA.name + ".bak-academia5m-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp); RUTA.write_text(t, encoding="utf-8")
    print("academia-5m v1 aplicado · respaldo:", resp.name); return 0


if __name__ == "__main__":
    sys.exit(main())
