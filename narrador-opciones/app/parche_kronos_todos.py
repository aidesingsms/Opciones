#!/usr/bin/env python3
"""kronos-todos v1 — el Narrador (y CallPut Academy) carga la trayectoria de Kronos de CUALQUIER ticker que la tenga
(antes solo SPY y QQQ) y la refresca cada 2 min, para mostrar las proyecciones del PC (cada 15 min).
Uso: python3 parche_kronos_todos.py [index.html] (idempotente; respalda antes de escribir)
"""
import shutil, sys, time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "kronos-todos v1"
CAMBIOS = [
    ("  if (tk === 'SPY' || tk === 'QQQ') loop(async () => { await cargarKronos(tk, g); render(); }, 600000, g); else S.kron = null;",
     "  loop(async () => { await cargarKronos(tk, g); render(); }, 120000, g); // kronos-todos v1: cualquier ticker con proyección, cada 2 min"),
    ('title="Trayectoria proyectada por Kronos (8:30 ET, solo SPY y QQQ). Experimental."',
     'title="Trayectoria proyectada por Kronos (se actualiza cada 15 min en horario de mercado). Experimental."'),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: kronos-todos v1 ya está aplicado"); return 0
    for ref, nuevo in CAMBIOS:
        if t.count(ref) != 1:
            print(f"ABORTO: la referencia aparece {t.count(ref)} veces: {ref[:80]!r}"); return 1
        t = t.replace(ref, nuevo)
    resp = RUTA.with_name(RUTA.name + ".bak-kronostodos-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp); RUTA.write_text(t, encoding="utf-8")
    print("kronos-todos v1 aplicado · respaldo:", resp.name); return 0


if __name__ == "__main__":
    sys.exit(main())
