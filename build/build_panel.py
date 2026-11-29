# Builds the server panel (app/private/index.html) from the current Claude artifact HTML (panel_claude.html):
# same trading logic, plus the server-only changes. Every patch must apply exactly once, or the build stops.
import re, sys

src = open(sys.argv[1] if len(sys.argv) > 1 else 'panel_claude.html').read()
out = sys.argv[2] if len(sys.argv) > 2 else '../app/private/index.html'
t = src

def rep(old, new, desc, count=1):
    global t
    n = t.count(old)
    if n != count:
        sys.exit(f'PARCHE FALLÓ ({desc}): encontrado {n} veces, esperado {count}')
    t = t.replace(old, new)

# 1) data comes from the server: local d3 + the window.claude shim
rep('<script src="https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.0/d3.min.js"></script>',
    '<script src="/vendor/d3.min.js"></script>\n<script src="/shim.js"></script>\n<meta name="robots" content="noindex, nofollow">', 'd3 + shim')
rep("setConn('Ábrela en claude.ai para datos en vivo', 'bad')", "setConn('No se pudo iniciar la conexión de datos', 'bad')", 'texto de conexión')

# 2) IV percentile is computed against historical volatility (Webull has no IV history)
rep('Percentil de IV · 52 semanas (IBKR)', 'Percentil de IV · 52 semanas (vs volatilidad histórica)', 'título percentil IV')

# 3) sectors: server sends aggregated Webull groups + ticker -> group
rep("""      const rows = (a && a.data && a.data.rows) || [];
      if (!rows.length) throw { message: 'sin datos' };""",
"""      if (a && Array.isArray(a.sectors)) { // server (Webull) format: groups already aggregated + ticker -> group
        if (!a.sectors.length) throw { message: 'sin datos' };
        SEC.rows = a.sectors.filter((r) => r.w > 0).sort((p, q) => q.w - p.w); Object.assign(SEC.of, a.of || {});
        SEC.at = Date.now(); SEC.err = null; renderSectors(); return;
      }
      const rows = (a && a.data && a.data.rows) || [];
      if (!rows.length) throw { message: 'sin datos' };""", 'sectores')
rep('<h2>Sectores del S&amp;P 500</h2>', '<h2>Sectores del mercado (Webull)</h2>', 'título sectores')

# 4) earnings: Webull gives the date, not the hour
rep("EARN[tk] = { at: e.release_next_at ? Date.parse(e.release_next_at) : null, date: e.release_next_date, confirmed: !!e.next_date_confirmed,",
    "EARN[tk] = { at: e.release_next_at ? Date.parse(e.release_next_at) : null, date: e.release_next_date, noTime: !!e.time_unknown, confirmed: !!e.next_date_confirmed,", 'resultados sin hora (1)')
rep("const m = etMin(e.at), when = m < 570 ? 'antes de la apertura' : m >= 960 ? 'después del cierre' : 'en horario';",
    "const m = etMin(e.at), when = e.noTime ? 'hora sin confirmar' : m < 570 ? 'antes de la apertura' : m >= 960 ? 'después del cierre' : 'en horario';", 'resultados sin hora (2)')

# 5) no full trigger table: hide it (the engine still renders there), move the entry-mode tabs and the explanation
tabs = re.search(r'<div class="tabs" id="modetabs".*?</div>', t, re.S).group(0)
note = re.search(r'<p class="note">Puntos clave:.*?</p>', t, re.S).group(0)
rep(tabs, '', 'quitar modetabs de la tabla')
rep(note, '', 'quitar nota de la tabla')
rep('<section class="card" id="gatillos">', '<section class="card" id="gatillos" style="display:none"><!-- table hidden: the cards of the selected ticker show the plan; the engine still renders here -->', 'ocultar tabla')
rep('    <div class="sigrow" style="margin-top:10px">\n      <div class="sigcards" id="sigcards"></div>',
    '    <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;margin-top:10px">\n'
    '      <details class="gdet"><summary>¿Cómo se calculan los gatillos?</summary>' + note.replace('<p class="note">', '<p class="note" style="margin:6px 0 0">') + '</details>\n'
    '      ' + tabs + '\n    </div>\n'
    '    <div class="sigrow" style="margin-top:10px">\n      <div class="sigcards" id="sigcards"></div>', 'modo + explicación sobre las tarjetas')
