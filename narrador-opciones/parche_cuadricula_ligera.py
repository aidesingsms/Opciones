#!/usr/bin/env python3
"""cuadricula-ligera v1 — los gráficos de las cuadrículas consumen mucho menos del límite de Webull (250/min compartido
con el motor, Gatillos y el Narrador):
  - sin 1h, 4h ni 1d en la cuadrícula (solo 1m, 3m, 5m y 15m)
  - sin GEX propio (usa los muros del servicio 'cadena', que no gasta consultas), sin cinta, sin velas de 1h/diarias
    y sin IV de IBKR
  - precio y velas cada 20 s en vez de cada 12 s
Uso: python3 parche_cuadricula_ligera.py [ruta index.html]   (idempotente)
"""
import sys
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "cuadricula-ligera v1"

CAMBIOS = [
    ("body.solo .tabs button{min-height:26px;padding:1px 6px;font-size:12px}",
     "body.solo .tabs button{min-height:26px;padding:1px 6px;font-size:12px}\n"
     "/* cuadricula-ligera v1 */ body.solo #tfs button[data-tf=\"60\"],body.solo #tfs button[data-tf=\"240\"],body.solo #tfs button[data-tf=\"1440\"]{display:none}"),
    ("if ([1, 3, 5, 15, 60, 240, 1440].includes(tf)) S.tf = tf; }", "if ([1, 3, 5, 15].includes(tf)) S.tf = tf; }"),
    ("if (SOLO) ms = Math.max(ms * 6, 12000);", "if (SOLO) ms = Math.max(ms * 6, 20000);"),
    ("  loop(async () => { if (S.gexAt && Date.now() - S.gexAt < 300000) return; await loadGex(tk, g); render(); }, 30000, g);",
     "  if (!SOLO) loop(async () => { if (S.gexAt && Date.now() - S.gexAt < 300000) return; await loadGex(tk, g); render(); }, 30000, g);"),
    ("  loop(async () => { if (!rthNow(Date.now())) return; const a = listOf(await call(WB, 'get_stock_tick'",
     "  if (!SOLO) loop(async () => { if (!rthNow(Date.now())) return; const a = listOf(await call(WB, 'get_stock_tick'"),
    ("  loop(async () => { if (S.hbAt && Date.now() - S.hbAt < 110000) return;",
     "  if (!SOLO) loop(async () => { if (S.hbAt && Date.now() - S.hbAt < 110000) return;"),
    ("  loop(async () => { await cargarIvp(tk); render(); }, 300000, g);",
     "  if (!SOLO) loop(async () => { await cargarIvp(tk); render(); }, 300000, g);"),
    # sin GEX propio: muros del servicio 'cadena' (vienen en el contexto, sin gastar consultas de Webull)
    ("function levels() {\n  const G = S.gex, px = S.last.p; if (!G || !px) return {};",
     "function levels() {\n  const G = S.gex, px = S.last.p;\n"
     "  if (!G && SOLO && S.ctx && S.ctx.gex) { const c = S.ctx.gex; return { call: c.call_wall, put: c.put_wall, iman: null, flip: c.zero_gamma, total: null }; }\n"
     "  if (!G || !px) return {};"),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: cuadricula-ligera v1 ya está aplicado")
        return 0
    for ref, nuevo in CAMBIOS:
        n = t.count(ref)
        if n != 1:
            print(f"ABORTO: la referencia aparece {n} veces: {ref[:90]!r}")
            return 1
        t = t.replace(ref, nuevo)
    RUTA.write_text(t, encoding="utf-8")
    print("cuadricula-ligera v1 aplicado en", RUTA)
    return 0


if __name__ == "__main__":
    sys.exit(main())
