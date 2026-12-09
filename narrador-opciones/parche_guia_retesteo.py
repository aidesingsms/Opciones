#!/usr/bin/env python3
"""guia-retesteo v1 — cambia el veredicto estilo Polymarket (15m/1h/4h "Bloqueada", Win/Loss) por una guía educativa
de RUPTURA + RETESTEO en el ciclo de 15 minutos (desde las 9:45), validada con 17 días de velas de 1 min (estudios/).
También hace que el servicio guarde velas de 1 min CON volumen (tabla barras_v) cada día después del cierre.

Uso: python3 parche_guia_retesteo.py [ruta index.html] [ruta narrador_opciones.py]
Cada texto de referencia debe aparecer exactamente 1 vez; si ya está el marcador, no cambia nada.
"""
import ast
import sys
from pathlib import Path

HTML = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/opciones/narrador-opciones/app/index.html")
PY = Path(sys.argv[2] if len(sys.argv) > 2 else "/opt/opciones/narrador-opciones/app/narrador_opciones.py")
MARCA = "guia-retesteo v1"

CSS = r"""/* guia-retesteo v1 */
#guia .gh{display:flex;justify-content:space-between;align-items:baseline;gap:8px;flex-wrap:wrap}
#guia .gh b{font:800 13.5px Orbitron,sans-serif;letter-spacing:.05em;color:var(--accent)}
#guia .fase{font:800 clamp(18px,4.6vw,24px)/1.15 var(--display);margin:6px 0 2px}
#guia .fase.up{color:var(--up)}#guia .fase.down{color:var(--down)}#guia .fase.wait{color:var(--muted)}#guia .fase.warn{color:var(--warn)}
#guia .pasos{display:grid;gap:3px;font-size:12.5px;margin:6px 0}
#guia .pasos div{border-left:3px solid var(--line);padding:2px 8px;color:var(--muted)}
#guia .pasos div.ok{border-left-color:var(--up);color:var(--ink)}#guia .pasos div.act{border-left-color:var(--accent);color:var(--ink);background:rgb(79 209 197/.06)}
#guia .pasos div.mal{border-left-color:var(--down);color:var(--ink)}
#guia .refs{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:4px 10px;font-size:12.5px;margin-top:4px}
#guia .chk{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px;font-size:11.5px}
#guia .chk span{border:1px solid var(--line);border-radius:999px;padding:1px 8px}
#guia .chk span.si{border-color:var(--up);color:var(--up)}#guia .chk span.no{border-color:var(--down);color:var(--down)}
#guia .ciclo{height:6px;border-radius:4px;background:var(--line);overflow:hidden;margin-top:4px}#guia .ciclo i{display:block;height:100%;background:var(--accent)}
#guia .hoy{font-size:11.5px;color:var(--muted);margin-top:6px;display:grid;gap:1px}
#guia .aviso{font-size:11px;color:var(--muted);margin-top:6px;border-top:1px solid var(--line);padding-top:5px}
</style>"""

