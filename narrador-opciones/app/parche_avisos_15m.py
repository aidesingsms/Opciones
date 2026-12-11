#!/usr/bin/env python3
"""avisos-15m v1 — (CallPut Academy, window.ACADEMIA) el narrador avisa, aunque se esté viendo otro ticker:
  - cuando cualquiera de los 16 tickers CIERRA una vela de 15 min por encima de la resistencia de 15 min o por debajo del
    soporte de 15 min (los mismos niveles del gráfico: pivotes de las velas de 15 min anteriores)
  - cuando el motor activa un gatillo CALL o PUT en cualquier ticker (el ticker en pantalla ya lo narraba)
Los avisos van en cola (uno cada 8 s) y quedan en el feed "en vivo". Usa la cuenta Tradier del usuario: 16 consultas cada 15 min.
Uso: python3 parche_avisos_15m.py [index.html] (idempotente; respalda antes de escribir)
"""
import shutil, sys, time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "avisos-15m v1"
FUNCS = r"""// ---------- avisos-15m v1: rupturas de S/R de 15 min y entradas del motor en todos los tickers (CallPut Academy) ----------
const AV = { q: [], next: 0, sr: {}, mot: null };
function avisar(title, text, key, tk, side, price) { AV.q.push({ title, text, key, tk, side, price }); }
function soltarAviso() {
  if (!AV.q.length || Date.now() < AV.next) return;
  const a = AV.q.shift(); AV.next = Date.now() + 8000;
  say(a.title, a.text, a.key, 2); feedVivo(a.tk, a.side, a.title, a.price);
}
const hmEt = (t) => etFmt.format(new Date(t));
async function vigilarSR15() {
  if (!ACAD || !rthNow(Date.now())) return;
  const now = Date.now(), fin = Math.floor(now / 900000) * 900000;   // cierre de la última vela de 15 min
  if (now - fin < 20000) return;                                       // da 20 s para que la vela quede completa
  for (const tk of TKS) {
    if (AV.sr[tk] === fin) continue;
    let B;
    try { B = wbBars(await call(WB, 'get_stock_bars', { symbols: [tk], category: ETF.has(tk) ? 'US_ETF' : 'US_STOCK', timespan: 'M15', count: 120, trading_sessions: 'RTH' }), tk).sort((a, b) => a.t - b.t); }
    catch (e) { continue; }
    const C = B.filter((b) => b.t + 900000 <= now), L = C[C.length - 1];
    if (!L || L.t !== fin - 900000) continue;                           // la vela todavía no llega: se reintenta
    AV.sr[tk] = fin;
    const pv = pivots(C.slice(0, -1)), ant = C[C.length - 2]; if (!ant) continue;
    const hh = hmEt(L.t);
    if (pv.r != null && L.c > pv.r && ant.c <= pv.r)
      avisar('🔺 ROMPE RESISTENCIA 15m · ' + tk, tk + ' cerró la vela de 15 minutos de las ' + hh + ' en ' + f2(L.c) + ', por encima de la resistencia de 15 minutos ' + f2(pv.r) + '. Mira si la siguiente vela se sostiene arriba (posible CALL) o vuelve adentro (ruptura fallida).', 'sr15' + tk + fin, tk, 'u', L.c);
    if (pv.s != null && L.c < pv.s && ant.c >= pv.s)
      avisar('🔻 ROMPE SOPORTE 15m · ' + tk, tk + ' cerró la vela de 15 minutos de las ' + hh + ' en ' + f2(L.c) + ', por debajo del soporte de 15 minutos ' + f2(pv.s) + '. Mira si la siguiente vela se queda abajo (posible PUT) o recupera el nivel (ruptura fallida).', 'sr15' + tk + fin, tk, 'd', L.c);
  }
}
function vigilarMotorTodos() {
  if (!ACAD || !S.motor || !S.motor.trades) return;
  const vivos = new Set();
  for (const [tk, T] of Object.entries(S.motor.trades)) for (const [k, v] of Object.entries(T || {})) {
    if (!v || !(v.state === 'ACTIVADO' || v.state === 'PARCIAL') || !v.at) continue;
    const key = tk + k + v.at; vivos.add(key);
    if (AV.mot === null || AV.mot.has(key) || tk === S.tk) continue;  // al abrir la página no avisa lo viejo; el ticker en pantalla ya lo narra
    const side = v.side || k.replace('_RE', ''), P = v.plan || {};
    avisar((side === 'CALL' ? '🟢 ' : '🔴 ') + 'ENTRADA ' + side + ' · ' + tk, 'El motor activó ' + side + ' en ' + tk + (v.fill != null ? ' en ' + f2(v.fill) : '') + (v.mode === 'RE-ENTRADA' ? ' (re-entrada)' : '') + '. Parcial ' + f2(P.partial) + ', final ' + f2(P.final) + ', stop ' + f2(v.stopNow != null ? v.stopNow : P.stop) + '. Toca ' + tk + ' para verlo en el gráfico.', 'mot' + key, tk, side === 'CALL' ? 'u' : 'd', v.fill);
  }
  AV.mot = new Set([...(AV.mot || []), ...vivos]);
}
async function escanear() {"""
CAMBIOS = [
    ("async function escanear() {", FUNCS),
    ("  if (!SOLO) { setInterval(seguro(escanear), 5000);",
     "  if (!SOLO) { setInterval(seguro(vigilarSR15), 20000); setInterval(seguro(async () => vigilarMotorTodos()), 5000); setInterval(soltarAviso, 1000); // avisos-15m v1\n"
     "  setInterval(seguro(escanear), 5000);"),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: avisos-15m v1 ya está aplicado"); return 0
    if "academia-niveles v1" not in t:
        print("ABORTO: falta academia-niveles v1 (define ACAD)"); return 1
    for ref, nuevo in CAMBIOS:
        n = t.count(ref)
        if n != 1:
            print(f"ABORTO: la referencia aparece {n} veces: {ref[:80]!r}"); return 1
        t = t.replace(ref, nuevo)
    resp = RUTA.with_name(RUTA.name + ".bak-avisos15-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp); RUTA.write_text(t, encoding="utf-8")
    print("avisos-15m v1 aplicado · respaldo:", resp.name); return 0


if __name__ == "__main__":
    sys.exit(main())
