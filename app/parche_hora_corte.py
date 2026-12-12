#!/usr/bin/env python3
"""hora-corte v1 — regla del motor aprobada por Orlando (11-dic-2026): ninguna entrada en la última media hora de la sesión
(después de las 15:30 ET en un día normal; en días de cierre temprano, 30 min antes del cierre). Cripto no se afecta.
Las re-entradas ya se cancelaban en la última media hora (lastHalfHour); esto lo extiende a las entradas normales.
Motivo: con 0DTE la prima ya no tiene tiempo para moverse a favor (backtest 15:00–16:00 negativo en la 2.ª mitad; simulador
del 11-dic: los 4 gatillos de después de las 15:30 perdieron).
Requiere filtro-ab v1. Uso: python3 parche_hora_corte.py [ruta app/private/index.html] (idempotente; respalda antes de escribir)
"""
import shutil
import sys
import time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/app/private/index.html")
MARCA = "hora-corte v1"
VIEJO = "    { const fab = filtroAB(tk, side, tr, plan, b, mode); // filtro-ab v1\n"
NUEVO = ("    if (tr.path !== 'premercado' && lastHalfHour(tk, Date.parse(b.t) + 180000)) { // hora-corte v1: nada en la última media hora\n"
         "      if (S.trades[tk][side] === tr) S.trades[tk][side] = { state: 'VIGILANDO', since: b.t };\n"
         "      logIt(tk, side + ' no se activa a ' + f2(b.c) + ': última media hora de la sesión (regla: nada después de las 15:30 ET)');\n"
         "      return;\n"
         "    }\n" + VIEJO)


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: hora-corte v1 ya está aplicado")
        return 0
    if t.count(VIEJO) != 1:
        print(f"ABORTO: falta filtro-ab v1 o la referencia aparece {t.count(VIEJO)} veces")
        return 1
    t = t.replace(VIEJO, NUEVO)
    resp = RUTA.with_name(RUTA.name + ".bak-horacorte-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp)
    RUTA.write_text(t, encoding="utf-8")
    print("hora-corte v1 aplicado · respaldo:", resp.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
