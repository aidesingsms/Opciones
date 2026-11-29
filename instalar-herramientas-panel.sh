#!/usr/bin/env bash
# Herramientas de información del 17-nov para opciones.aidesing.com (NO cambia la lógica de los gatillos):
# mapa 1 h / 4 h + sesgo intradía, OI verificado y fuerza del imán, vacíos de gamma, calidad del mapa,
# Lectura del momento (invalidación, próxima referencia, probabilidad a 10 min, absorción).
# Respaldo automático; si la revisión de JavaScript falla, deja el panel como estaba.
set -euo pipefail
cd /opt/opciones || { echo "ERROR: no existe /opt/opciones"; exit 1; }
F=app/private/index.html; [ -f "$F" ] || { echo "ERROR: no encuentro $F"; exit 1; }
TS=$(date +%s); cp "$F" "$F.bak.$TS"; echo "== 1. Respaldo: $F.bak.$TS"

echo "== 2. Agregar herramientas =="
cat > /tmp/port_herr.py <<'PORTEOF'
"""Agrega al panel del VPS las herramientas de información del 17-nov (sin tocar la lógica de gatillos).
Uso: python3 port.py index.html  (escribe en el mismo archivo; idempotente)"""
import sys, re
p = sys.argv[1]; s = open(p, encoding="utf-8").read()
if "function lecturaOf(" in s:
    print("index.html ya tenía las herramientas: sin cambios"); sys.exit(0)
def rep(old, new, n=1, what=""):
    global s
    c = s.count(old)
    assert c == n, "ancla no encontrada (%s): %d" % (what or old[:60], c)
    s = s.replace(old, new)

# 1. CSS y contenedor de la Lectura del momento
rep("  .vt { display: flex; gap: 18px; }\n",
    "  .vt { display: flex; gap: 18px; }\n  .lect { display: grid; gap: 10px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 15rem), 1fr)); }\n", what="css")
rep('    <div class="confrow" id="conf" style="margin-top:10px"></div>\n',
    '    <div class="confrow" id="conf" style="margin-top:10px"></div>\n    <div class="lect" id="lect" style="margin-top:10px"></div>\n', what="html lect")
rep('<p class="note">Estructura por los dos últimos máximos y mínimos de swing',
    '<p class="note">Temporalidades: 15 min, 1 h, 4 h (dos bloques por sesión: 9:30–13:30 y 13:30–16:00 ET), diario y semanal; solo velas cerradas. Distancias al máximo/mínimo en ATR 14 de esa temporalidad. Sesgo intradía: pivotes de 5 y 15 min más la tendencia de 1 h como contexto. Estructura por los dos últimos máximos y mínimos de swing', what="nota mapa")

