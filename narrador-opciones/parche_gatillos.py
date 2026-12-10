#!/usr/bin/env python3
"""gatillos-motor v1 — el Narrador muestra lo que YA calcula el motor 24/7 (la lógica de Gatillos), en lugar de la guía
de ruptura + retesteo:
  - columna derecha arriba: dos cuadros CALL y PUT del ticker (estado, entrada, parcial, final, stop con su fuente,
    convicción, por qué); verde cuando se activa el CALL, rojo cuando se activa el PUT
  - ATR diario y cuánto se usó hoy, ATR de 3 min, IV y percentil de IV de 52 semanas (IBKR, solo en el panel)
  - "Activados": chips de todos los tickers con gatillo activo (verde CALL, rojo PUT), al tocar cambia de ticker
  - en el gráfico: entradas CALL/PUT del plan y, si hay trade activo, su parcial, final y stop
  - el Informe pasa abajo, después de la cinta
Solo lee el estado del motor (/api/estado en el panel; /narrador/api/estado en CallPut Academy). No cambia el motor.
Uso: python3 parche_gatillos.py [ruta index.html]   (idempotente)
"""
import sys
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
MARCA = "gatillos-motor v1"

CSS = r"""/* gatillos-motor v1 */
#motorc .mh{display:flex;justify-content:space-between;align-items:baseline;gap:8px;flex-wrap:wrap}
#motorc .mh b{font:800 13.5px Orbitron,sans-serif;letter-spacing:.05em;color:var(--accent)}
.mlados{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:8px}
.mlado{border:1px solid var(--line);border-radius:10px;padding:8px 10px;background:#081613;display:grid;gap:4px;align-content:start;transition:background .4s,border-color .4s}
.mlado.on.call{background:rgb(63 224 143/.16);border-color:var(--up);box-shadow:0 0 18px rgb(63 224 143/.25)}
.mlado.on.put{background:rgb(255 95 126/.16);border-color:var(--down);box-shadow:0 0 18px rgb(255 95 126/.25)}
.mlado.ret{border-color:var(--warn)}
.mlado .lt{display:flex;justify-content:space-between;align-items:center;gap:6px}
.mlado .lt b{font:800 18px var(--display)}.mlado.call .lt b{color:var(--up)}.mlado.put .lt b{color:var(--down)}
.mest{font:700 11px var(--display);border:1px solid currentColor;border-radius:999px;padding:1px 7px;color:var(--muted)}
.mest.on{color:#04110c;background:currentColor}.mlado.call .mest.on{background:var(--up);border-color:var(--up)}.mlado.put .mest.on{background:var(--down);border-color:var(--down)}
.mest.ret{color:var(--warn)}
.mniv{display:grid;grid-template-columns:auto 1fr;gap:1px 8px;font-size:12px}
.mniv span{color:var(--muted)}.mniv b{font-family:var(--display);text-align:right}.mniv i{grid-column:1/-1;font-style:normal;color:var(--muted);font-size:10.5px;margin-top:-2px;text-align:right}
.mpor{font-size:11.5px;color:var(--muted);line-height:1.3}
.mvol{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:4px 10px;font-size:12px;margin-top:8px;border-top:1px solid var(--line);padding-top:6px}
.mvol b{font-family:var(--display)}
.mbar{height:5px;border-radius:3px;background:var(--line);overflow:hidden;margin-top:2px}.mbar i{display:block;height:100%}
.mact{display:flex;flex-wrap:wrap;gap:4px;align-items:center;margin-top:8px;font-size:12px}
.mact button{min-height:26px;padding:1px 9px;border-radius:999px;font-size:12px}
.mact button.call{border-color:var(--up);color:var(--up);background:rgb(63 224 143/.12)}.mact button.put{border-color:var(--down);color:var(--down);background:rgb(255 95 126/.12)}
.malerta{font-size:12px;margin-top:6px;border-left:3px solid var(--warn);padding:2px 8px;color:var(--ink)}
@media(max-width:420px){.mlados{grid-template-columns:1fr}}
</style>"""