rep('  .sighd { display: flex;', '  .gdet { max-width: 72ch; }\n  .sigdet ul { margin: 4px 0 0; padding-left: 16px; display: grid; gap: 3px; font-size: 12px; color: var(--muted); }\n  .sigwhy { font-size: 12px; }\n  .sighd { display: flex;', 'css detalle')

# 6) plan detail inside each CALL/PUT card: first note visible, the rest collapsible (open state kept between refreshes)
rep("      // Claude review for this ticker, at the bottom of the card: last verdict for this side + button.",
"""      { const notes = (x.notes || String(x.why || '').split(' · ')).map((s) => String(s).trim()).filter(Boolean);
        if (notes.length) {
          c.append(el('div', 'sigwhy', notes[0]));
          if (notes.length > 1) {
            const d = el('details', 'sigdet'), key = S.sel + side;
            d.open = !!(S.detOpen && S.detOpen[key]);
            d.addEventListener('toggle', () => { S.detOpen = S.detOpen || {}; S.detOpen[key] = d.open; });
            d.append(el('summary', null, 'Ver detalle (' + (notes.length - 1) + ' más)'));
            const ul = el('ul'); for (const n of notes.slice(1)) ul.append(el('li', null, n)); d.append(ul); c.append(d);
          }
        } }
      // Claude review for this ticker, at the bottom of the card: last verdict for this side + button.""", 'detalle en tarjetas')

# 7) top bar (notice + active trades) always visible, even with no notice and no open trade
rep("    bar.hidden = !(S.alertOn || chips.length);", "    bar.hidden = false; // always visible on the server panel", 'barra siempre visible')
rep('<div class="alertbar idle" id="alertbar" hidden>', '<div class="alertbar idle" id="alertbar">', 'barra visible al cargar')

# rowFor keeps its note list so each note stays whole (some notes contain ' · ' themselves)
rep("why: notes.join(' · ') };", "why: notes.join(' · '), notes };", 'lista de notas en rowFor')

# 8) chart: 15 min and 1 hour candles that keep the previous day(s); no tooltip box (zoom stays Ctrl + wheel)
rep('<button class="tab" data-tf="5">5m</button></div>', '<button class="tab" data-tf="5">5m</button><button class="tab" data-tf="15">15m</button><button class="tab" data-tf="60">1h</button></div>', 'botones 15m y 1h')
rep("return { tf: [1, 3, 5].includes(s.tf) ? s.tf : 3,", "return { tf: [1, 3, 5, 15, 60].includes(s.tf) ? s.tf : 3,", 'temporalidades válidas')
rep("const chartBars = (tk) => (CV.tf === 3 ? S.b3[tk] : mem('bN' + CV.tf, tk, dver(tk), () => buildN(S.raw[tk], CV.tf * 60000)));",
    "const chartBars = (tk) => (CV.tf === 3 ? S.b3[tk] : mem('bN' + CV.tf, tk, dver(tk), () => buildN(S.raw[tk], CV.tf * 60000, CV.tf >= 15)));", 'velas con días anteriores')
rep("  function buildN(rows, ms) {", "  function buildN(rows, ms, multiDay) { // multiDay: keep earlier sessions too (15 min / 1 h), VWAP resets each day", 'firma buildN')
rep("""      if (etDay(b.t) !== day) return;
      pv += ((b.h + b.l + b.c) / 3) * b.v; vv += b.v;
      out.push({ ...b, date: new Date(b.t), vwap: pv / vv, bbMid: m, bbUp: m + 2 * sd, bbLo: m - 2 * sd });""",
"""      if (!multiDay && etDay(b.t) !== day) return;
      if (multiDay && i > 0 && etDay(b.t) !== etDay(bars[i - 1].t)) { pv = 0; vv = 0; }
      pv += ((b.h + b.l + b.c) / 3) * b.v; vv += b.v;
      out.push({ ...b, date: new Date(b.t), vwap: vv ? pv / vv : b.c, bbMid: m, bbUp: m + 2 * sd, bbLo: m - 2 * sd });""", 'buildN varios días')
rep("$('chtitle').textContent = 'Velas de ' + CV.tf + ' min de hoy · ' + tk",
    "$('chtitle').textContent = (CV.tf === 60 ? 'Velas de 1 hora desde ayer' : CV.tf === 15 ? 'Velas de 15 min desde ayer' : 'Velas de ' + CV.tf + ' min de hoy') + ' · ' + tk", 'título del gráfico')
rep("tip.hidden = false; tip.style.top = '8px';", "tip.hidden = true; /* no tooltip box on the server panel (crosshair only) */", 'sin cuadro negro')