# 2. Mapa estructural 1 h / 4 h + sesgo intradía (solo pantalla: el motor no los carga)
rep("""    return mem('mtf', tk, dver(tk) + '|' + (S.dly[tk] ? S.dly[tk].at : 0), () => ({ m15: tfStats(bars15(tk)), d1: tfStats(dailyClosed(tk)), w1: tfStats(weekly(tk)) }));
  }
""", """    return mem('mtf', tk, dver(tk) + '|' + (S.dly[tk] ? S.dly[tk].at : 0) + '|' + h1Ver(tk), () => ({ m15: tfStats(bars15(tk)), h1: tfStats(h1Closed(tk)), h4: tfStats(h4Closed(tk)), d1: tfStats(dailyClosed(tk)), w1: tfStats(weekly(tk)) }));
  }
  // ---------- 1 h and 4 h bars for the structure map (display only; IBKR, Webull M60 as fallback; BTC uses its own 1 h series) ----------
  const HB1 = {};
  const h1Ver = (tk) => (tk === 'BTC' ? (BSW.at1 || 0) + '|' + ((BSW.h1 && BSW.h1.length) || 0) : HB1[tk] ? HB1[tk].at + '|' + HB1[tk].rows.length : 0);
  const wbRowsH = (r, tk) => { const x = ((r && (r.result || r.data)) || []).find((y) => y.symbol === tk); return ((x && x.result) || []).map((b) => ({ t: Date.parse(b.time), o: +b.open, h: +b.high, l: +b.low, c: +b.close, v: +b.volume || 0 })); };
  async function loadH1(tk) {
    if (!mcp || window.__MOTOR || CRYPTO.has(tk) || !CID[tk]) return;
    const c = HB1[tk]; if (c && (c.loading || Date.now() - c.at < 600000)) return;
    HB1[tk] = { ...(c || { rows: [] }), loading: true, at: (c && c.at) || 0 };
    const rth = (r) => isFinite(r.t) && r.c != null && etMin(r.t) >= 570 && etMin(r.t) < 960;
    try {
      const a = await ibCall('get_price_history', { contract_id: CID[tk], security_type: 'STK', step: 'ONE_HOUR', step_count: 400, outside_rth: false });
      const rows = a.time.map((t, i) => ({ t: Date.parse(t), o: a.open[i], h: a.high[i], l: a.low[i], c: a.close[i], v: Number(a.volume[i]) || 0 })).filter(rth);
      if (rows.length < 20) throw { message: 'pocas velas de 1 h' };
      HB1[tk] = { at: Date.now(), rows, src: 'IBKR' };
    } catch (e) {
      try {
        const rows = wbRowsH(payload(await mcp.callTool(WB, 'get_stock_bars', { symbols: [tk], category: 'US_STOCK', timespan: 'M60', count: 400, trading_sessions: 'RTH' })), tk).filter(rth).sort((p, q) => p.t - q.t);
        if (rows.length < 20) throw e;
        HB1[tk] = { at: Date.now(), rows, src: 'Webull' };
      } catch (e2) { HB1[tk] = { ...(c || { rows: [] }), loading: false, at: Date.now() - 480000, err: 'Velas de 1 h no disponibles (' + ((e2 && e2.message) || (e && e.message) || 'error') + ')' }; }
    }
    if (tk === S.sel) { try { renderMtf(); renderLectura(); } catch (err) {} }
  }
  function h1Rows(tk) { const R = tk === 'BTC' ? BSW.h1 : HB1[tk] ? HB1[tk].rows : []; return (R || []).map((r) => ({ ...r, t: typeof r.t === 'number' ? r.t : Date.parse(r.t) })); }
  function h1Closed(tk) { const now = Date.now(); return h1Rows(tk).filter((r) => r.t + 3600000 <= now); }
  // 4 h: crypto on the UTC 4 h grid; stocks two blocks per session (9:30–13:30 and 13:30–16:00 ET). The current block is left out.
  function h4Closed(tk) {
    const R = h1Rows(tk); if (!R.length) return [];
    const key = (t) => (CRYPTO.has(tk) ? String(Math.floor(t / 14400000)) : etDay(t) + (etMin(t) < 810 ? 'a' : 'b'));
    const cur = key(Date.now()), open = !CRYPTO.has(tk) && phaseNow().p !== 'CERRADO', map = new Map();
    for (const r of R) { const k = key(r.t), b = map.get(k); if (!b) map.set(k, { k, t: r.t, o: r.o, h: r.h, l: r.l, c: r.c, v: r.v }); else { b.h = Math.max(b.h, r.h); b.l = Math.min(b.l, r.l); b.c = r.c; b.v += r.v; } }
    return [...map.values()].sort((a, b) => a.t - b.t).filter((b) => b.k !== cur || (!CRYPTO.has(tk) && !open && etDay(Date.now()) === b.k.slice(0, 10) && etMin(Date.now()) >= 960));
  }
  function bars5(tk) {
    const raw = S.raw[tk]; if (!raw) return [];
    const map = new Map();
    for (const r of raw) { const k = Math.floor(Date.parse(r.t) / 300000), b = map.get(k); if (!b) map.set(k, { k, o: r.o, h: r.h, l: r.l, c: r.c, v: r.v }); else { b.h = Math.max(b.h, r.h); b.l = Math.min(b.l, r.l); b.c = r.c; b.v += r.v; } }
    return [...map.values()].sort((a, b) => a.k - b.k).filter((b) => Date.now() >= (b.k + 1) * 300000);
  }
  // Intraday bias: 5 min and 15 min pivots (structure) plus the 1 h trend as context. Transition when 5 min and 15 min disagree.
  function sesgoOf(tk) {
    return mem('sesgo', tk, dver(tk) + '|' + h1Ver(tk), () => {
      const s5 = tfStats(bars5(tk)), M = mtfOf(tk), s15 = M.m15, h1 = M.h1;
      const v = (x) => (!x ? 0 : x.struct === 'ALCISTA' ? 1 : x.struct === 'BAJISTA' ? -1 : 0);
      const ctx = h1 ? (h1.trend === 'CALL' ? 1 : -1) * (h1.adx >= 20 ? 1 : 0.5) : 0, sc = v(s5) + v(s15) + ctx;
      const side = sc >= 1.5 ? 'CALL' : sc <= -1.5 ? 'PUT' : 'MIXTO';
      const trans = s5 && s15 && v(s5) !== v(s15);
      return { s5, s15, h1, sc, side, trans, note: trans ? 'transición: 5 min ' + (s5.struct || '—').toLowerCase() + ' contra 15 min ' + (s15.struct || '—').toLowerCase() : side === 'MIXTO' ? 'sin dirección clara' : 'pivotes alineados ' + side };
    });
  }
""", what="mtfOf")

