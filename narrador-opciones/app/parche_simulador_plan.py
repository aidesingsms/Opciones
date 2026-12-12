#!/usr/bin/env python3
"""simulador-plan v1 — el cuadro del simulador se ve también en el Narrador del panel (antes solo CallPut Academy) y muestra
la cuenta "Plan 12:30" (SPY, QQQ, IWM, MSFT, AAPL · entradas hasta 12:30 · 0DTE · venta en la parcial) con su ganancia,
capital máximo a la vez y posiciones a la vez. Requiere simulador v1 y simulador-ticker v1.
Uso: python3 parche_simulador_plan.py [index.html] (idempotente; respalda antes de escribir)
"""
import shutil
import sys
import time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "simulador-plan v1"
PLAN_JS = r"""      ${(() => { // simulador-plan v1: cuenta Plan 12:30
        const L = S.plan; if (!L) return '';
        const H2 = L.hoy || {}, C2 = L.capital_hoy, W2 = L.semana || {}, T2 = L.total || {};
        const filas2 = (L.posiciones || []).map((x) => `${esc(x.tk)} ${p2(x.entrada)}→${x.parcial_prima != null ? p2(x.parcial_prima) : '…'} <b class="${cl(x.usd)}" style="font-size:inherit">${usd(x.usd)}</b>`).join(' · ');
        return `<div class="sk" style="border-top:1px solid var(--line);padding-top:8px"><div style="grid-column:1/-1"><small>🎯 ${esc(L.nombre)} · ${esc(L.reglas)}</small></div>
          <div><small>Plan · hoy</small><b class="${cl(H2.usd)}">${usd(H2.usd)}</b> <span>${H2.n || 0} operaciones · ${H2.ganadoras || 0} ganadoras</span></div>
          <div><small>Capital usado hoy</small><b style="font-size:18px">${C2 ? '$' + C2.max_usd.toLocaleString('en-US') : '—'}</b> <span>${C2 ? 'máximo a la vez · ' + C2.max_pos + ' posiciones a la vez · primas del día $' + C2.primas_usd.toLocaleString('en-US') : 'sin operaciones'}</span></div>
          <div><small>Plan · semana / total</small><b class="${cl(W2.usd)}" style="font-size:16px">${usd(W2.usd)}</b> <span>/</span> <b class="${cl(T2.usd)}" style="font-size:16px">${usd(T2.usd)}</b> <span><br>capital máximo usado en un día: $${(L.capital_max || 0).toLocaleString('en-US')}</span></div>
          ${filas2 ? `<div style="grid-column:1/-1"><span>${filas2}</span></div>` : ''}</div>`;
      })()}
"""
CAMBIOS = [
    ("  if (!window.ACADEMIA) return;\n  const box = document.getElementById('simc'); if (!box) return;",
     "  if (!window.ACADEMIA && !location.pathname.startsWith('/oficina/')) return; // simulador-plan v1: también en el panel\n"
     "  const box = document.getElementById('simc'); if (!box) return;"),
    ("      ${P.length ? `<div class=\"st\"><table><thead><tr><th>Hora</th>", PLAN_JS + "      ${P.length ? `<div class=\"st\"><table><thead><tr><th>Hora</th>"),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: simulador-plan v1 ya está aplicado")
        return 0
    for ref, nuevo in CAMBIOS:
        if t.count(ref) != 1:
            print(f"ABORTO: la referencia aparece {t.count(ref)} veces: {ref[:80]!r}")
            return 1
        t = t.replace(ref, nuevo)
    resp = RUTA.with_name(RUTA.name + ".bak-simplan-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp)
    RUTA.write_text(t, encoding="utf-8")
    print("simulador-plan v1 aplicado · respaldo:", resp.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
