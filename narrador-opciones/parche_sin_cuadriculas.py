#!/usr/bin/env python3
"""sin-cuadriculas v1 — quita la función de cuadrículas (hacían lento el gráfico): sin botón y la URL ?cuadricula= ya no
abre la ventana de 4 gráficos. El resto del gráfico (indicadores, ticker en el título, espacio a la derecha) sigue igual.
Uso: python3 parche_sin_cuadriculas.py [ruta index.html]   (idempotente)"""
import sys
from pathlib import Path
RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "sin-cuadriculas v1"
CAMBIOS = [
    ("GRID = !!QS.get('cuadricula'),", "GRID = false /* sin-cuadriculas v1 */,"),
    ('<span class="indw" id="gridw"><button id="gridb" title="Ventanas con 4 gráficos (se pueden llevar a otra pantalla)">Cuadrículas ▾</button><div class="indm" id="gridm" hidden></div></span>',
     '<span id="gridw" hidden><button id="gridb" hidden></button><div class="indm" id="gridm" hidden></div></span>'),
]
t = RUTA.read_text(encoding="utf-8")
if MARCA in t:
    print("sin cambios: ya aplicado"); sys.exit(0)
for a, b in CAMBIOS:
    if t.count(a) != 1:
        print("ABORTO:", a[:70]); sys.exit(1)
    t = t.replace(a, b)
RUTA.write_text(t, encoding="utf-8"); print("aplicado en", RUTA)