# 3. Fuerza de niveles, imán /100 y vacíos
rep("""      return { k, score: Math.round(sc), level: lvl(sc), callOI: x.callOI, putOI: x.putOI, callPct: Math.round((x.callOI / tot) * 100), dist: (k - spot) / spot };""",
    """      const oi = call ? x.callOI : x.putOI, ver = oi >= 0.25 * (call ? mxCOI : mxPOI) && share >= 0.5;
      return { k, score: Math.round(sc), level: lvl(sc), callOI: x.callOI, putOI: x.putOI, callPct: Math.round((x.callOI / tot) * 100), dist: (k - spot) / spot, ver };""", what="wall ver")
rep("""      magnet: pos ? { k: pos.strike, net: pos.netGex, dist: (pos.strike - spot) / spot } : null, up: barrier(true), dn: barrier(false), spot };
  }
""", """      magnet: pos ? { k: pos.strike, net: pos.netGex, dist: (pos.strike - spot) / spot, score: Math.round((Math.abs(pos.netGex) / mxNet) * 100) } : null, up: barrier(true), dn: barrier(false), spot, voids: gexVoids(st, spot) };
  }
  // Gamma voids: the first run (2+ strikes) above and below price, within ±2.5%, where |net GEX| is under 12% of the
  // largest node in that window. Price tends to travel fast through them. Intensity = how empty the run is (100 = no gamma).
  function gexVoids(st, spot) {
    const w = st.filter((x) => Math.abs(x.strike - spot) / spot <= 0.025).sort((a, b) => a.strike - b.strike);
    const mx = d3.max(w, (x) => Math.abs(x.netGex)) || 0; if (w.length < 4 || !mx) return { up: null, dn: null };
    const upA = w.filter((x) => x.strike > spot), dnA = w.filter((x) => x.strike < spot).reverse();
    const run = (arr) => {
      let cur = [];
      for (const x of arr) {
        if (Math.abs(x.netGex) < 0.12 * mx) cur.push(x);
        else if (cur.length >= 2) break; else cur = [];
      }
      if (cur.length < 2) return null;
      const ks = cur.map((x) => x.strike), lo = d3.min(ks), hi = d3.max(ks), m = d3.mean(cur, (x) => Math.abs(x.netGex));
      return { lo, hi, score: Math.round(100 * (1 - m / mx)), dist: ((arr === upA ? lo : hi) - spot) / spot };
    };
    return { up: run(upA), dn: run(dnA) };
  }
""", what="magnet")

rep("  function renderSelExtras() { renderSignalCards(); renderVolTiles(); renderMtf(); renderGexLevels(); }",
    "  function renderSelExtras() { renderSignalCards(); renderVolTiles(); renderMtf(); renderGexLevels(); try { renderLectura(); } catch (e) {} }", what="renderSelExtras")