JS = r"""
// ---------- guia-retesteo v1: guía educativa de RUPTURA + RETESTEO en el ciclo de 15 min (desde las 9:45) ----------
// Medido en estudios/ (17 días, 15 tickers): entrar en la ruptura no tuvo ventaja; esperar el retesteo sí (pequeña).
// Ruptura fuerte (3m cierra fuera de Bollinger con volumen ≥1.5×) + retesteo: +0.5 ATR antes de −0.5 ATR en 58% de 205 casos.
const GUIA = { DESDE: 585, HASTA: 945, ESPERA: 9, VENT: 15, OBJ1: 0.5, OBJ2: 1.0, STOP: 0.5, ROMPE: 0.2, TOCA: 0.1 };
const GUIA_HIST = { fuerte: 'llegó a +0.5 ATR antes de −0.5 ATR en 58% de 205 casos', normal: 'llegó a +0.5 ATR antes de −0.5 ATR en 55% de 2,945 casos' };
const hm = (m) => Math.floor(m / 60) + ':' + String(m % 60).padStart(2, '0');
function guiaCalc() {
  const now = Date.now(), B = S.bars; if (!B.length) return { fase: 'sin', txt: 'Esperando velas…' };
  const day = etDay(B[B.length - 1].t), T = B.filter((b) => etDay(b.t) === day && b.t + 60000 <= now), mnow = etMin(now), hoy = etDay(now) === day && rthNow(now);
  const A = atr3(); if (T.length < 15 || !A) return { fase: 'sin', txt: 'Esperando la primera vela de 15 min…' };
  const m1 = new Map(T.map((b) => [etMin(b.t), b])), b3 = agg(T, 3), b15 = agg(T, 15), o15 = b15[0];
  const hist3 = agg(closedBars(), 3), ix = new Map(hist3.map((b, i) => [b.t, i]));
  const bbDe = (i) => { const w = hist3.slice(Math.max(0, i - 19), i + 1).map((b) => b.c), mu = d3.mean(w), sd = Math.sqrt(d3.mean(w, (v) => (v - mu) ** 2)); return [mu + 2 * sd, mu - 2 * sd]; };
  const rvDe = (i) => { const w = hist3.slice(Math.max(0, i - 20), i), a = d3.mean(w, (b) => b.v) || 0; return a ? hist3[i].v / a : null; };
  const evs = [];
  for (let i = 1; i < b3.length; i++) {
    const b = b3[i], k0 = etMin(b.t), fin = k0 + 3; if (k0 < GUIA.DESDE || k0 >= GUIA.HASTA || b.t + 180000 > now) continue;
    const ciclo = 570 + Math.floor((k0 - 570) / 15) * 15, p15 = b15.find((x) => etMin(x.t) === ciclo - 15); if (!p15) continue;
    for (const up of [true, false]) {
      const lvl = up ? p15.h : p15.l, pc = b3[i - 1].c;
      if (!(up ? b.c > lvl && pc <= lvl : b.c < lvl && pc >= lvl) || evs.some((e) => e.ciclo === ciclo && e.up === up)) continue;
      const gi = ix.get(b.t), bb = gi != null ? bbDe(gi) : null, rv = gi != null ? rvDe(gi) : null;
      const fuera = bb ? (up ? b.c > bb[0] : b.c < bb[1]) : false, fuerte = fuera && rv != null && rv >= 1.5;
      const e = { up, ciclo, k0, fin, lvl, fuerte, fuera, rv, A, estado: 'espera', ent: null, tEnt: null, res: null, mfe: 0 };
      for (let m = fin; m < Math.min(fin + GUIA.ESPERA, 960); m++) { const r = m1.get(m); if (!r) continue;
        if (up ? r.c < lvl - GUIA.ROMPE * A : r.c > lvl + GUIA.ROMPE * A) { e.estado = 'fallida'; e.tFin = m; break; }
        if (up ? r.l <= lvl + GUIA.TOCA * A : r.h >= lvl - GUIA.TOCA * A) { e.estado = 'activo'; e.ent = up ? lvl + GUIA.TOCA * A : lvl - GUIA.TOCA * A; e.tEnt = m + 1; break; } }
      if (e.estado === 'espera' && mnow >= fin + GUIA.ESPERA) e.estado = 'sin_retesteo';
      if (e.estado === 'activo') {
        for (let m = e.tEnt; m < Math.min(e.tEnt + GUIA.VENT, 960); m++) { const r = m1.get(m); if (!r) continue;
          const fav = (up ? r.h - e.ent : e.ent - r.l) / A, adv = (up ? e.ent - r.l : r.h - e.ent) / A; e.mfe = Math.max(e.mfe, fav);
          if (adv >= GUIA.STOP) { e.res = 'invalidado'; e.tFin = m; break; }
          if (fav >= GUIA.OBJ2) { e.res = 'obj2'; e.tFin = m; break; } }
        if (!e.res && e.mfe >= GUIA.OBJ1) e.res = 'obj1';
        if (!e.res && mnow >= e.tEnt + GUIA.VENT) e.res = 'tiempo';
        if (e.res === 'obj1' && mnow >= e.tEnt + GUIA.VENT) e.res = 'obj1_fin';
      }
      evs.push(e);
    }
  }
  const ciclo = 570 + Math.floor((mnow - 570) / 15) * 15, p15 = b15.find((x) => etMin(x.t) === ciclo - 15);
  const vivo = evs.filter((e) => e.estado === 'espera' || (e.estado === 'activo' && (!e.res || e.res === 'obj1'))).pop();
  const ult = evs[evs.length - 1];
  return { hoy, mnow, ciclo, p15, o15, A, evs, vivo, ult, vwap: (withVwap(T).pop() || {}).vwap };
}
function guiaContexto(e, G) {
  const px = S.last.p, L = gexLevels(), R = refLevels(L), T = tendencias(), t15 = T['15m'], ch = [];
  const sig = R.filter((r) => (e.up ? r.k > px + px * 0.0005 : r.k < px - px * 0.0005)).sort((a, b) => (e.up ? a.k - b.k : b.k - a.k))[0] || null;
  const room = sig ? Math.abs(sig.k - px) / G.A : null;
  ch.push([room == null || room >= 1, 'Recorrido ' + (room == null ? 'libre' : room.toFixed(1) + ' ATR hasta ' + sig.name)]);
  ch.push([!!t15 && t15.lado === (e.up ? 'alcista' : 'bajista'), 'Tendencia 15m ' + (t15 ? t15.lado : '—')]);
  if (G.vwap != null) ch.push([e.up ? px >= G.vwap : px <= G.vwap, (px >= G.vwap ? 'Sobre' : 'Bajo') + ' VWAP']);
  const ab = absorcion(); if (ab && ab.type) ch.push([ab.type === (e.up ? 'COMPRADORA' : 'VENDEDORA'), 'Absorción ' + ab.type.toLowerCase()]);
  const h = Math.floor(G.mnow / 60); ch.push([h !== 11, h === 10 ? 'Hora 10: la mejor en el estudio' : h === 11 ? 'Hora 11: la más débil en el estudio' : 'Hora ' + h]);
  return { ch, sig };
}
function renderGuia() {
  const box = $('guia'); if (!box) return; const G = guiaCalc(), px = S.last.p;
  const head = el('div', 'gh'); head.append(el('b', null, 'GUÍA · RUPTURA + RETESTEO · ' + S.tk), el('span', 'small muted', 'ciclo de 15 min · desde 9:45'));
  const out = [head], fase = (cls, t) => out.push(el('div', 'fase ' + cls, t));
  const aviso = el('div', 'aviso', 'Guía educativa: describe un escenario y sus condiciones, no es una orden ni una recomendación personalizada. Ventaja medida pequeña (17 días) y sin incluir spread ni comisión de la opción. Tú decides y gestionas tu riesgo.');
  if (G.fase === 'sin') { fase('wait', 'ESPERANDO DATOS'); out.push(el('div', 'small muted', G.txt), aviso); box.replaceChildren(...out); return; }
  const lado = (e) => (e.up ? 'CALL' : 'PUT'), cls = (e) => (e.up ? 'up' : 'down'), ref = (m) => '$' + f2(m);
  if (!G.hoy) fase('wait', 'FUERA DE SESIÓN');
  else if (G.mnow < GUIA.DESDE) { fase('wait', 'APERTURA: OBSERVAR'); out.push(el('div', 'small', 'No se opera la apertura con esta guía. La vela de 9:30–9:45 marca el rango de apertura' + (G.o15 ? ': máximo ' + ref(G.o15.h) + ' · mínimo ' + ref(G.o15.l) : '') + '. La guía empieza a las 9:45.')); }
  else if (G.mnow >= GUIA.HASTA && !G.vivo) fase('wait', 'ÚLTIMOS 15 MIN: SIN ESCENARIOS NUEVOS');
  if (G.hoy && G.mnow >= GUIA.DESDE && G.mnow < 960) {
    const mc = G.mnow - G.ciclo, bar = el('div', 'ciclo'), i = el('i'); i.style.width = ((mc + 1) / 15) * 100 + '%'; bar.append(i);
    out.push(el('div', 'small muted', 'Ciclo ' + hm(G.ciclo) + '–' + hm(G.ciclo + 15) + ' · minuto ' + (mc + 1) + ' de 15' + (G.p15 ? ' · precios que dejó la vela de 15m anterior: máx. ' + ref(G.p15.h) + ' · mín. ' + ref(G.p15.l) : '')), bar);
    const e = G.vivo;
    if (!e) { if (G.mnow < GUIA.HASTA) fase('wait', 'SIN ESCENARIO'); out.push(el('div', 'small muted', 'Esperando que una vela de 3 min cierre sobre el máximo (CALL) o bajo el mínimo (PUT) de la vela de 15 min anterior.')); }
    else {
      const ctx = guiaContexto(e, G), p = el('div', 'pasos'), paso = (c, t) => p.append(el('div', c, t));
      paso('ok', '① Ruptura ' + (e.fuerte ? 'FUERTE' : 'normal') + ' ' + lado(e) + ' ' + hm(e.fin) + ': vela de 3m cerró ' + (e.up ? 'sobre ' : 'bajo ') + ref(e.lvl) + (e.fuera ? ' · fuera de Bollinger' : ' · dentro de Bollinger') + (e.rv != null ? ' · volumen ' + e.rv.toFixed(1) + '×' : ''));
      if (e.estado === 'espera') { fase('warn', 'ESPERA EL RETESTEO · ' + lado(e)); paso('act', '② Esperando que el precio vuelva a ' + ref(e.lvl) + '–' + ref(e.up ? e.lvl + GUIA.TOCA * e.A : e.lvl - GUIA.TOCA * e.A) + ' y aguante (hasta las ' + hm(e.fin + GUIA.ESPERA) + '). No perseguir el precio.'); }
      else {
        fase(cls(e), 'ESCENARIO ' + lado(e) + ' ACTIVO');
        paso('ok', '② Retesteo aguantó en ' + ref(e.ent) + ' (' + hm(e.tEnt) + ')');
        paso(e.res === 'obj1' ? 'ok' : 'act', '③ ' + (e.res === 'obj1' ? 'Ya tocó +0.5 ATR. ' : '') + 'Movimiento esperado dentro de 15 min (hasta ' + hm(Math.min(e.tEnt + GUIA.VENT, 960)) + ')');
        const s = e.up ? 1 : -1, r = el('div', 'refs');
        r.append(el('div', null, 'Ref. +0.5 ATR: ' + ref(e.ent + s * GUIA.OBJ1 * e.A)), el('div', null, 'Ref. +1 ATR: ' + ref(e.ent + s * GUIA.OBJ2 * e.A)),
          el('div', 'down', 'Se invalida: ' + ref(e.ent - s * GUIA.STOP * e.A)), el('div', null, ctx.sig ? 'Siguiente nivel: ' + ref(ctx.sig.k) + ' ' + ctx.sig.name : 'Sin nivel cercano'));
        p.append(r);
      }
      out.push(p);
      const c = el('div', 'chk'); for (const [ok, t] of ctx.ch) c.append(el('span', ok ? 'si' : 'no', (ok ? '✓ ' : '✗ ') + t)); out.push(c);
      out.push(el('div', 'small muted', 'Historial del escenario (' + (e.fuerte ? 'ruptura fuerte' : 'ruptura normal') + ' + retesteo, 17 días, 15 tickers): ' + GUIA_HIST[e.fuerte ? 'fuerte' : 'normal'] + '.'));
    }
  }
  const fin = G.evs.filter((e) => e !== G.vivo).slice(-4).reverse();
  if (fin.length) { const h = el('div', 'hoy'); h.append(el('b', null, 'Repaso de hoy (para aprender, no son señales)'));
    const tx = { fallida: 'ruptura fallida (volvió antes del retesteo)', sin_retesteo: 'no hubo retesteo', obj2: 'llegó a +1 ATR', obj1_fin: 'llegó a +0.5 ATR', invalidado: 'se invalidó', tiempo: 'sin movimiento en 15 min' };
    for (const e of fin) h.append(el('div', null, hm(e.fin) + ' · ' + lado(e) + ' ' + (e.fuerte ? 'fuerte' : 'normal') + ' en ' + ref(e.lvl) + ' → ' + (tx[e.res || e.estado] || e.estado)));
    out.push(h); }
  out.push(aviso); box.replaceChildren(...out);
  // narración: solo cambios de fase, en tono de guía
  const e = G.vivo; if (e && S.guiaVista !== e.ciclo + '|' + e.up + '|' + e.estado) { S.guiaVista = e.ciclo + '|' + e.up + '|' + e.estado;
    if (e.estado === 'espera') say('GUÍA · RUPTURA ' + lado(e), S.tk + ': ruptura ' + (e.fuerte ? 'fuerte ' : '') + 'del ' + (e.up ? 'máximo' : 'mínimo') + ' de quince minutos en ' + f2(e.lvl) + '. La guía espera el retesteo; no perseguir el precio.', 'guia' + S.guiaVista, 1);
    else if (e.estado === 'activo') say('GUÍA · RETESTEO ' + lado(e), S.tk + ': el retesteo de ' + f2(e.lvl) + ' aguantó. Escenario ' + lado(e) + ' activo como guía, con referencia de medio ATR y se invalida en ' + f2(e.up ? e.ent - GUIA.STOP * e.A : e.ent + GUIA.STOP * e.A) + '.', 'guia' + S.guiaVista, 1); }
}
function guiaTexto() {
  const G = guiaCalc(), e = G.vivo; if (!e) return 'Guía: sin escenario de ruptura y retesteo en este momento. ';
  return 'Guía: ' + (e.estado === 'espera' ? 'ruptura ' + (e.up ? 'CALL' : 'PUT') + ' en ' + f2(e.lvl) + ', esperando el retesteo. ' : 'escenario ' + (e.up ? 'CALL' : 'PUT') + ' activo tras el retesteo de ' + f2(e.lvl) + '. ');
}
"""