# 9) streaming: the server answers prices from memory, so the selected ticker's price lane can ask every second
rep("const FAST = { ms: 2000,", "const FAST = { ms: 1000,", 'carril rápido 1 s (1)')
rep("FAST.ms = 2000;", "FAST.ms = 1000;", 'carril rápido 1 s (2)')

# 10) without an Anthropic key on the server the review buttons are hidden, not just disabled
rep("if (!sample) { b.disabled = true; b.title = 'Claude no está disponible en esta página'; }", "if (!sample) b.hidden = true;", 'ocultar botón Claude en tarjetas')
rep("$('alertrev').hidden = false;", "$('alertrev').hidden = !sample;", 'ocultar botón Claude en la barra')

# 11) 24/7 engine. The server runs this same page headless as user "motor" (?motor=1): it alone steps the trades and
#     publishes plans + trades + log to /api/estado every 2 s. Screens follow that state instead of computing their own;
#     if the engine goes quiet for 2 min, a screen falls back to computing locally (same rules), so nothing goes dark.
rep("  function stepTrades(tk) {", "  function stepTrades(tk) {\n    if (ESPEC()) return; // a screen following the 24/7 engine: the engine steps the trades", 'motor: stepTrades')
rep("  function currentPlan(tk, side) {", "  function currentPlan(tk, side) {\n    if (ESPEC()) return (S.plans[tk] || {})[side] || null; // plan comes from the engine", 'motor: currentPlan')
rep("  const setMode = (m) => { try { localStorage.setItem(MODE_KEY, m); } catch {} };",
    "  const setMode = (m, fromServer) => { try { localStorage.setItem(MODE_KEY, m); } catch {} if (!fromServer && !window.__MOTOR) fetch('/api/modo', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ modo: m }) }).catch(() => {}); };", 'motor: modo compartido')
rep("  function logIt(tk, txt) { S.log.unshift({ t: etFmt.format(new Date()), tk, txt }); }",
"""  function logIt(tk, txt) { S.log.unshift({ t: etFmt.format(new Date()), tk, txt }); }

  // ---------- 24/7 engine sync ----------
  const ESPEC = () => !window.__MOTOR && !!window.__MOTOR_OK;
  const MOT = { pub: null, last: null, beat: 0 };
  async function motorSync() {
    try {
      const md = await fetch('/api/modo').then((r) => (r.ok ? r.json() : null)).catch(() => null);
      if (md && md.modo && md.modo !== getMode()) { setMode(md.modo, true); document.querySelectorAll('#modetabs .tab').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.m === md.modo))); }
      if (window.__MOTOR) {
        const js = JSON.stringify({ trades: S.trades, plans: S.plans, log: S.log.slice(0, 80), modo: getMode() });
        if (js !== MOT.pub || Date.now() - MOT.beat > 30000) {
          const r = await fetch('/api/estado', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: js });
          if (r.ok) { MOT.pub = js; MOT.beat = Date.now(); }
        }
      } else {
        const st = await fetch('/api/estado').then((r) => (r.ok ? r.json() : null)).catch(() => null);
        const was = !!window.__MOTOR_OK;
        window.__MOTOR_OK = !!(st && st.at && Date.now() - st.at < 120000);
        if (window.__MOTOR_OK) {
          const prev = MOT.last; MOT.last = st;
          S.trades = st.trades || {}; S.plans = st.plans || {};
          const key = (l) => l.t + '|' + l.tk + '|' + l.txt, seen = new Set(((prev && prev.log) || []).map(key));
          const fresh = prev ? (st.log || []).filter((l) => !seen.has(key(l))) : [];
          S.log = st.log || [];
          for (const l of fresh.reverse()) if (/ACTIVADO|BLOQUEADA|STOP|FALLIDA|PRIMA|PARCIAL|FINAL|cerrado/.test(l.txt)) showAlert(l.tk, '', l.txt, /BLOQUEADA|STOP|FALLIDA|PRIMA/.test(l.txt));
          renderTriggers();
        }
        if (was !== window.__MOTOR_OK) setMotorPill();
      }
    } catch (e) {}
    setTimeout(motorSync, 2000);
  }
  function setMotorPill() {
    let p = document.getElementById('motorp');
    if (!p) { p = el('span', 'pill', ''); p.id = 'motorp'; const st = document.querySelector('header .status'); if (st) st.prepend(p); }
    if (window.__MOTOR) { p.textContent = 'MOTOR 24/7'; p.className = 'pill ok'; return; }
    p.textContent = window.__MOTOR_OK ? 'Motor 24/7 en línea' : 'Motor 24/7 sin señal · calculando en esta pantalla';
    p.className = 'pill ' + (window.__MOTOR_OK ? 'ok' : 'wait');
  }
  setTimeout(() => { setMotorPill(); motorSync(); }, 2500);""", 'motor: sincronización')