# 4. renderMtf: tarjetas 1 h / 4 h y Sesgo intradía
rep("""    const cards = [['15 minutos', M.m15, 'Velas de IBKR (2 días)'], ['Diario',""",
    """    const hw = tk === 'BTC' ? (BSW.err || 'Cargando velas de 1 h…') : HB1[tk] && HB1[tk].err ? HB1[tk].err : 'Cargando velas de 1 h…';
    const cards = [['15 minutos', M.m15, 'Velas de IBKR (2 días)'], ['1 hora', M.h1, hw], ['4 horas', M.h4, hw], ['Diario',""", what="cards")
rep("""    const n = nC + nP;
    $('mtfsum').textContent = n ? 'Alineación: ' + (nC >= nP ? nC + '/' + n + ' CALL' : nP + '/' + n + ' PUT') + (n === 3 && (nC === 3 || nP === 3) ? ' · las tres temporalidades de acuerdo' : '') : '—';""",
    """    { const B = sesgoOf(tk), c = el('div', 'mtfc'), hd = el('div', 'sighd');
      hd.append(el('b', null, 'Sesgo intradía'), el('span', 'pill ' + (B.side === 'CALL' ? 'ok' : B.side === 'PUT' ? 'bad' : 'wait'), B.side));
      const g = el('div', 'siggrid'), nm = (x) => (x ? x.struct : '—');
      for (const [l, v, cl] of [['Pivotes 5 min', nm(B.s5), B.s5 && B.s5.struct === 'ALCISTA' ? 'up' : B.s5 && B.s5.struct === 'BAJISTA' ? 'down' : ''], ['Pivotes 15 min', nm(B.s15), B.s15 && B.s15.struct === 'ALCISTA' ? 'up' : B.s15 && B.s15.struct === 'BAJISTA' ? 'down' : ''], ['Contexto 1 h', B.h1 ? B.h1.trend + ' · ADX ' + B.h1.adx.toFixed(0) : '—', B.h1 ? (B.h1.trend === 'CALL' ? 'up' : 'down') : ''], ['Puntaje', d3.format('+.1f')(B.sc), '']]) { const d = el('div'); d.append(el('div', 'small muted', l), el('div', 'num ' + cl, v)); g.append(d); }
      c.append(hd, g, el('div', 'small ' + (B.trans ? 'warn' : 'muted'), B.note)); box.append(c); }
    const n = nC + nP;
    $('mtfsum').textContent = n ? 'Alineación: ' + (nC >= nP ? nC + '/' + n + ' CALL' : nP + '/' + n + ' PUT') + (n >= 3 && (nC === n || nP === n) ? ' · todas las temporalidades de acuerdo' : '') : '—';""", what="mtfsum")