HTML_CAMBIOS = [
    ("</style>", CSS),
    ('<section class="wins" id="wins" aria-label="Veredicto CALL o PUT por horizonte"></section>',
     '<section class="card" id="guia" aria-label="Guía educativa de ruptura y retesteo"></section>\n'
     '<section class="wins" id="wins" style="display:none" aria-hidden="true"></section>'),
    # sin narración de "veredicto bloqueado" ni GANADA/PERDIDA (lógica tipo Polymarket)
    ("C.lock = { side: lead, p: pl, at: now }; say(S.tk + ' · ' + lado(lead === 'UP') + ' ' + WCORTO[W].toUpperCase(), S.tk + ': veredicto ' + lado(lead === 'UP') + ' para la vela de ' + WNOM[W] + ', con ' + Math.round(pl * 100) + ' por ciento. Apertura de la vela ' + f2(C.target) + '.', 'lock' + W + st, 1); }",
     "C.lock = { side: lead, p: pl, at: now }; }"),
    ("if (C.lock) flash(W, res); }", "}"),
    ("  if (C5 && C5.p != null && S.last.p != null) opts.push(['VELA DE 15 MIN',", "  if (false && C5 && C5.p != null && S.last.p != null) opts.push(['VELA DE 15 MIN',"),
    ("  const C60 = S.cur[60]; if (C60 && C60.p != null && S.last.p != null) opts.push(['VELA DE 1 HORA',", "  const C60 = S.cur[60]; if (false && C60 && C60.p != null && S.last.p != null) opts.push(['VELA DE 1 HORA',"),
    ("let x = v.length ? 'Veredicto: ' + v.join('; ') + '. ' : '';", "let x = guiaTexto();"),
    # funciones nuevas y pintado en cada ciclo
    ("// ---------- gráfico ----------\nfunction draw() {", JS + "\n// ---------- gráfico ----------\nfunction draw() {"),
    ("try { renderMapa(); } catch (e) {", "try { renderGuia(); } catch (e) { const g = $('guia'); if (g) g.textContent = 'Guía: ' + ((e && e.message) || 'error'); } try { renderMapa(); } catch (e) {"),
    # línea del nivel de la ruptura en el gráfico
    ("['put', 'Put Wall', lv.put, 'var(--down)', '7 5']].filter(",
     "['put', 'Put Wall', lv.put, 'var(--down)', '7 5'], ...(() => { try { const e = guiaCalc().vivo; return e ? [['gr', (e.estado === 'espera' ? 'Retesteo ' : 'Nivel ') + (e.up ? 'CALL' : 'PUT'), e.lvl, e.up ? 'var(--up)' : 'var(--down)', '6 2']] : []; } catch (x) { return []; } })()].filter("),
]

