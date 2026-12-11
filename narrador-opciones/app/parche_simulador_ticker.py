#!/usr/bin/env python3
"""simulador-ticker v1 — tabla "Por ticker" en el cuadro del simulador (CallPut Academy), con la marca del backtest 0DTE
(11-dic-2026): ✓ operar 0DTE (SPY, QQQ, IWM) · 👁 observación (MSFT) · ✗ evitar 0DTE (spread alto o negativo en las dos mitades).
Uso: python3 parche_simulador_ticker.py [index.html] (idempotente; respalda antes de escribir)
"""
import shutil, sys, time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "simulador-ticker v1"
REF = "      <p class=\"note\">Ganancia por contrato (×100)."
NUEVO = r"""      ${(() => { // simulador-ticker v1
        const PT = S.por_ticker || [], OK = ['SPY', 'QQQ', 'IWM'], OBS = ['MSFT'], NO = ['META', 'MSTR', 'GOOGL', 'TSLA', 'SPCX', 'MRVL', 'PLTR'];
        const marca = (tk) => OK.includes(tk) ? '<span class="up" title="backtest 0DTE: operar">✓ 0DTE</span>' : OBS.includes(tk) ? '<span class="muted" title="backtest 0DTE: en observación">👁 observar</span>' : NO.includes(tk) ? '<span class="down" title="backtest 0DTE: evitar (spread alto o negativo)">✗ evitar</span>' : '<span class="muted">—</span>';
        if (!PT.length) return '';
        return `<div class="st" style="margin-top:10px"><table><thead><tr><th>Por ticker · desde ${esc(S.desde || 'hoy')}</th><th>0DTE</th><th>Operaciones</th><th>$ motor</th><th>$ parcial</th><th>Ganadoras (parcial)</th></tr></thead><tbody>${PT.map((x) =>
          `<tr><td><b>${esc(x.tk)}</b></td><td>${marca(x.tk)}</td><td>${x.parcial.n}</td><td class="${cl(x.motor.usd)}">${usd(x.motor.usd)}</td><td class="${cl(x.parcial.usd)}">${usd(x.parcial.usd)}</td><td>${x.parcial.n ? Math.round(x.parcial.ganadoras / x.parcial.n * 100) + '%' : '—'}</td></tr>`).join('')}</tbody></table></div>`;
      })()}
""" + REF


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: simulador-ticker v1 ya está aplicado"); return 0
    if "simulador v1" not in t or t.count(REF) != 1:
        print("ABORTO: falta el cuadro del simulador (parche_simulador.py) o la referencia no es única"); return 1
    t = t.replace(REF, NUEVO)
    resp = RUTA.with_name(RUTA.name + ".bak-simticker-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp); RUTA.write_text(t, encoding="utf-8")
    print("simulador-ticker v1 aplicado · respaldo:", resp.name); return 0


if __name__ == "__main__":
    sys.exit(main())