# 5. renderGexLevels: OI verificado, fuerza del imán, vacíos y calidad del mapa
i = s.index("    const w = L.call; card('Call Wall'"); j = s.index("    const u = L.up, d = L.dn;", i)
s = s[:i] + """    const vt = (x) => (x.ver ? 'OI verificado: defensa probable' : 'OI débil: defensa no verificable');
    const w = L.call; card('Call Wall', w && w.k, 'gc', w ? ['Fuerza ' + w.score + '/100 · ' + w.level + ' · ' + vt(w), 'OI CALL ' + d3.format(',')(w.callOI) + ' (' + w.callPct + '%) · PUT ' + d3.format(',')(w.putOI), 'Distancia ' + pc(w.dist)] : ['Sin muro arriba'], w && w.score);
    const p = L.put; card('Put Wall', p && p.k, 'gp', p ? ['Fuerza ' + p.score + '/100 · ' + p.level + ' · ' + vt(p), 'OI PUT ' + d3.format(',')(p.putOI) + ' (' + (100 - p.callPct) + '%) · CALL ' + d3.format(',')(p.callOI), 'Distancia ' + pc(p.dist)] : ['Sin muro abajo'], p && p.score);
    const m = L.magnet; card('Imán principal', m && m.k, 'gm', m ? ['Fuerza ' + m.score + '/100 · GEX neto ' + money(m.net) + (m.net > 0 ? ' · atrae y frena el precio' : ' · zona de aceleración'), 'Distancia ' + pc(m.dist)] : ['—'], m && m.score);
""" + s[j:]
rep("""'Abajo: —'], null);
  }
  function renderExpTabs() {""", """'Abajo: —'], null);
    const V = L.voids || {}, vz = (z) => (z ? (z.lo === z.hi ? f2(z.lo) : f2(z.lo) + '–' + f2(z.hi)) + ' · intensidad ' + z.score + '/100 · ' + pc(z.dist) : '—');
    card('Vacíos de gamma', null, 'gm', ['Superior: ' + vz(V.up), 'Inferior: ' + vz(V.dn), 'Sin gamma que frene: si el precio entra, suele correr hasta el siguiente nodo'], null);
    const Q = mapQuality(S.sel);
    if (Q) { const q = el('div', 'small ' + (Q.label === 'COMPLETA' ? 'up' : Q.label === 'PARCIAL' ? 'warn' : 'down')); q.style.gridColumn = '1 / -1'; q.textContent = 'Calidad del mapa: ' + Q.label + ' · ' + Q.parts.join(' · '); box.append(q); }
  }
  // How complete and fresh the GEX map is: contracts with OI and IV, strikes near price with OI, age of the GEX and of the price.
  function mapQuality(tk) {
    const G = S.gex[tk]; if (!G || !G.legs || !G.strikes) return null;
    const n = G.legs.length, ok = G.legs.filter((r) => r.oi > 0 && r.iv > 0.01).length, spot = (S.tech[tk] && S.tech[tk].price) || G.sum.spot;
    const near = G.strikes.filter((x) => Math.abs(x.strike - spot) / spot <= 0.02), nearOk = near.filter((x) => x.callOI + x.putOI > 0).length;
    const age = S.gexAt[tk] ? (Date.now() - S.gexAt[tk]) / 60000 : null, Lv = S.live[tk], pa = Lv && isFinite(Lv.at) ? (Date.now() - Lv.at) / 1000 : null;
    const cov = n ? ok / n : 0, nc = near.length ? nearOk / near.length : 0, live = CRYPTO.has(tk) || phaseNow().p !== 'CERRADO';
    const label = cov >= 0.8 && nc >= 0.8 && (age == null || age <= 10 || !live) ? 'COMPLETA' : cov >= 0.5 && nc >= 0.5 && (age == null || age <= 30 || !live) ? 'PARCIAL' : 'INCOMPLETA';
    const parts = [ok + '/' + n + ' contratos con OI e IV', nearOk + '/' + near.length + ' strikes a ±2% con OI', age == null ? 'GEX sin hora' : 'GEX hace ' + Math.round(age) + ' min'];
    if (pa != null) parts.push('precio hace ' + (pa < 10 ? pa.toFixed(1) : Math.round(pa)) + ' s');
    if (S.gexSrc[tk]) parts.push(S.gexSrc[tk]);
    return { label, cov, nc, age, pa, parts };
  }

  // ---------- Lectura del momento: bias, next references, close invalidation, 10-min odds and absorption (display only) ----------
  function refLevels(tk) {
    const out = [], add = (k, name) => { if (k != null && isFinite(k)) out.push({ k, name }); };
    const L = gexLevels(tk), g = gexOf(tk), M = mtfOf(tk), dr = dayRange(tk);
    if (L) {
      if (L.call) add(L.call.k, 'Call Wall'); if (L.put) add(L.put.k, 'Put Wall'); if (L.magnet) add(L.magnet.k, 'Imán');
      if (L.up) add(L.up.k, 'Barrera ↑'); if (L.dn) add(L.dn.k, 'Barrera ↓');
      if (L.voids && L.voids.up) add(L.voids.up.lo, 'Inicio vacío superior'); if (L.voids && L.voids.dn) add(L.voids.dn.hi, 'Inicio vacío inferior');
    }
    add(g.flip, 'Flip gamma');
    if (M.m15) { add(M.m15.swingH, 'Máx. swing 15 min'); add(M.m15.swingL, 'Mín. swing 15 min'); }
    if (M.h1) { add(M.h1.swingH, 'Máx. swing 1 h'); add(M.h1.swingL, 'Mín. swing 1 h'); }
    if (dr) { add(dr.hi, 'Máximo del día'); add(dr.lo, 'Mínimo del día'); }
    return out;
  }
  function absorptionOf(tk) {
    const A = atr3(tk);
    if (CRYPTO.has(tk)) {
      const d = cdcDelta(), raw = S.raw[tk]; if (!d || !d.m15 || !raw || raw.length < 16 || !A) return null;
      const mv = (raw[raw.length - 1].c - raw[raw.length - 16].c) / A, r = d.m15.r;
      if (r >= 0.6 && mv <= 0.2) return { type: 'VENDEDORA', note: 'compradores agresivos ' + d3.format('.0%')(r) + ' y el precio no sube (' + d3.format('+.1f')(mv) + ' ATR)' };
      if (r <= 0.4 && mv >= -0.2) return { type: 'COMPRADORA', note: 'vendedores agresivos ' + d3.format('.0%')(1 - r) + ' y el precio no baja (' + d3.format('+.1f')(mv) + ' ATR)' };
      return { type: null, note: 'sin absorción: agresores ' + d3.format('.0%')(r) + ' compra, precio ' + d3.format('+.1f')(mv) + ' ATR en 15 min' };
    }
    const raw = S.raw[tk]; if (!raw || raw.length < 16 || !A) return null;
    const w = raw.slice(-15), vol = d3.sum(w, (r) => r.v) || 1;
    const dl = d3.sum(w, (r) => { const rg = r.h - r.l; return rg > 0 ? (r.v * ((r.c - r.l) - (r.h - r.c))) / rg : 0; }) / vol;
    const mv = (w[w.length - 1].c - raw[raw.length - 16].c) / A;
    const avg = d3.mean(raw.slice(-75, -15), (r) => r.v) || 0, rv = avg ? vol / 15 / avg : 1;
    if (rv >= 1.2 && dl >= 0.25 && mv <= 0.2) return { type: 'VENDEDORA', note: 'presión compradora ' + d3.format('+.0%')(dl) + ' con volumen ' + rv.toFixed(1) + '× y el precio no avanza (' + d3.format('+.1f')(mv) + ' ATR): alguien vende en la subida' };
    if (rv >= 1.2 && dl <= -0.25 && mv >= -0.2) return { type: 'COMPRADORA', note: 'presión vendedora ' + d3.format('+.0%')(dl) + ' con volumen ' + rv.toFixed(1) + '× y el precio no cae (' + d3.format('+.1f')(mv) + ' ATR): alguien compra en la bajada' };
    return { type: null, note: 'sin absorción · presión 15 min ' + d3.format('+.0%')(dl) + ', volumen ' + rv.toFixed(1) + '×, precio ' + d3.format('+.1f')(mv) + ' ATR' };
  }
  function lecturaOf(tk) {
    const t = S.tech[tk]; if (!t) return null;
    const px = t.price, B = sesgoOf(tk), f = flowView(tk), fd = flipDist(tk), rn = regimeNow(tk), ab = absorptionOf(tk), why = [];
    let sc = 0;
    if (B.side !== 'MIXTO') { sc += B.side === 'CALL' ? 1 : -1; why.push('pivotes ' + B.side); } else why.push(B.note);
    if (f.bias !== 'MIXTO') { sc += f.bias === 'COMPRADOR' ? 1 : -1; why.push('flujo ' + f.bias.toLowerCase()); }
    if (fd) { sc += fd.above ? 0.5 : -0.5; why.push('precio ' + (fd.above ? 'sobre' : 'bajo') + ' el flip'); }
    if (t.vwap != null) { sc += px >= t.vwap ? 0.5 : -0.5; why.push((px >= t.vwap ? 'sobre' : 'bajo') + ' VWAP'); }
    if (ab && ab.type) { sc += ab.type === 'COMPRADORA' ? 0.5 : -0.5; why.push('absorción ' + ab.type.toLowerCase()); }
    const side = sc >= 2 ? 'CALL' : sc <= -2 ? 'PUT' : 'ESPERAR';
    const R = refLevels(tk), eps = px * 0.0005;
    const up = R.filter((r) => r.k > px + eps).sort((a, b) => a.k - b.k)[0] || null, dn = R.filter((r) => r.k < px - eps).sort((a, b) => b.k - a.k)[0] || null;
    const sg = sigmaOf(tk), sd = sg && sg.s ? (sg.s / Math.sqrt(CRYPTO.has(tk) ? 365 : 252)) * Math.sqrt(10 / (CRYPTO.has(tk) ? 1440 : 390)) : null;
    const tp = (k) => (sd && k ? Math.min(1, 2 * (1 - Phi(Math.abs(Math.log(k / px)) / sd))) : null);
    let first = null; if (up && dn) { const du = Math.log(up.k / px), dd = Math.log(px / dn.k); first = { up: dd / (du + dd), dn: du / (du + dd) }; }
    const inv = side === 'CALL' ? (dn ? 'Cierre de 15 min debajo de ' + f2(dn.k) + ' (' + dn.name + ') invalida' : '—') : side === 'PUT' ? (up ? 'Cierre de 15 min encima de ' + f2(up.k) + ' (' + up.name + ') invalida' : '—') : 'Sin sesgo: espera cierre de 15 min ' + (up ? 'sobre ' + f2(up.k) : '') + (up && dn ? ' o ' : '') + (dn ? 'bajo ' + f2(dn.k) : '');
    return { tk, px, side, sc, why, up, dn, pUp: tp(up && up.k), pDn: tp(dn && dn.k), first, src: sg ? sg.src : null, inv, ab, rn, A: atr3(tk) };
  }
  function renderLectura() {
    const box = $('lect'); if (!box || window.__MOTOR) return; box.replaceChildren();
    const X = lecturaOf(S.sel);
    if (!X) { box.append(el('div', 'small muted', 'Lectura del momento: esperando precio…')); return; }
    const c1 = el('div', 'card2'), hd = el('div', 'sighd');
    hd.append(el('b', null, 'Lectura del momento · ' + X.tk), el('span', 'pill ' + (X.side === 'CALL' ? 'ok' : X.side === 'PUT' ? 'bad' : 'wait'), X.side === 'ESPERAR' ? 'ESPERAR' : 'SESGO ' + X.side));
    c1.append(hd, el('div', 'small muted', etFmt.format(new Date()) + ' ET · puntaje ' + d3.format('+.1f')(X.sc) + ' (±2 da sesgo) · solo informativo'), el('div', 'small', X.why.join(' · ')));
    if (X.rn && RG_TXT[X.rn.rg]) c1.append(el('div', 'small muted', 'Régimen ' + X.rn.rg + ': ' + RG_TXT[X.rn.rg]));
    c1.append(el('div', 'small ' + (X.side === 'ESPERAR' ? 'muted' : 'warn'), X.inv));
    const dist = (r) => (r ? f2(r.k) + ' · ' + r.name + ' · ' + d3.format('+.2f')(r.k - X.px) + (X.A ? ' (' + d3.format('+.1f')((r.k - X.px) / X.A) + ' ATR)' : '') : '—');
    const c2 = el('div', 'card2'); c2.append(el('div', 'small muted', 'Próxima referencia'));
    const g = el('div', 'siggrid');
    for (const [l, v, cl] of [['Arriba', dist(X.up), 'up'], ['Abajo', dist(X.dn), 'down']]) { const d = el('div'); d.append(el('div', 'small muted', l), el('div', 'num ' + cl, v)); g.append(d); }
    c2.append(g);
    const c3 = el('div', 'card2'); c3.append(el('div', 'small muted', 'Probabilidad a 10 min (' + (X.src || 'sin volatilidad') + ', sin tendencia)'));
    if (X.first) {
      const bar = el('div', 'fbar'); const fl = el('div', 'fcall'); fl.style.width = Math.round(X.first.up * 100) + '%'; bar.append(fl);
      c3.append(el('div', 'small', 'Llega primero: '), bar);
      const r = el('div', 'small'); r.append(el('span', 'up', 'CALL ' + pct(X.first.up) + ' a ' + f2(X.up.k)), el('span', 'muted', ' · '), el('span', 'down', 'PUT ' + pct(X.first.dn) + ' a ' + f2(X.dn.k))); c3.append(r);
    }
    c3.append(el('div', 'small muted', 'Tocar en 10 min: arriba ' + pct(X.pUp) + ' · abajo ' + pct(X.pDn)));
    const c4 = el('div', 'card2'); c4.append(el('div', 'small muted', 'Absorción (15 min)'));
    if (!X.ab) c4.append(el('div', 'small muted', 'Esperando velas…'));
    else { if (X.ab.type) c4.append(el('span', 'pill ' + (X.ab.type === 'COMPRADORA' ? 'ok' : 'bad'), 'ABSORCIÓN ' + X.ab.type)); c4.append(el('div', 'small ' + (X.ab.type ? '' : 'muted'), X.ab.note)); }
    box.append(c1, c2, c3, c4);
  }
  function renderExpTabs() {""", what="renderGexLevels fin")

