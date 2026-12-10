#!/usr/bin/env python3
"""pm-gatillo v1 — regla nueva del motor de Gatillos aprobada por Orlando (10-dic-2026):
  - de 9:30 a 9:45 ET el motor NO activa sus gatillos normales en ningún ticker
  - en ese tramo solo corre la RUPTURA DEL PREMERCADO en SPY, IWM, MSFT, AMD, GOOGL (stop al otro lado del rango desde
    9:30) y QQQ, PLTR (stop en el nivel del premercado): la primera vela de 5 min que cierra por encima del máximo del
    premercado activa CALL; por debajo del mínimo, PUT. Entrada al cierre; parcial 1R; final 2R; salida 10:30.
    Sin la salida rápida por "cierre de vuelta de la entrada" (el stop es el del estudio)
  - desde las 9:45 el motor sigue exactamente como antes
Estudio: narrador-opciones/estudios/premercado_ruptura.py (28 sesiones). Máximo/mínimo del premercado: Webull M5 PRE.
Uso: python3 parche_pm_gatillo.py [ruta app/private/index.html]   (idempotente; respalda antes de escribir)
"""
import shutil
import sys
import time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/app/private/index.html")
MARCA = "pm-gatillo v1"

JS = r"""  // ---------- pm-gatillo v1: de 9:30 a 9:45 solo la ruptura del premercado (estudio de 28 sesiones) ----------
  const PM_TKS = { SPY: 'rango', IWM: 'rango', MSFT: 'rango', AMD: 'rango', GOOGL: 'rango', QQQ: 'nivel', PLTR: 'nivel' };
  const PM = {}; // tk -> { day, at, h, l, done, err }
  async function pmCargar(tk) {
    const day = etDay(Date.now()), p = PM[tk];
    if (p && p.day === day && (p.h != null || p.busy || Date.now() - p.at < 60000)) return;
    PM[tk] = { day, at: Date.now(), h: null, l: null, done: p && p.day === day ? p.done : null, busy: true };
    try {
      const rows = wbRowsH(payload(await mcp.callTool(WB, 'get_stock_bars', { symbols: [tk], category: ['SPY', 'QQQ', 'IWM'].includes(tk) ? 'US_ETF' : 'US_STOCK', timespan: 'M5', count: 120, trading_sessions: 'PRE' })), tk)
        .filter((r) => etDay(r.t) === day && etMin(r.t) >= 240 && etMin(r.t) < 570);
      if (rows.length >= 10) { PM[tk].h = d3.max(rows, (r) => r.h); PM[tk].l = d3.min(rows, (r) => r.l); logIt(tk, 'premercado: máximo ' + f2(PM[tk].h) + ' · mínimo ' + f2(PM[tk].l) + ' (ruptura de 9:30 a 9:45)'); }
      else PM[tk].err = 'premercado incompleto (' + rows.length + ' velas)';
    } catch (e) { PM[tk].err = (e && e.message) || 'error'; }
    PM[tk].busy = false;
  }
  function pmStep(tk) {
    const v = PM_TKS[tk]; if (!v || CRYPTO.has(tk) || phaseNow().p === 'CERRADO') return;
    const now = Date.now(), m = etMin(now), day = etDay(now);
    if (m < 570 || m >= 600) return;
    if (!PM[tk] || PM[tk].day !== day || PM[tk].h == null) { pmCargar(tk); return; }
    const P = PM[tk]; if (P.done) return;
    const raw = (S.raw[tk] || []).filter((r) => !r.syn && etDay(r.t) === day), mm = (r) => etMin(r.t);
    for (const w of [570, 575, 580]) {
      if (m < w + 5) return;
      const rows = raw.filter((r) => mm(r) >= w && mm(r) < w + 5); if (!rows.length) continue;
      const last = rows[rows.length - 1], endTs = Date.parse(last.t) + (w + 5 - mm(last)) * 60000;
      if (mm(last) !== w + 4 && now < endTs + BAR_WAIT) return; // espera el minuto real que cierra la vela de 5 min
      const c = last.c, call = c > P.h; if (!call && !(c < P.l)) continue;
      const side = call ? 'CALL' : 'PUT', desde = raw.filter((r) => mm(r) >= 570 && mm(r) < w + 5);
      const stop = v === 'nivel' ? (call ? P.h : P.l) : (call ? d3.min(desde, (r) => r.l) : d3.max(desde, (r) => r.h)), R = Math.abs(c - stop);
      P.done = { side, w, c };
      if (!(R > c * 0.0003)) { logIt(tk, side + ' ruptura del premercado sin riesgo medible: no se activa'); return; }
      const tr = S.trades[tk][side] || (S.trades[tk][side] = { state: 'VIGILANDO', since: null });
      if (tr.state !== 'VIGILANDO') return;
      const dir = call ? 1 : -1, t0 = Date.parse(last.t) - (mm(last) - (w + 2)) * 60000;
      const plan = { side, ref: c, obNote: null, entry: c, entrySrc: 'Ruptura premercado ' + (call ? 'máx ' + f2(P.h) : 'mín ' + f2(P.l)), partial: c + dir * R, partialSrc: '1R',
        final: c + dir * 2 * R, finalSrc: '2R', stop, stopSrc: v === 'nivel' ? 'Nivel del premercado' : 'Rango desde 9:30', atr: atr3(tk) || R, gexSig: gexSig(tk, side) };
      tr.path = 'premercado'; activate(tk, side, tr, plan, { t: new Date(t0).toISOString(), o: rows[0].o, h: d3.max(rows, (r) => r.h), l: d3.min(rows, (r) => r.l), c, v: d3.sum(rows, (r) => r.v || 0) }, 'PREMERCADO');
      const ent = Date.parse(last.t), b3 = 570 + Math.floor((etMin(ent) - 570) / 3) * 3; tr.since = new Date(ent - (etMin(ent) - b3) * 60000).toISOString();
      return;
    }
  }
  function stepTrades(tk) {"""