# 13) Round numbers: count only usable levels (>= 0.5 ATR from price) when deciding whether to fill with round numbers.
rep("const up = L.filter((l) => l.v > px && near(l)).length, dn = L.filter((l) => l.v < px && near(l)).length;",
    "const A0 = atr3Raw(tk) || 0; const up = L.filter((l) => l.v - px >= 0.5 * A0 && near(l)).length, dn = L.filter((l) => px - l.v >= 0.5 * A0 && near(l)).length;",
    'redondos: solo niveles utilizables')

# 14) Notices: the engine publishes every notice exactly as shown (showAlert); screens replay the new ones.
rep("function showAlert(tk, side, txt, warn) {\n",
    "function showAlert(tk, side, txt, warn) {\n    if (window.__MOTOR) { const A = window.__AL = window.__AL || []; A.push({ id: Date.now() + '-' + Math.random().toString(36).slice(2, 7), tk, side, txt, warn: !!warn }); if (A.length > 30) A.shift(); }\n",
    'motor: guarda cada aviso')
rep("log: S.log.slice(0, 80), modo: getMode() }", "log: S.log.slice(0, 80), alerts: window.__AL || [], modo: getMode() }", 'motor: publica avisos')
rep("for (const l of fresh.reverse()) if (/ACTIVADO|BLOQUEADA|STOP|FALLIDA|PRIMA|PARCIAL|FINAL|cerrado/.test(l.txt)) showAlert(l.tk, '', l.txt, /BLOQUEADA|STOP|FALLIDA|PRIMA/.test(l.txt));",
    "{ const seenA = new Set(((prev && prev.alerts) || []).map((a) => a.id)); if (prev) for (const a of (st.alerts || [])) if (!seenA.has(a.id)) showAlert(a.tk, a.side, a.txt, a.warn); void fresh; }",
    'pantallas: repiten los avisos del motor')

# 15) Screens wait for the first engine check before computing; a network hiccup keeps the current mode.
rep("const ESPEC = () => !window.__MOTOR && !!window.__MOTOR_OK;",
    "const ESPEC = () => !window.__MOTOR && (!!window.__MOTOR_OK || !window.__MOTOR_CHK); /* until the first check, screens do not compute */", 'motor: espera primera verificación')
rep("const st = await fetch('/api/estado').then((r) => (r.ok ? r.json() : null)).catch(() => null);",
    "const st = await fetch('/api/estado').then((r) => (r.status === 204 ? null : r.ok ? r.json() : undefined)).catch(() => undefined);\n        if (st === undefined) throw 0; /* network hiccup: keep the current mode */", 'motor: corte de red no cambia el modo')
rep("window.__MOTOR_OK = !!(st && st.at && Date.now() - st.at < 120000);",
    "window.__MOTOR_OK = !!(st && st.at && Date.now() - st.at < 120000); window.__MOTOR_CHK = true;", 'motor: marca verificado')
rep("setTimeout(() => { setMotorPill(); motorSync(); }, 2500);", "setTimeout(motorSync, 300); setTimeout(setMotorPill, 2500);", 'motor: primera sincronización inmediata')

# 16) Card: a blocked breakout says BLOQUEADA (not "ruptura en curso"), with what it needs; VWAP beyond the partial = plan cannot activate.
rep("if (estado === 'VIGILANDO') { estado = 'RUPTURA EN CURSO'; cls = 'wait'; }",
    "if (estado === 'VIGILANDO') { estado = plan.block ? 'BLOQUEADA' : 'RUPTURA EN CURSO'; cls = 'wait'; }", 'tarjeta: BLOQUEADA')