# 6. Cargas: 1 h al cambiar de ticker y cada minuto; Lectura cada 15 s (solo pantallas)
rep("renderSelExtras(); renderHist(); renderNews(); renderInst(); loadDaily(tk); loadIv(tk);",
    "renderSelExtras(); renderHist(); renderNews(); renderInst(); loadDaily(tk); loadH1(tk); loadIv(tk);", what="sel change")
rep("""    loadDaily(S.sel); loadIv(S.sel);
    setInterval(() => { loadDaily(S.sel); loadIv(S.sel); }, 60000);""",
    """    loadDaily(S.sel); loadH1(S.sel); loadIv(S.sel);
    setInterval(() => { loadDaily(S.sel); loadH1(S.sel); loadIv(S.sel); }, 60000);
    if (!window.__MOTOR) setInterval(() => { try { renderLectura(); } catch (e) {} }, 15000);""", what="init")
open(p, "w", encoding="utf-8").write(s)
print("index.html: herramientas agregadas")
PORTEOF
python3 /tmp/port_herr.py "$F"

restaurar() { echo "!! $1 · restauro el panel anterior"; cp "$F.bak.$TS" "$F"; exit 1; }

echo "== 3. Revisar el JavaScript =="
python3 - "$F" <<'PY'
import re, sys
s = open(sys.argv[1], encoding="utf-8").read()
open("/tmp/panel_main.js", "w", encoding="utf-8").write(max(re.findall(r"<script>(.*?)</script>", s, re.S), key=len))
PY
if command -v node >/dev/null; then node --check /tmp/panel_main.js || restaurar "error de sintaxis"
else docker compose run --rm --no-deps -T -v /tmp/panel_main.js:/tmp/m.js:ro --entrypoint node app --check /tmp/m.js || restaurar "error de sintaxis"; fi
echo "JavaScript OK"