CAMBIOS = [
    ("'nivel-fallido': 'retesteo · nivel que ya falló' })[tr.path]", "'nivel-fallido': 'retesteo · nivel que ya falló', 'premercado': 'ruptura del premercado, vela de 5 min' })[tr.path]"),
    ("  function stepTrades(tk) {", JS),
    ("    S.trades[tk] = S.trades[tk] || {};\n    const raw = S.raw[tk], lr",
     "    S.trades[tk] = S.trades[tk] || {};\n    try { pmStep(tk); } catch (e) { logIt(tk, 'premercado: ' + ((e && e.message) || 'error')); } // pm-gatillo v1\n    const raw = S.raw[tk], lr"),
    ("          if (!CRYPTO.has(tk) && phaseNow().p === 'CERRADO') continue;\n          const plan = currentPlan(tk, side); if (!plan) continue;",
     "          if (!CRYPTO.has(tk) && phaseNow().p === 'CERRADO') continue;\n"
     "          if (!CRYPTO.has(tk) && etMin(b.t) < 585) continue; // pm-gatillo v1: de 9:30 a 9:45 solo la ruptura del premercado\n"
     "          const plan = currentPlan(tk, side); if (!plan) continue;"),
    ("        if (tr.state === 'ACTIVADO' && !hitPartial && (call ? b.c < P.entry : b.c > P.entry)) {",
     "        if (tr.path === 'premercado' && etMin(Date.parse(b.t) + 180000) >= 630) { closeTrade(tk, side, tr, 'TIEMPO', b.c, 'ruptura de premercado: fin de la ventana a las 10:30'); tr = S.trades[tk][side]; continue; } // pm-gatillo v1\n"
     "        if (tr.state === 'ACTIVADO' && !hitPartial && tr.path !== 'premercado' && (call ? b.c < P.entry : b.c > P.entry)) {"),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: pm-gatillo v1 ya está aplicado")
        return 0
    for ref, nuevo in CAMBIOS:
        n = t.count(ref)
        if n != 1:
            print(f"ABORTO: la referencia aparece {n} veces: {ref[:80]!r}")
            return 1
        t = t.replace(ref, nuevo)
    resp = RUTA.with_name(RUTA.name + ".bak-pm-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp)
    RUTA.write_text(t, encoding="utf-8")
    print("pm-gatillo v1 aplicado en", RUTA, "· respaldo:", resp.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