rep("if (estado === 'RUPTURA EN CURSO') estado = 'SE FUE SIN ENTRADA';", "if (estado === 'RUPTURA EN CURSO' || estado === 'BLOQUEADA') estado = 'SE FUE SIN ENTRADA';", 'tarjeta: bloqueada que pasa la parcial')
rep("if (plan.block) notes.push('último cruce sin confirmar: ' + plan.block);",
    "if (plan.block) notes.push('último cruce sin confirmar: ' + plan.block);\n    if (plan.block && /VWAP/.test(plan.block)) { const vw = S.tech[tk] && S.tech[tk].vwap; if (vw != null) notes.unshift('bloqueada por VWAP: para activarse una vela de 3 min debe cerrar ' + (call ? 'arriba' : 'debajo') + ' de ' + f2(plan.entry) + ' y del VWAP ' + f2(vw) + ((call ? vw >= plan.partial : vw <= plan.partial) ? ' · el VWAP está más allá de la parcial ' + f2(plan.partial) + ': este plan no puede activarse, se rehace al tocar la parcial' : '')); }",
    'tarjeta: explica el bloqueo por VWAP')

# 17) MIXTO mode (default): by each ticker's gamma regime. Negative GEX = breakout; positive GEX or near the flip = retest.
#     Weak breakout (candle/volume/no-chase) = wait for the retest. Failed breakout entered in negative GEX = one rescue retest.
rep("const getMode = () => { try { return localStorage.getItem(MODE_KEY) === 'RETESTEO' ? 'RETESTEO' : 'RUPTURA'; } catch { return 'RUPTURA'; } };",
    "const getMode = () => { try { const v = localStorage.getItem(MODE_KEY); return v === 'RETESTEO' || v === 'RUPTURA' ? v : 'MIXTO'; } catch { return 'MIXTO'; } };\n"
    "  function mixRegime(tk) { const g = gexOf(tk), px = S.tech[tk] && S.tech[tk].price; if (g.flip != null && px) { if (Math.abs(px - g.flip) / px < 0.002) return 'flip'; return px < g.flip ? 'negativo' : 'positivo'; } return regimeOf(tk); }\n"
    "  function effMode(tk) { const m = getMode(); if (m !== 'MIXTO') return m; return mixRegime(tk) === 'negativo' ? 'RUPTURA' : 'RETESTEO'; }\n"
    "  const RESCUED = new Set();", 'mixto: modo y régimen')
rep("const fw = breakoutFilters(tk, side, plan, b);",
    "const fw = breakoutFilters(tk, side, plan, b);\n"
    "            if (fw && getMode() === 'MIXTO' && /no perseguir|vela|volumen/.test(fw)) { Object.assign(tr, { state: 'RETESTEO', plan, brk: b.t, wait: 0, mode: 'RETESTEO', path: 'retesteo-bloqueo', recheck: null }); dropPlan(tk, side); logIt(tk, side + ' cruzó ' + f2(plan.entry) + ' sin confirmar (' + fw + '): mixto espera retesteo (±0.25 ATR)'); showAlert(tk, side, 'ruptura débil en ' + f2(plan.entry) + ' (' + fw + ') · mixto: espera retesteo para entrar'); break vig; }",
    'mixto: ruptura débil pasa a retesteo')
rep("            const mode = getMode();\n            if (mode === 'RETESTEO') {\n              Object.assign(tr, { state: 'RETESTEO', plan, brk: b.t, wait: 0, mode });",
    "            const mixto = getMode() === 'MIXTO', lvlFailed = mixto && RESCUED.has(tk + side + f2(plan.entry) + etDay(Date.now())), mode = lvlFailed ? 'RETESTEO' : effMode(tk);\n            if (mode === 'RETESTEO') {\n              Object.assign(tr, { state: 'RETESTEO', plan, brk: b.t, wait: 0, mode, path: lvlFailed ? 'nivel-fallido' : mixto ? 'retesteo-regimen' : 'retesteo' });",
    'mixto: modo efectivo por ticker')
rep("logIt(tk, side + ' ruptura válida de ' + f2(plan.entry) + ': esperando retesteo (±0.25 ATR)');",
    "logIt(tk, side + ' ruptura válida de ' + f2(plan.entry) + ': esperando retesteo (±0.25 ATR)' + (mixto ? (lvlFailed ? ' · mixto: este nivel ya falló hoy' : ' · mixto: GEX ' + (mixRegime(tk) || 'sin dato')) : ''));", 'mixto: log de retesteo')