echo "== 4. Publicar =="
if docker compose exec -T app sh -c 'grep -rlq lecturaOf --include=index.html . 2>/dev/null'; then
  echo "La app ya ve el archivo nuevo (carpeta montada): no hace falta reiniciar nada."
else
  echo "La app tiene el panel dentro de la imagen: hay que reconstruirla y reiniciarla (~20 s, cierra sesiones)."
  read -rp "¿Reiniciar la app ahora? [s/N]: " R
  if [[ "${R:-N}" =~ ^[sS]$ ]]; then
    docker compose build app >/dev/null && docker compose up -d --no-deps app
    sleep 20; docker compose logs --tail 3 motor
    echo "App reiniciada; el motor vuelve a entrar solo."
  else
    echo "Quedó listo en disco. Para publicarlo después (ideal después de las 16:00):"
    echo "  cd /opt/opciones && docker compose build app && docker compose up -d --no-deps app"
  fi
fi
cat <<FIN

=== LISTO ===
Recarga el panel con Ctrl+F5. En el ticker seleccionado verás:
 · Lectura del momento (debajo de las confirmaciones)
 · Mapa estructural con 1 h, 4 h y la tarjeta Sesgo intradía
 · Niveles GEX: OI verificado, fuerza del imán, vacíos y Calidad del mapa
El motor 24/7 no usa nada de esto: los gatillos, Vigía y las señales siguen igual.
Volver atrás: cp $F.bak.$TS $F  (y si la app no tiene la carpeta montada: docker compose build app && docker compose up -d --no-deps app)
FIN