JS = r"""
// ---------- gatillos-motor v1: la lógica de Gatillos (motor 24/7) en el Narrador ----------
const IBK = 'Interactive Brokers (IBKR)', ENPANEL = location.pathname.startsWith('/oficina/');
const CIDS = { SPY: 756733, QQQ: 320227571, IWM: 9579970, TSLA: 76792991, NVDA: 4815747, SPCX: 890493863, AAPL: 265598, AMZN: 3691937, GOOGL: 208813719, MSFT: 272093, META: 107113386, AMD: 4391, MRVL: 483492393, MSTR: 272110, PLTR: 444857009, MU: 9939 };
async function cargarMotor() {
  try { const r = await fetch(ENPANEL ? '/api/estado' : API + 'estado', { credentials: 'same-origin', cache: 'no-store' });
    if (r.status === 200) { S.motor = await r.json(); S.motorErr = null; } else S.motorErr = r.status === 204 ? 'el motor todavía no publica' : 'sin estado del motor (' + r.status + ')';
  } catch (e) { S.motorErr = 'sin conexión con el motor'; }
}
async function cargarIvp(tk) {
  if (!ENPANEL || !CIDS[tk] || !mcp) { S.ivp = null; return; }
  if (S.ivp && S.ivp.tk === tk && Date.now() - S.ivp.at < 300000) return;
  S.ivp = { tk, at: Date.now() };
  try { const a = await call(IBK, 'get_price_snapshot', { contract_id: CIDS[tk], market_data_names: ['implied_vol_underlying', 'implied_volatility_percentile', 'historical_vol'] });
    const iv = a['implied-vol-underlying'] || {}, pc = a['implied-volatility-percentile'] || {}, hv = a['historical-vol'] || {};
    S.ivp = { tk, at: Date.now(), iv: iv.annual_iv, p52: pc.high_52w, p26: pc.high_26w, p13: pc.high_13w, hv: hv.annual_pct };
  } catch (e) { S.ivp = { tk, at: Date.now(), err: (e && (e.message || e.code)) || 'error' }; }
}
function atrDiario() {
  const day = etDay(Date.now()), D = (S.db || []).filter((b) => etDay(b.t) !== day).slice(-15); if (D.length < 6) return null;
  let s = 0; for (let i = 1; i < D.length; i++) s += Math.max(D[i].h - D[i].l, Math.abs(D[i].h - D[i - 1].c), Math.abs(D[i].l - D[i - 1].c));
  const atr = s / (D.length - 1), T = S.bars.filter((b) => etDay(b.t) === etDay(S.bars.length ? S.bars[S.bars.length - 1].t : Date.now()));
  const rg = T.length ? d3.max(T, (b) => b.h) - d3.min(T, (b) => b.l) : null; return { atr, rg, used: rg != null ? rg / atr : null };
}
function ladoMotor(tk, side) {
  const M = S.motor; if (!M) return null;
  const T = (M.trades || {})[tk] || {}, tr = T[side], re = T[side + '_RE'], pl = ((M.plans || {})[tk] || {})[side];
  const on = (x) => x && (x.state === 'ACTIVADO' || x.state === 'PARCIAL'), t = on(re) ? re : tr;
  const act = on(t), ret = !!(t && t.state === 'RETESTEO'), P = (act || ret) && t.plan ? t.plan : pl;
  const tz = ((M.traza || {})[tk + side] || []).slice().sort((a, b) => String(b.hm).localeCompare(String(a.hm)))[0] || null;
  return { act, ret, t, P, tz, re: act && t === re };
}
function motorLV() {
  const out = [], tk = S.tk;
  for (const side of ['CALL', 'PUT']) { const x = ladoMotor(tk, side); if (!x || !x.P) continue; const c = side === 'CALL' ? 'var(--up)' : 'var(--down)';
    if (x.act) { out.push(['m' + side + 'e', side + ' entrada', x.t.fill != null ? x.t.fill : x.P.entry, c, '8 3'], ['m' + side + 'p', side + ' parcial', x.P.partial, c, '2 3'], ['m' + side + 'f', side + ' final', x.P.final, c, '2 3'], ['m' + side + 's', side + ' stop', x.t.stopNow != null ? x.t.stopNow : x.P.stop, '#ff9f43', '4 3']); }
    else out.push(['m' + side + 'e', (x.ret ? 'Retesteo ' : 'Entrada ') + side, x.P.entry, c, '8 3']); }
  return out;
}
const MEST = { ACTIVADO: 'ACTIVADO', PARCIAL: 'PARCIAL HECHA', RETESTEO: 'ESPERANDO RETESTEO', VIGILANDO: 'VIGILANDO' };
function renderMotor() {
  const box = $('motorc'); if (!box) return; const tk = S.tk, px = S.last.p, out = [];
  const hd = el('div', 'mh'); hd.append(el('b', null, 'GATILLOS DEL MOTOR · ' + tk), el('span', 'small muted', S.motor ? 'motor ' + etFmt.format(new Date(S.motor.at || Date.now())) + ' ET · modo ' + (S.motor.modo || '—') : S.motorErr || 'cargando…')); out.push(hd);
  const lados = el('div', 'mlados');
  for (const side of ['CALL', 'PUT']) {
    const x = ladoMotor(tk, side), cls = side === 'CALL' ? 'call' : 'put', c = el('div', 'mlado ' + cls + (x && x.act ? ' on' : x && x.ret ? ' ret' : ''));
    const est = x && x.t ? x.t.state : 'VIGILANDO', lt = el('div', 'lt'); lt.append(el('b', null, side), el('span', 'mest' + (x && x.act ? ' on' : x && x.ret ? ' ret' : ''), (x && x.re ? 'RE-ENTRADA · ' : '') + (MEST[est] || est))); c.append(lt);
    if (!x || !x.P) { c.append(el('div', 'mpor', S.motor ? 'Sin plan de ' + side + ' en este momento.' : (S.motorErr || 'Esperando el motor…'))); lados.append(c); continue; }
    const P = x.P, g = el('div', 'mniv'), fila = (n, v, src, cl) => { g.append(el('span', null, n)); const b = el('b', cl || null, v != null ? f2(v) : '—'); g.append(b); if (src) g.append(el('i', null, src)); };
    if (x.act) fila('Entrada real', x.t.fill, P.entrySrc ? 'plan ' + f2(P.entry) + ' · ' + P.entrySrc : null); else fila('Entrada', P.entry, P.entrySrc);
    fila('Parcial', P.partial, P.partialSrc); fila('Final', P.final, P.finalSrc, 'up'); fila('Stop', x.act && x.t.stopNow != null ? x.t.stopNow : P.stop, x.act && est === 'PARCIAL' ? 'movido a la entrada' : P.stopSrc, 'down');
    c.append(g);
    const por = [];
    if (x.act) { por.push('Activado ' + etFmt.format(new Date(Date.parse(x.t.at) + 180000)) + ' ET (' + (x.t.mode === 'RETESTEO' ? 'retesteo' : x.t.mode === 'RE-ENTRADA' ? 're-entrada' : 'ruptura') + ')');
      if (x.t.best != null) por.push('mejor ' + f2(x.t.best)); if (x.t.conv) por.push('convicción ' + x.t.conv); }
    else { if (x.ret) por.push('Rompió y espera el retesteo de la entrada'); if (px != null && P.atr) por.push('a ' + d3.format('+.2f')((P.entry - px) / P.atr) + ' ATR de la entrada'); if (P.obNote) por.push(P.obNote); }
    if (x.tz && x.tz.txt) por.push(x.tz.hm + ' ' + x.tz.txt);
    c.append(el('div', 'mpor', por.join(' · '))); lados.append(c);
  }
  out.push(lados);
  // volatilidad: ATR diario y uso de hoy, ATR 3m, IV y percentil (igual que Gatillos)
  const V = el('div', 'mvol'), A = atrDiario(), a3 = atr3(), iv = S.ivp, ivAtm = S.gex && S.gex.iv;
  const cel = (t, v, extra) => { const d = el('div'); d.append(el('span', 'muted', t + ' '), el('b', null, v)); if (extra) d.append(extra); V.append(d); };
  if (A) { const p = A.used != null ? Math.round(A.used * 100) : null, bar = el('div', 'mbar'), i = el('i'); i.style.width = Math.min(100, p || 0) + '%'; i.style.background = p >= 90 ? 'var(--down)' : p >= 70 ? 'var(--warn)' : 'var(--up)'; bar.append(i);
    cel('ATR diario', '$' + f2(A.atr) + (p != null ? ' · hoy ' + p + '%' : ''), bar); }
  if (a3) cel('ATR 3m', '$' + f2(a3));
  if (iv && iv.iv != null) { const p = iv.p52 != null ? Math.round(iv.p52 * 100) : null, bar = el('div', 'mbar'), i = el('i'); i.style.width = (p || 0) + '%'; i.style.background = p >= 80 ? 'var(--down)' : p <= 30 ? 'var(--up)' : 'var(--warn)'; bar.append(i);
    cel('IV', (iv.iv * 100).toFixed(1) + '%' + (p != null ? ' · percentil 52s ' + p + '%' + (p >= 80 ? ' (alta: primas caras)' : p <= 30 ? ' (baja: primas baratas)' : '') : ''), bar); }
  else if (ivAtm) cel('IV ATM', (ivAtm * 100).toFixed(1) + '%' + (iv && iv.err ? ' · percentil no disponible' : ''));
  out.push(V);
  // activados de todos los tickers
  const act = el('div', 'mact'), lista = [];
  for (const [t2, T] of Object.entries((S.motor && S.motor.trades) || {})) for (const [k, v] of Object.entries(T || {})) if (v && (v.state === 'ACTIVADO' || v.state === 'PARCIAL')) lista.push([t2, v.side || k.replace('_RE', ''), v.state]);
  act.append(el('span', 'muted', lista.length ? 'Activados:' : 'Sin gatillos activados'));
  for (const [t2, sd, st] of lista) { const b = el('button', sd === 'CALL' ? 'call' : 'put', t2 + ' ' + sd + (st === 'PARCIAL' ? ' ✓' : '')); b.title = st; b.addEventListener('click', () => { if (TKS.includes(t2)) selectTk(t2); }); act.append(b); }
  out.push(act);
  const al = ((S.motor && S.motor.alerts) || []).find((a) => a.tk === tk && Date.now() - Number(String(a.id).split('-')[0]) < 30 * 60000);
  if (al) out.push(el('div', 'malerta', '⚠ ' + al.side + ' — ' + al.txt));
  out.push(el('div', 'note', 'Referencia educativa: es lo que calcula el motor de Gatillos, no una orden ni una recomendación personalizada.'));
  box.replaceChildren(...out);
  // narración: cuando un lado del ticker se activa
  for (const side of ['CALL', 'PUT']) { const x = ladoMotor(tk, side), k = tk + side, st = x && x.t ? x.t.state : 'VIGILANDO';
    if (S.motorPrev && S.motorPrev[k] && S.motorPrev[k] !== st && x && x.act) say('GATILLO ' + side + ' ' + (st === 'PARCIAL' ? 'PARCIAL' : 'ACTIVADO') + ' · ' + tk, tk + ': el motor ' + (st === 'PARCIAL' ? 'marcó la parcial del ' + side : 'activó el ' + side + ' en ' + f2(x.t.fill)) + '. Stop ' + f2(x.t.stopNow) + ', parcial ' + f2(x.P.partial) + ', final ' + f2(x.P.final) + '.', 'motor' + k + st, 2);
    (S.motorPrev = S.motorPrev || {})[k] = st; }
}
"""


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: gatillos-motor v1 ya está aplicado")
        return 0
    # el Informe pasa al final de la columna izquierda (después de la cinta)
    i0 = t.find('<section class="card" id="infc">')
    i1 = t.find("</section>", i0) + len("</section>") if i0 >= 0 else -1
    if i0 < 0 or t.count('<section class="card" id="infc">') != 1:
        print("ABORTO: no encuentro el Informe una sola vez")
        return 1
    informe = t[i0:i1]
    t = t[:i0] + t[i1:]
    CAMBIOS = [
        ("</style>", CSS),
        ("#hdr{order:-3}#infc{order:0}#wins{order:1}#chartc{order:2}", "#hdr{order:-3}#motorc{order:0}#infc{order:9}#wins{order:1}#chartc{order:2}"),
        ('</div>\n\n<div class="colR">', informe + '\n</div>\n\n<div class="colR">\n<section class="card" id="motorc" aria-label="Gatillos del motor"></section>'),
        ('<section class="card" id="guia" aria-label="Guía educativa de ruptura y retesteo"></section>',
         '<section class="card" id="guia" style="display:none" aria-hidden="true"></section>'),
        ("// ---------- gráfico ----------\nfunction draw() {", JS + "\n// ---------- gráfico ----------\nfunction draw() {"),
        ("try { renderGuia(); } catch (e) { const g = $('guia'); if (g) g.textContent = 'Guía: ' + ((e && e.message) || 'error'); }",
         "try { renderMotor(); } catch (e) { const g = $('motorc'); if (g) g.textContent = 'Gatillos: ' + ((e && e.message) || 'error'); }"),
        ("...(() => { try { const e = guiaCalc().vivo; return e ? [['gr', (e.estado === 'espera' ? 'Retesteo ' : 'Nivel ') + (e.up ? 'CALL' : 'PUT'), e.lvl, e.up ? 'var(--up)' : 'var(--down)', '6 2']] : []; } catch (x) { return []; } })()",
         "...(() => { try { return motorLV(); } catch (x) { return []; } })()"),
        ("  loop(async () => { await cargarCtx(tk, g); render(); }, 60000, g);",
         "  loop(async () => { await cargarCtx(tk, g); render(); }, 60000, g);\n"
         "  loop(async () => { await cargarMotor(); render(); }, 10000, g);\n"
         "  loop(async () => { await cargarIvp(tk); render(); }, 300000, g);"),
        ("let x = guiaTexto();", "let x = '';"),
    ]
    for ref, nuevo in CAMBIOS:
        n = t.count(ref)
        if n != 1:
            print(f"ABORTO: la referencia aparece {n} veces: {ref[:80]!r}")
            return 1
        t = t.replace(ref, nuevo)
    RUTA.write_text(t, encoding="utf-8")
    print("gatillos-motor v1 aplicado en", RUTA)
    return 0


if __name__ == "__main__":
    sys.exit(main())
