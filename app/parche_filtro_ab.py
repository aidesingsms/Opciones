#!/usr/bin/env python3
"""filtro-ab v1 — regla nueva del motor de Gatillos aprobada por Orlando (11-dic-2026) tras el backtest 0DTE de 534 gatillos
(narrador-opciones/estudios/diagnostico_gatillos.py): las entradas "de impulso" son las que pierden (se activan tarde).
Antes de activar un gatillo (salvo la ruptura del premercado y las re-entradas, que no estaban en el backtest) se exige:
  A · sin impulso: convicción distinta de ALTA · volumen relativo < 1.5× · puntaje < 75 · no entrar por RUPTURA
  B · parcial a menos de 1.5 ATR de la entrada
  + stop a menos de 2.5 ATR de la entrada
Si no pasa:
  - si era una RUPTURA: no entra tarde; pasa a ESPERAR EL RETESTEO del nivel (el retesteo se vuelve a filtrar)
  - si era un retesteo: se descarta y el lado vuelve a vigilar
Backtest (modelo 0DTE, venta en la parcial): motor actual −$5.1/trade, 6 de 20 días positivos → A+B+stop +$33.4/trade,
positivo en las dos mitades, 13 de 20 días positivos (90 de 534 gatillos). Hallado con los mismos datos: se valida en vivo.
Uso: python3 parche_filtro_ab.py [ruta app/private/index.html]   (idempotente; respalda antes de escribir)
"""
import shutil
import sys
import time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/app/private/index.html")
MARCA = "filtro-ab v1"
VIEJO = "  function activate(tk, side, tr, plan, b, mode) {\n    const sq = squeezeOf(tk);"
NUEVO = r"""  // ---------- filtro-ab v1: no activar entradas de impulso (backtest 0DTE de 534 gatillos, aprobado 11-dic-2026) ----------
  const FAB = { on: true, volxMax: 1.5, scoreMax: 75, parcialAtr: 1.5, stopAtr: 2.5 };
  function filtroAB(tk, side, tr, plan, b, mode) {
    if (!FAB.on || CRYPTO.has(tk) || tr.path === 'premercado' || tr.reent) return null;
    const why = []; let conv = null, volx = null, sc = null;
    try { conv = conviction(tk, side).level; } catch (e) { /* sin dato */ }
    try { volx = volxOf(tk, b); } catch (e) { /* sin dato */ }
    try { const o = scoreOf(tk, side, plan); sc = o ? o.score : null; } catch (e) { /* sin dato */ }
    const atr = plan.atr || atr3(tk), ent = b.c;
    if (conv === 'ALTA') why.push('convicción ALTA');
    if (volx != null && volx >= FAB.volxMax) why.push('volumen ' + volx.toFixed(1) + '× (≥' + FAB.volxMax + '×)');
    if (mode === 'RUPTURA') why.push('entrada por ruptura');
    if (sc != null && sc >= FAB.scoreMax) why.push('puntaje ' + Math.round(sc) + ' (≥' + FAB.scoreMax + ')');
    if (!(atr > 0)) why.push('sin ATR');
    else {
      const pa = Math.abs(plan.partial - ent) / atr, sa = Math.abs(ent - plan.stop) / atr;
      if (pa >= FAB.parcialAtr) why.push('parcial a ' + pa.toFixed(1) + ' ATR (≥' + FAB.parcialAtr + ')');
      if (sa >= FAB.stopAtr) why.push('stop a ' + sa.toFixed(1) + ' ATR (≥' + FAB.stopAtr + ')');
    }
    return why.length ? why.join(' · ') : null;
  }
  function activate(tk, side, tr, plan, b, mode) {
    { const fab = filtroAB(tk, side, tr, plan, b, mode); // filtro-ab v1
      if (fab) {
        if (mode === 'RUPTURA') {
          Object.assign(tr, { state: 'RETESTEO', plan, brk: b.t, wait: 0, mode: 'RETESTEO', path: 'retesteo-bloqueo', recheck: null });
          try { verdict(tk, side, plan, b, 'RETESTEO', 'filtro A+B: ' + fab); } catch (e) { /* solo informativo */ }
          dropPlan(tk, side);
          logIt(tk, side + ' filtro A+B: no entra por ruptura a ' + f2(b.c) + ' (' + fab + '): espera el retesteo de ' + f2(plan.entry));
        } else {
          S.trades[tk][side] = { state: 'VIGILANDO', since: b.t };
          logIt(tk, side + ' filtro A+B: retesteo descartado a ' + f2(b.c) + ' (' + fab + ')');
        }
        try { blockAlert(tk, side, plan, b, 'filtro A+B: ' + fab); } catch (e) { /* solo informativo */ }
        return;
      } }
    const sq = squeezeOf(tk);"""


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: filtro-ab v1 ya está aplicado")
        return 0
    if t.count(VIEJO) != 1:
        print(f"ABORTO: la referencia aparece {t.count(VIEJO)} veces")
        return 1
    t = t.replace(VIEJO, NUEVO)
    resp = RUTA.with_name(RUTA.name + ".bak-filtroab-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp)
    RUTA.write_text(t, encoding="utf-8")
    print("filtro-ab v1 aplicado · respaldo:", resp.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