rep("activate(tk, side, tr, plan, b, mode);", "tr.path = mixto ? 'ruptura-regimen' : 'ruptura'; activate(tk, side, tr, plan, b, mode);", 'mixto: camino ruptura')
rep("          closeTrade(tk, side, tr, 'FALLIDA', b.c, 'cierre 3 min ' + f2(b.c) + ' de vuelta ' + (call ? 'debajo' : 'encima') + ' de la entrada ' + f2(P.entry));\n          tr = S.trades[tk][side]; continue;",
    "          const rk = tk + side + f2(P.entry) + etDay(Date.now()), canRescue = getMode() === 'MIXTO' && tr.path === 'ruptura-regimen' && !RESCUED.has(rk);\n"
    "          closeTrade(tk, side, tr, 'FALLIDA', b.c, 'cierre 3 min ' + f2(b.c) + ' de vuelta ' + (call ? 'debajo' : 'encima') + ' de la entrada ' + f2(P.entry));\n"
    "          tr = S.trades[tk][side];\n"
    "          if (getMode() === 'MIXTO' && !canRescue) RESCUED.add(rk);\n"
    "          if (canRescue) { RESCUED.add(rk); tr = S.trades[tk][side] = { state: 'RETESTEO', since: b.t, plan: P, brk: b.t, wait: 0, mode: 'RETESTEO', path: 'rescate' }; logIt(tk, side + ' rescate: 1 retesteo de ' + f2(P.entry) + ' (±0.25 ATR) antes de rehacer el plan'); }\n"
    "          continue;", 'mixto: rescate tras FALLIDA')
rep("const tag = mode === 'RETESTEO' ? 'retesteo' : 'ruptura';",
    "const tag = ({ 'rescate': 'rescate por retesteo', 'retesteo-bloqueo': 'retesteo tras ruptura débil', 'retesteo-regimen': 'retesteo · mixto', 'ruptura-regimen': 'ruptura · mixto', 'nivel-fallido': 'retesteo · nivel que ya falló' })[tr.path] || (mode === 'RETESTEO' ? 'retesteo' : 'ruptura');", 'mixto: etiqueta de activación')
rep("return { side, estado: 'ESPERANDO RETESTEO', cls: 'wait', ...P, conv: conviction(tk, side).level,\n        why: 'Ruptura válida '",
    "return { side, estado: 'ESPERANDO RETESTEO', cls: 'wait', ...P, conv: conviction(tk, side).level,\n        why: (tr.path === 'rescate' ? 'Rescate tras FALLIDA · ' : tr.path === 'retesteo-bloqueo' ? 'Ruptura débil (mixto) · ' : tr.path === 'retesteo-regimen' ? 'Mixto: GEX positivo, entra por retesteo · ' : tr.path === 'nivel-fallido' ? 'Este nivel ya falló hoy: solo entra por retesteo · ' : '') + 'Ruptura '", 'mixto: tarjeta de retesteo')
rep("outcome, partialHit:", "path: tr.path || null, outcome, partialHit:", 'mixto: registro guarda el camino')
rep("mode: ['Modo', (r) => (r.mode === 'RETESTEO' ? 'Retesteo' : 'Ruptura')]",
    "mode: ['Modo', (r) => (({ 'rescate': 'Mixto · rescate', 'retesteo-bloqueo': 'Mixto · retesteo tras bloqueo', 'retesteo-regimen': 'Mixto · retesteo (GEX +)', 'ruptura-regimen': 'Mixto · ruptura (GEX −)', 'nivel-fallido': 'Mixto · retesteo (nivel ya falló)' })[r.path] || (r.mode === 'RETESTEO' ? 'Retesteo' : 'Ruptura'))]", 'mixto: estadísticas por camino')
rep('<button class="tab" data-m="RUPTURA">Ruptura</button>', '<button class="tab" data-m="MIXTO">Mixto</button><button class="tab" data-m="RUPTURA">Ruptura</button>', 'mixto: botón')
rep("(b.dataset.m === 'RETESTEO' ? 'Retesteo' : 'Ruptura')", "({ MIXTO: 'Mixto', RETESTEO: 'Retesteo', RUPTURA: 'Ruptura' })[b.dataset.m]", 'mixto: log del botón')
rep("if (getMode() === 'RETESTEO') notes.push('modo retesteo');",
    "if (getMode() === 'RETESTEO') notes.push('modo retesteo'); else if (getMode() === 'MIXTO') { const rg = mixRegime(tk); notes.push('modo mixto: ' + (rg === 'negativo' ? 'GEX negativo → entra por ruptura' : rg === 'flip' ? 'pegado al flip → espera retesteo' : rg === 'positivo' ? 'GEX positivo → espera retesteo' : 'sin GEX')); }", 'mixto: nota en tarjeta')

open(out, 'w').write(t)
print('OK', out, len(t))
