#!/usr/bin/env python3
"""simulador v1 — cuadro "Simulador · 1 contrato por gatillo" en la página de CallPut Academy (window.ACADEMIA).
Lee comunidad → /narrador/api/simulador (servicio simulador). En el Narrador del panel no aparece.
Uso: python3 parche_simulador.py [index.html] (idempotente; respalda antes de escribir)
"""
import shutil, sys, time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "simulador v1"
CSS = """/* simulador v1 */ #simc{order:0}#simc .sh{display:flex;justify-content:space-between;align-items:baseline;gap:8px;flex-wrap:wrap}
#simc .sh b{font:800 13.5px Orbitron,sans-serif;letter-spacing:.05em;color:var(--accent)}
#simc .sk{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:8px;margin:8px 0}
#simc .sk>div{border:1px solid var(--line);border-radius:10px;padding:7px 10px;background:#081613}
#simc .sk small{display:block;color:var(--muted);font-size:11.5px}#simc .sk b{font:800 20px var(--display)}#simc .sk span{color:var(--muted);font-size:11.5px}
#simc .st{overflow-x:auto}#simc table{width:100%;border-collapse:collapse;font-size:12.5px}
#simc th{color:var(--muted);font-weight:600;text-align:right;padding:4px 6px;border-bottom:1px solid var(--line);white-space:nowrap}
#simc td{text-align:right;padding:5px 6px;border-bottom:1px solid rgb(255 255 255/.05);white-space:nowrap;font-variant-numeric:tabular-nums}
#simc th:first-child,#simc td:first-child,#simc th:nth-child(2),#simc td:nth-child(2){text-align:left}
#simc .up{color:var(--up)}#simc .down{color:var(--down)}#simc .muted{color:var(--muted)}
"""
JS = r"""
// ---------- simulador v1: 1 contrato en papel por cada gatillo del motor (solo CallPut Academy) ----------
(function () {
  if (!window.ACADEMIA) return;
  const box = document.getElementById('simc'); if (!box) return;
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const usd = (v) => v == null ? '—' : (v >= 0 ? '+' : '−') + '$' + Math.abs(v).toFixed(0);
  const cl = (v) => v == null ? 'muted' : v > 0 ? 'up' : v < 0 ? 'down' : 'muted';
  const p2 = (v) => v == null ? '—' : (+v).toFixed(2), hm = (s) => s ? String(s).slice(11, 16) : '—';
  const kpi = (t, r) => `<div><small>${esc(t)}</small><b class="${cl(r && r.usd)}">${usd(r && r.usd)}</b> <span>${r ? r.n + ' operaciones · ' + r.ganadoras + ' ganadoras' : ''}</span></div>`;
  function pintar(S) {
    box.hidden = false;
    if (!S || S.error) { box.innerHTML = `<div class="sh"><b>SIMULADOR · 1 CONTRATO POR GATILLO</b><span class="small muted">${esc((S && S.error) || 'cargando…')}</span></div>`; return; }
    const P = S.posiciones || [], H = S.hoy || {}, W = S.semana || {}, T = S.total || {};
    const filas = P.map((x) => { const fin = x.estado === 'CERRADA' ? x.cierre_prima : x.ult_bid;
      return `<tr><td>${hm(x.abierta_ts)}</td><td><b class="${x.lado === 'CALL' ? 'up' : 'down'}">${esc(x.tk)} ${esc(x.lado)}</b> <span class="muted">${esc(x.contrato.replace(x.tk, '').slice(6, 7))}${(+x.strike).toString()} ${esc(String(x.vence).slice(5))}</span></td>
        <td>${p2(x.entrada)}${x.aproximada ? ' ≈' : ''}</td><td>${x.parcial_prima != null ? p2(x.parcial_prima) + ' <span class="muted">' + hm(x.parcial_ts) + '</span>' : '<span class="muted">no tocó</span>'}</td>
        <td>${p2(fin)}${x.estado === 'CERRADA' ? ' <span class="muted">' + hm(x.cierre_ts) + '</span>' : ''}</td><td class="${cl(x.usd_motor)}">${usd(x.usd_motor)}</td><td class="${cl(x.usd_parcial)}">${usd(x.usd_parcial)}</td>
        <td class="muted" title="${esc(x.motivo || '')}">${x.estado === 'CERRADA' ? 'cerrada' : 'abierta'}</td></tr>`; }).join('');
    box.innerHTML = `<div class="sh"><b>SIMULADOR · 1 CONTRATO POR GATILLO</b><span class="small muted">papel · precios reales de Tradier · compra al ask, vende al bid · ${hm(S.generado)} ET</span></div>
      <div class="sk">${kpi('Hoy · vendiendo cuando cierra el motor', H.motor)}${kpi('Hoy · vendiendo todo en la parcial', H.parcial)}
        <div><small>Semana · motor / parcial</small><b class="${cl(W.motor && W.motor.usd)}" style="font-size:16px">${usd(W.motor && W.motor.usd)}</b> <span>/</span> <b class="${cl(W.parcial && W.parcial.usd)}" style="font-size:16px">${usd(W.parcial && W.parcial.usd)}</b>
        <span><br>desde ${esc(S.desde || 'hoy')}: ${usd(T.motor && T.motor.usd)} / ${usd(T.parcial && T.parcial.usd)}</span></div></div>
      ${P.length ? `<div class="st"><table><thead><tr><th>Hora</th><th>Gatillo · contrato</th><th>Prima entrada</th><th>En la parcial</th><th>Ahora / salida</th><th>$ motor</th><th>$ parcial</th><th></th></tr></thead><tbody>${filas}</tbody></table></div>`
        : '<p class="note">Todavía no hay gatillos hoy. El simulador toma cada gatillo del motor con 1 contrato en cuanto se activa.</p>'}
      <p class="note">Ganancia por contrato (×100). Abiertas: lo que darían si se vendieran ahora al bid. ≈ = entrada aproximada (el simulador vio el gatillo tarde y usó la vela de 1 min). Simulación educativa: no son operaciones reales ni una recomendación.</p>`;
  }
  async function cargar() {
    try { const r = await fetch('api/simulador', { credentials: 'same-origin', cache: 'no-store' }); pintar(r.ok ? await r.json() : { error: r.status === 503 ? 'simulador no disponible' : 'sin datos (' + r.status + ')' }); }
    catch (e) { pintar({ error: 'sin conexión' }); }
  }
  pintar(null); cargar(); setInterval(cargar, 30000);
})();
"""


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: simulador v1 ya está aplicado"); return 0
    for ref in ('<section class="card" id="motorc" aria-label="Gatillos del motor"></section>', "</style>"):
        if t.count(ref) < 1:
            print("ABORTO: falta", ref); return 1
    ref = '<section class="card" id="motorc" aria-label="Gatillos del motor"></section>'
    if t.count(ref) != 1:
        print("ABORTO: motorc aparece", t.count(ref), "veces"); return 1
    t = t.replace(ref, ref + '\n<section class="card" id="simc" aria-label="Simulador" hidden></section>')
    t = t.replace("</style>", CSS + "</style>", 1)
    i = t.rfind("</script>")
    t = t[:i] + JS + t[i:]
    resp = RUTA.with_name(RUTA.name + ".bak-simulador-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp); RUTA.write_text(t, encoding="utf-8")
    print("simulador v1 aplicado · respaldo:", resp.name); return 0


if __name__ == "__main__":
    sys.exit(main())
