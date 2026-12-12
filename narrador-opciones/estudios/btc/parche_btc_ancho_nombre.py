#!/usr/bin/env python3
"""btc-ancho v1 — en el gráfico BTC (aidesing.html) las velas llegan hasta la escala de precios, como en Academy (antes se
cortaban en el carril de avisos de la derecha); las tarjetas de avisos siguen a la derecha, encima del gráfico.
Además cambia el nombre visible "Aidesing Market" por "Bitcoin Polymarket" (pedido de Orlando, 11-dic-2026).
Solo la página (se sirve fresca: no reinicia pm-sombra). Uso: python3 parche_btc_ancho_nombre.py [aidesing.html]
"""
import shutil
import sys
import time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/polymarket/aidesing.html")
MARCA = "btc-ancho v1"
CAMBIOS = [
    ("(pr - m.l) * 0.27)), xr = pr - lane;", "(pr - m.l) * 0.27)), xr = pr - 10, xl = pr - lane; // btc-ancho v1: velas hasta la escala; avisos encima a la derecha"),
    ("cw = lane - 8, lx = xr + 5,", "cw = lane - 8, lx = xl + 5,"),
    ("<title>Aidesing Market · BTC 5m · 15m</title>", "<title>Bitcoin Polymarket · BTC 5m · 15m</title>"),
    ("<h1>AIDESING MARKET</h1>", "<h1>BITCOIN POLYMARKET</h1>"),
    ("document.title = 'Aidesing Market · '", "document.title = 'Bitcoin Polymarket · '"),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: btc-ancho v1 ya está aplicado")
        return 0
    for ref, nuevo in CAMBIOS:
        if t.count(ref) != 1:
            print(f"ABORTO: la referencia aparece {t.count(ref)} veces: {ref[:80]!r}")
            return 1
        t = t.replace(ref, nuevo)
    resp = RUTA.with_name(RUTA.name + ".bak-ancho-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp)
    RUTA.write_text(t, encoding="utf-8")
    print("btc-ancho v1 aplicado · respaldo:", resp.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
