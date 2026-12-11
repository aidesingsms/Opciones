// tshim v1 — conector de la comunidad: el Narrador Opciones pide datos "como a Webull" y aquí se piden a la
// cuenta de Tradier del usuario (token guardado solo en este navegador). Solo lectura: nunca hay órdenes.
window.ACADEMIA = true; // academia-niveles v1: el gráfico usa S/R de 15m, apertura 9:30 y máx./mín. de ayer
(function () {
  const KEY = 'com-tradier';
  const cfg = () => { try { return JSON.parse(localStorage.getItem(KEY) || 'null'); } catch (e) { return null; } };
  if (!cfg() || !cfg().token) { location.replace('../?volver=narrador'); return; }
  const mkErr = (code, message) => { const e = new Error(message); e.code = code; return e; };
  const arr = (x) => (x == null ? [] : Array.isArray(x) ? x : [x]);
  const etDate = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York' });
  const etHM = new Intl.DateTimeFormat('en-GB', { timeZone: 'America/New_York', hour: '2-digit', minute: '2-digit', hour12: false });
  const dia = (msAtras) => etDate.format(new Date(Date.now() - msAtras));
  const ahoraET = (minAtras) => { const d = new Date(Date.now() - minAtras * 60000); return etDate.format(d) + ' ' + etHM.format(d); };
  const DIA = 86400000;

  async function td(ruta, params) {
    const c = cfg(); if (!c || !c.token) { location.replace('../?volver=narrador'); throw mkErr('sin_token', 'Conecta tu cuenta de Tradier'); }
    const r = await fetch('../tradier', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Tradier-Token': c.token }, body: JSON.stringify({ env: c.env, ruta, params: params || {} }) });
    let j = null; try { j = await r.json(); } catch (e) {}
    if (r.status === 401) throw mkErr('tradier_401', 'Tradier rechazó el token: vuelve a conectar tu cuenta');
    if (!r.ok) throw mkErr('tradier_' + r.status, (j && j.error) || 'Tradier ' + r.status);
    return j || {};
  }

  // ---------- velas ----------
  const INTERVALO = { M1: '1min', M5: '5min', M15: '15min' }, MAXDIAS = { '1min': 20, '5min': 40, '15min': 40 };
  async function timesales(tk, interval, dias, ses) {
    const j = await td('/v1/markets/timesales', { symbol: tk, interval, start: dia(dias * DIA) + ' 00:00', end: ahoraET(-1), session_filter: ses });
    return arr(j.series && j.series.data).filter((b) => b && b.timestamp && b.close > 0).map((b) => ({ t: b.timestamp * 1000, o: +b.open, h: +b.high, l: +b.low, c: +b.close, v: +b.volume || 0 }));
  }
  const etMin = (t) => { const [h, m] = etHM.format(new Date(t)).split(':').map(Number); return h * 60 + m; };
  function porHora(rows) { // velas de 1 h alineadas a las 9:30 ET (como Webull)
    const out = []; for (const b of rows) { const m = etMin(b.t), k = b.t - ((m - 570) % 60 + 60) % 60 * 60000, l = out[out.length - 1];
      if (l && l.t === k) { l.h = Math.max(l.h, b.h); l.l = Math.min(l.l, b.l); l.c = b.c; l.v += b.v; } else out.push({ ...b, t: k }); }
    return out;
  }
  async function bars(a) {
    const tk = String((a.symbols || [])[0] || '').toUpperCase(), ts = a.timespan || 'M1', n = Math.max(1, +a.count || 100), ses = /PRE|ATH/.test(a.trading_sessions || '') ? 'all' : 'open';
    let rows;
    if (ts === 'D') { const j = await td('/v1/markets/history', { symbol: tk, interval: 'daily', start: dia(Math.ceil(n * 1.5 + 5) * DIA) });
      rows = arr(j.history && j.history.day).map((d) => ({ t: Date.parse(d.date + 'T12:00:00-05:00'), o: +d.open, h: +d.high, l: +d.low, c: +d.close, v: +d.volume || 0 })); }
    else if (ts === 'M60') rows = porHora(await timesales(tk, '15min', Math.min(40, Math.ceil((n / 6.5) * 1.5) + 3), 'open'));
    else { const iv = INTERVALO[ts]; if (!iv) throw mkErr('no_disponible', 'Temporalidad ' + ts + ' no disponible con Tradier');
      const porDia = (ses === 'all' ? 960 : 390) / ({ '1min': 1, '5min': 5, '15min': 15 })[iv], dias = n <= 60 ? 1 : Math.min(MAXDIAS[iv], Math.ceil((n / porDia) * 1.5) + 3);
      rows = await timesales(tk, iv, dias, ses); }
    return [{ symbol: tk, result: rows.slice(-n).map((b) => ({ time: new Date(b.t).toISOString(), open: b.o, high: b.h, low: b.l, close: b.c, volume: b.v })) }];
  }

  // ---------- precio ----------
  const PX = {};
  async function snapshot(a) {
    const j = await td('/v1/markets/quotes', { symbols: String(a.symbols || ''), greeks: 'false' });
    return arr(j.quotes && j.quotes.quote).filter((q) => q && q.symbol).map((q) => { const p = +(q.last || q.close || q.prevclose); if (p > 0) PX[q.symbol] = p;
      return { symbol: q.symbol, price: q.last, close: q.close || q.prevclose, last_trade_time: q.trade_date || Date.now() }; });
  }

  // ---------- cinta: Tradier no marca compra/venta; se estima con la regla del tick (sube = compra, baja = venta) ----------
  async function ticks(a) {
    const tk = String(a.symbol || '').toUpperCase(), j = await td('/v1/markets/timesales', { symbol: tk, interval: 'tick', start: ahoraET(3), end: ahoraET(-1), session_filter: 'open' });
    let prev = null, lado = '';
    return arr(j.series && j.series.data).filter((x) => x && x.price > 0).slice(-(+a.count || 500)).map((x) => {
      if (prev != null && x.price > prev) lado = 'B'; else if (prev != null && x.price < prev) lado = 'S'; prev = x.price;
      return { time: (x.timestamp ? x.timestamp * 1000 : Date.parse(x.time)), price: x.price, volume: x.volume || x.size || 0, side: lado };
    });
  }

  // ---------- opciones: una llamada por vencimiento (cadena completa con OI e IV), guardada 2 min ----------
  const CH = new Map(), SYM = new Map();
  const tercerViernes = (d) => { const x = new Date(d + 'T12:00:00Z'); return x.getUTCDay() === 5 && x.getUTCDate() >= 15 && x.getUTCDate() <= 21; };
  async function cadena(tk, exp) {
    const k = tk + '|' + exp, c = CH.get(k); if (c && Date.now() - c.at < 120000) return c.rows;
    const j = await td('/v1/markets/options/chains', { symbol: tk, expiration: exp, greeks: 'true' });
    const rows = arr(j.options && j.options.option); CH.set(k, { at: Date.now(), rows }); for (const o of rows) SYM.set(o.symbol, o); return rows;
  }
  async function contratos(a) {
    const tk = String(a.underlying_symbols || '').toUpperCase(), lo = +a.strike_price_gte || 0, hi = +a.strike_price_lte || 1e9;
    if (!a.start_date) { // primera consulta del Narrador: solo necesita los vencimientos (y cuál es mensual)
      const j = await td('/v1/markets/options/expirations', { symbol: tk, includeAllRoots: 'false' });
      return arr(j.expirations && j.expirations.date).map((d) => ({ expiration_date: d, root_symbol: tk, strike_price: String(lo), option_type: 'CALL', symbol: tk + d, expired_cycle: tercerViernes(d) ? 'MONTHLY' : 'WEEKLY' }));
    }
    return (await cadena(tk, a.start_date)).filter((o) => o.strike >= lo && o.strike <= hi && (o.root_symbol || tk) === tk)
      .map((o) => ({ expiration_date: o.expiration_date || a.start_date, root_symbol: o.root_symbol || tk, strike_price: String(o.strike), option_type: String(o.option_type).toUpperCase(), symbol: o.symbol }));
  }
  // Las griegas de Tradier (ORATS) se actualizan cada hora: la gamma se recalcula aquí con la IV y el precio actual.
  const pdf = (z) => Math.exp(-0.5 * z * z) / Math.sqrt(2 * Math.PI);
  function gammaBS(S, K, iv, exp) { const T = Math.max(15 / 525600, (Date.parse(exp + 'T21:00:00Z') - Date.now()) / 31536000000); if (!(S > 0 && K > 0 && iv > 0.01)) return null; const d1 = (Math.log(S / K) + 0.5 * iv * iv * T) / (iv * Math.sqrt(T)); return pdf(d1) / (S * iv * Math.sqrt(T)); }
  async function opciones(a) {
    return String(a.symbols || '').split(',').map((s) => SYM.get(s.trim())).filter(Boolean).map((o) => {
      const g = o.greeks || {}, iv = +(g.mid_iv || g.smv_vol) || null, S = PX[o.underlying || o.root_symbol], gb = gammaBS(S, o.strike, iv, o.expiration_date);
      return { symbol: o.symbol, open_interest: o.open_interest || 0, gamma: gb != null ? gb : g.gamma || 0, imp_vol: iv };
    });
  }

  const HERR = { get_stock_bars: bars, get_stock_snapshot: snapshot, get_stock_tick: ticks, get_option_contracts: contratos, get_option_snapshot: opciones };
  const mcp = {
    async callTool(server, tool, args) {
      const f = HERR[tool]; if (!f) throw mkErr('no_disponible', tool + ' no está disponible con Tradier');
      return { payload: await f(args || {}), cache: { storedAt: Date.now() } };
    },
  };
  window.claude = { use: async (k) => (k === 'mcp' ? mcp : null) };

  // aviso fijo: de qué cuenta salen los datos
  document.addEventListener('DOMContentLoaded', () => {
    const c = cfg(), b = document.createElement('div');
    b.style.cssText = 'position:fixed;left:10px;bottom:10px;z-index:50;background:#0b1c18;border:1px solid #3fe08f;color:#e8f5ef;border-radius:10px;padding:6px 10px;font:12px "IBM Plex Sans",sans-serif;display:flex;gap:8px;align-items:center';
    b.innerHTML = '<span>● Datos de <b>tu cuenta Tradier</b> · ' + (c.env === 'sandbox' ? 'sandbox (15 min de retraso)' : 'tiempo real') + '</span><a href="../" style="color:#4fd1c5">Cambiar</a>';
    document.body.append(b);
  });
})();