PY_CAMBIOS = [
    ('      CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);\n',
     '      CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);\n'
     '      CREATE TABLE IF NOT EXISTS barras_v(tk TEXT, t INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, PRIMARY KEY(tk, t));\n'),
    ("# ---------------------------------------------------------------- matemáticas",
     '''# guia-retesteo v1: velas de 1 min CON volumen (Webull vía servicio datos), una vez al día tras el cierre, para los estudios
DATOS_URL = os.environ.get("DATOS_URL", "http://datos:8000/tool")
TKS_VOL = ["SPY", "QQQ", "IWM", "TSLA", "NVDA", "SPCX", "AAPL", "AMZN", "GOOGL", "MSFT", "META", "AMD", "MRVL", "MSTR", "PLTR", "MU"]


def archivar_volumen():
    db = propia()
    try:
        hoy = datetime.now(ET).strftime("%Y-%m-%d")
        if kv_get(db, "vol_dia") == hoy:
            return
        n = 0
        for tk in TKS_VOL:
            cuerpo = json.dumps({"tool": "get_stock_bars", "args": {"symbols": [tk], "category": "US_STOCK", "timespan": "M1",
                                                                   "count": 1000, "trading_sessions": "RTH"}}).encode()
            req = urllib.request.Request(DATOS_URL, data=cuerpo, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.loads(r.read())
            res = ((d.get("data") or {}).get("result") or []) if isinstance(d.get("data"), dict) else (d.get("data") or [])
            for x in res:
                if x.get("symbol") != tk:
                    continue
                for b in x.get("result") or []:
                    t = int(datetime.fromisoformat(b["time"].replace("+0000", "+00:00")).timestamp() * 1000)
                    db.execute("INSERT OR REPLACE INTO barras_v VALUES(?,?,?,?,?,?,?)",
                               (tk, t, float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"]), float(b["volume"])))
                    n += 1
            time.sleep(1)
        kv_set(db, "vol_dia", hoy)
        db.commit()
        log(f"volumen archivado: {n} velas")
    finally:
        db.close()


# ---------------------------------------------------------------- matemáticas'''),
    ("        ahora = datetime.now(ET)\n        hoy = ahora.strftime(\"%Y-%m-%d\")\n        tocaria = ",
     "        ahora = datetime.now(ET)\n        hoy = ahora.strftime(\"%Y-%m-%d\")\n"
     "        if ahora.hour * 60 + ahora.minute >= 16 * 60 + 10 and info_dia(hoy) is not None:  # guia-retesteo v1\n"
     "            try:\n                archivar_volumen()\n            except Exception as e:\n                error(f\"volumen: {e}\")\n"
     "        tocaria = "),
]


def aplicar(ruta, cambios, es_py):
    t = ruta.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios:", ruta.name, "ya tiene", MARCA)
        return True
    for ref, nuevo in cambios:
        n = t.count(ref)
        if n != 1:
            print(f"ABORTO en {ruta.name}: la referencia aparece {n} veces: {ref[:80]!r}")
            return False
        t = t.replace(ref, nuevo)
    if es_py:
        ast.parse(t)
    ruta.write_text(t, encoding="utf-8")
    print("aplicado:", ruta)
    return True


if __name__ == "__main__":
    ok = aplicar(HTML, HTML_CAMBIOS, False) and aplicar(PY, PY_CAMBIOS, True)
    sys.exit(0 if ok else 1)
