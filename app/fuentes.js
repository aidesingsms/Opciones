// Data sources for the panel. The panel asks for (server, tool, args) exactly as it did with Claude's connectors;
// here each request is answered from Webull (through the internal bridge), translated when the panel expected
// IBKR or TradingView, and cached so several viewers (and the panel's own polling) don't multiply calls to Webull.
const BRIDGE = process.env.BRIDGE_URL || 'http://datos:8000';
const PANEL = Object.values({ a: 'SPY', b: 'QQQ', c: 'IWM', d: 'TSLA', e: 'NVDA', f: 'SPCX', g: 'AAPL', h: 'AMZN', i: 'GOOGL', j: 'MSFT', k: 'META', l: 'AMD', m: 'MRVL', n: 'MSTR', o: 'PLTR', p: 'MU' });
// Panel snapshots always ask for extended + overnight hours, so the shared snapshot does too.
const ETFS = new Set(['SPY', 'QQQ', 'IWM', 'DIA', 'XLK', 'SMH', 'TLT', 'GLD', 'IBIT']);
// IBKR contract ids the panel uses -> symbol.
const CID = { 756733: 'SPY', 320227571: 'QQQ', 9579970: 'IWM', 76792991: 'TSLA', 4815747: 'NVDA', 890493863: 'SPCX', 265598: 'AAPL', 3691937: 'AMZN',
  208813719: 'GOOGL', 272093: 'MSFT', 107113386: 'META', 4391: 'AMD', 483492393: 'MRVL', 272110: 'MSTR', 444857009: 'PLTR', 9939: 'MU' };

export class SourceError extends Error { constructor(code, message) { super(message); this.code = code; } }
const noDisp = (what) => { throw new SourceError('no_disponible', what + ': todavía no disponible en el servidor'); };

// ---- cache + in-flight coalescing ----
const cache = new Map();
const TTL = { get_stock_snapshot: 1500, get_stock_bars: 4000, get_option_snapshot: 15000, get_option_contracts: 300000, get_stock_tick: 15000, get_option_tick: 30000,
  get_stock_capital_flow: 30000, get_stock_unusual_activities: 60000, get_stock_news: 90000, ib_hist_min: 55000, ib_hist_day: 900000, tv_batch: 10000, tv_ohlcv: 3600000, get_market_sectors: 300000, get_stock_earnings_calendar: 21600000 };
async function cached(key, ttl, fn) {
  const now = Date.now(), hit = cache.get(key);
  if (hit && (hit.pending || now - hit.at < ttl)) return hit.pending || hit.value;
  const pending = fn().then((value) => { cache.set(key, { at: Date.now(), value }); return value; }, (e) => { cache.delete(key); throw e; });
  cache.set(key, { at: now, pending });
  return pending;
}
setInterval(() => { const now = Date.now(); for (const [k, v] of cache) if (!v.pending && now - v.at > 3600000) cache.delete(k); }, 600000).unref();

// Webull Basic plan: 300 HTTP requests/min for the whole account. Stay under 250/min across every viewer:
// when the window is full, calls wait for a free slot instead of failing.
const RATE_MAX = Number(process.env.WEBULL_MAX_PER_MIN || 250);
let stamps = [];
const stats = { total: 0, waited: 0 };
async function slot() {
  for (;;) {
    const now = Date.now(); stamps = stamps.filter((t) => now - t < 60000);
    if (stamps.length < RATE_MAX) { stamps.push(now); stats.total++; return; }
    stats.waited++;
    await new Promise((r) => setTimeout(r, 60000 - (now - stamps[0]) + 25));
  }
}
export const rateInfo = () => ({ ultimoMinuto: stamps.filter((t) => Date.now() - t < 60000).length, maximo: RATE_MAX, ...stats });

async function wbRaw(tool, args) {
  await slot();
  const r = await fetch(BRIDGE + '/tool', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tool, args }), signal: AbortSignal.timeout(30000) });
  const j = await r.json();
  if (!j.ok) throw new SourceError(j.code || 'error_webull', j.message || 'Error de Webull');
  return j.data;
}
const wb = (tool, args, ttl) => cached(tool + JSON.stringify(args || {}), ttl ?? TTL[tool] ?? 30000, () => wbRaw(tool, args));
const list = (x) => (Array.isArray(x) ? x : (x && (x.result || x.data || x.list)) || []);
const num = (v) => (v == null || v === '' ? null : Number(v));

// ---- Webull: same tools the panel used, with two shape fixes ----
async function webull(tool, args) {
  if (tool === 'get_stock_snapshot') {
    // CRYPTO_SNAP: BTC no es una acción de Webull; se sirve desde Crypto.com y el resto sigue normal.
    const pedidos = String(args.symbols || '').split(',').filter(Boolean);
    const cripto = pedidos.filter((s) => /^BTC/i.test(s));
    if (cripto.length) {
      const resto = pedidos.filter((s) => !cripto.includes(s));
      const [acc, btc] = await Promise.all([
        resto.length ? webull(tool, { ...args, symbols: resto.join(',') }) : [],
        btcTicker().catch(() => []),
      ]);
      return [].concat(acc || [], btc.map((q) => ({ ...q, symbol: cripto[0] })));
    }
    // Every viewer's 2-second price lane is served from ONE shared snapshot of all panel tickers (refreshed every 2.5 s),
    // so the cost to Webull is fixed (~48 calls/min) no matter how many screens are open.
    const syms = String(args.symbols || '').split(',').filter(Boolean);
    if (syms.length && syms.every((s) => PANEL.includes(s))) {
      // Streaming first (real time, no Webull HTTP calls); the HTTP snapshot fills the gaps and is the fallback.
      const st = await streamState();
      // Stream only during the regular session (9:30-16:00 ET, Mon-Fri); pre-market, after-hours and night use HTTP every 2.5 s.
      const live = regularSession() && st && st.connected && st.last && Date.now() - st.last < 120000;
      const all = await cached('snap_all', live ? 30000 : 2500, () => snapshotRaw({ symbols: PANEL.join(','), category: 'US_STOCK', extend_hour_required: true, overnight_required: true }));
      const want = new Set(syms), byStream = new Map(((st && st.data) || []).map((q) => [q.symbol, q]));
      return all.filter((q) => want.has(q.symbol)).map((q) => {
        const s = byStream.get(q.symbol);
        return s && Number(s.last_trade_time || 0) >= Number(q.last_trade_time || 0) ? { ...q, ...s } : q;
      }).concat([...want].filter((w) => !all.some((q) => q.symbol === w) && byStream.has(w)).map((w) => byStream.get(w)));
    }
    return snapshotRaw(args);
  }
  if (tool === 'get_stock_bars') return { result: list(await wb(tool, args)) }; // panel reads a.result
  if (tool === 'get_crypto_snapshot') return btcTicker();
  return wb(tool, args);
}
async function snapshotRaw(args) {
  args = { ...args, overnight_required: false }; // overnight (night session) quotes need an extra Webull subscription
  { // eslint-disable-line no-lone-blocks
    // Webull wants ETFs and stocks in separate requests; the panel sends them mixed.
    const syms = String(args.symbols || '').split(',').filter(Boolean);
    const etf = syms.filter((s) => ETFS.has(s)), stk = syms.filter((s) => !ETFS.has(s));
    const parts = await Promise.all([
      etf.length ? wb('get_stock_snapshot', { ...args, symbols: etf.join(','), category: 'US_ETF' }) : [],
      stk.length ? wb('get_stock_snapshot', { ...args, symbols: stk.join(','), category: args.category === 'US_ETF' ? 'US_STOCK' : args.category || 'US_STOCK' }) : [],
    ]);
    return parts.flatMap(list);
  }
}

// ---- BTC: Crypto.com public API (no key, no Webull quota) ----
const CDC_API = 'https://api.crypto.com/exchange/v1/public/', BTC_CID = 479624278;
async function cdcGet(path, params, ttl) {
  const qs = new URLSearchParams(params).toString();
  return cached('cdc' + path + qs, ttl, async () => {
    const r = await fetch(CDC_API + path + '?' + qs, { signal: AbortSignal.timeout(15000) });
    if (!r.ok) throw new SourceError('error_cryptocom', 'Crypto.com respondió ' + r.status);
    const j = await r.json();
    if (j.code != null && Number(j.code) !== 0) throw new SourceError('error_cryptocom', 'Crypto.com: ' + (j.message || j.code));
    const d = j.result && j.result.data;
    return Array.isArray(d) ? d : [];
  });
}
// Candles in IBKR's column format, paging back 300 at a time (Crypto.com's maximum per call).
async function cdcCandles(tf, want) {
  const seen = new Map(); let end = null;
  for (let i = 0; i < Math.ceil(want / 300) + 1 && seen.size < want; i++) {
    const rows = await cdcGet('get-candlestick', { instrument_name: 'BTC_USD', timeframe: tf, count: '300', ...(end ? { end_ts: String(end) } : {}) }, tf === '1D' ? 900000 : 50000);
    if (!rows.length) break;
    let oldest = Infinity;
    for (const b of rows) { const t = Number(b.t); if (!isFinite(t)) continue; oldest = Math.min(oldest, t); seen.set(t, b); }
    if (!isFinite(oldest) || (end && oldest >= end)) break;
    end = oldest - 1;
  }
  const s = [...seen.entries()].sort((a, b) => a[0] - b[0]).slice(-want).map(([t, b]) => ({ t, o: num(b.o), h: num(b.h), l: num(b.l), c: num(b.c), v: num(b.v) || 0 })).filter((b) => b.c != null);
  if (!s.length) throw new SourceError('sin_datos', 'Crypto.com sin velas de BTC');
  return { time: s.map((b) => new Date(b.t).toISOString()), open: s.map((b) => b.o), high: s.map((b) => b.h), low: s.map((b) => b.l), close: s.map((b) => b.c), volume: s.map((b) => b.v) };
}
async function btcTicker() {
  const q = (await cdcGet('get-tickers', { instrument_name: 'BTC_USD' }, 5000))[0];
  if (!q) throw new SourceError('sin_datos', 'Crypto.com sin precio de BTC');
  return [{ symbol: 'BTCUSD', price: num(q.a), quote_time: num(q.t) || Date.now(), change_ratio: num(q.c), high: num(q.h), low: num(q.l), volume: num(q.v) }];
}
// Same shapes the panel read from the Crypto.com connector inside Claude: { data: [...] }.
async function cryptocom(tool, args) {
  const inst = args.instrument_name || 'BTC_USD';
  if (inst !== 'BTC_USD') noDisp('Crypto.com ' + inst);
  if (tool === 'get_trades') {
    const rows = await cdcGet('get-trades', { instrument_name: inst, count: String(Math.min(Number(args.count) || 150, 150)) }, 10000);
    return { data: rows.map((t) => ({ timestamp: new Date(Number(t.t)).toISOString(), price: num(t.p), qty: num(t.q), side: String(t.s || '').toLowerCase(), trade_id: t.d })) };
  }
  if (tool === 'get_candlestick') {
    const rows = await cdcGet('get-candlestick', { instrument_name: inst, timeframe: args.timeframe || '1m', count: '300' }, 30000);
    return { data: rows.map((b) => ({ timestamp: new Date(Number(b.t)).toISOString(), open: num(b.o), high: num(b.h), low: num(b.l), close: num(b.c), volume: num(b.v) || 0 })) };
  }
  noDisp('Crypto.com ' + tool);
}

// ---- IBKR -> Webull bars, returned in IBKR's column format ----
async function barsCols(sym, timespan, count) {
  const key = timespan === 'D' ? 'ib_hist_day' : 'ib_hist_min';
  const res = await wb('get_stock_bars', { symbols: [sym], category: 'US_STOCK', timespan, count: String(count), trading_sessions: 'RTH', real_time_required: true }, TTL[key]);
  const rows = (list(res).find((x) => x.symbol === sym) || {}).result || [];
  const sorted = rows.map((b) => ({ t: new Date(b.time).toISOString(), o: num(b.open), h: num(b.high), l: num(b.low), c: num(b.close), v: num(b.volume) || 0 }))
    .filter((b) => b.c != null).sort((a, b) => a.t.localeCompare(b.t));
  return { time: sorted.map((b) => b.t), open: sorted.map((b) => b.o), high: sorted.map((b) => b.h), low: sorted.map((b) => b.l), close: sorted.map((b) => b.c), volume: sorted.map((b) => b.v) };
}
async function ibkr(tool, args) {
  if (Number(args.contract_id) === BTC_CID) {
    if (tool === 'get_price_history') return args.step === 'ONE_DAY' ? cdcCandles('1D', Math.min(Number(args.step_count) || 300, 300)) : cdcCandles('1m', Math.min(Number(args.step_count) || 1000, 1500));
    noDisp('IBKR BTC ' + tool);
  }
  if (tool === 'get_price_history') {
    const sym = CID[args.contract_id]; if (!sym) noDisp('Contrato IBKR ' + args.contract_id);
    if (args.step === 'ONE_DAY') return barsCols(sym, 'D', Math.min(Number(args.step_count) || 300, 1200));
    return barsCols(sym, 'M1', 1200); // ~3 regular sessions of 1-min bars
  }
  if (tool === 'get_price_snapshot') {
    const sym = CID[args.contract_id]; if (!sym) noDisp('Contrato IBKR ' + args.contract_id);
    const names = args.market_data_names || [];
    const out = {};
    if (names.includes('last') || names.includes('bid_ask')) {
      const q = (await webull('get_stock_snapshot', { symbols: sym, category: 'US_STOCK' }))[0] || {};
      out.last = { price: num(q.price) };
      if (q.bid != null && q.ask != null) out['bid-ask'] = { bid: num(q.bid), ask: num(q.ask) };
    }
    if (names.includes('implied_vol_underlying') || names.includes('historical_vol')) {
      const [iv, hv] = await Promise.all([atmIv(sym).catch(() => null), hv30(sym).catch(() => null)]);
      out['implied-vol-underlying'] = { annual_iv: iv, daily_iv: iv != null ? iv / Math.sqrt(252) : null };
      // No IV history from Webull: rank today's IV against the stock's own 30-day realized volatility over 13/26/52 weeks.
      out['implied-volatility-percentile'] = iv != null ? await hvRank(sym, iv).catch(() => ({})) : {};
      out['historical-vol'] = { annual_pct: hv };
      if (iv == null && hv == null) throw new SourceError('sin_datos', 'Sin IV ni HV para ' + sym);
    }
    return out;
  }
  noDisp('IBKR ' + tool); // option fallbacks come with the IBKR phase
}

// ATM implied volatility of the first expiration at least 5 days out (0DTE IV is too noisy), average of call and put.
const etDate = (ms) => new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York' }).format(new Date(ms));
async function atmIv(sym) {
  return cached('atmiv' + sym, 300000, async () => {
    const q = (await webull('get_stock_snapshot', { symbols: sym, category: 'US_STOCK' }))[0] || {};
    const spot = num(q.price); if (!spot) return null;
    const from = etDate(Date.now() + 5 * 86400000), until = etDate(Date.now() + 40 * 86400000);
    const cs = list(await wb('get_option_contracts', { category: 'US_OPTION', underlying_symbols: sym, end_date: until,
      strike_price_gte: String(Math.floor(spot * 0.985)), strike_price_lte: String(Math.ceil(spot * 1.015)), page_size: 200 }, 3600000))
      .filter((c) => (c.root_symbol === sym || c.underlying_symbol === sym) && c.expiration_date >= from); // 5+ days out: near-dated IV is inflated
    if (!cs.length) return null;
    const exp = cs.map((c) => c.expiration_date).sort()[0];
    const at = cs.filter((c) => c.expiration_date === exp);
    const best = (type) => at.filter((c) => c.option_type === type).sort((a, b) => Math.abs(num(a.strike_price) - spot) - Math.abs(num(b.strike_price) - spot))[0];
    const legs = [best('CALL'), best('PUT')].filter(Boolean);
    if (!legs.length) return null;
    const snaps = list(await wb('get_option_snapshot', { category: 'US_OPTION', symbols: legs.map((c) => c.symbol).join(',') }, 60000));
    const ivs = snaps.map((s) => num(s.imp_vol)).filter((v) => v != null && v > 0 && v < 5);
    return ivs.length ? ivs.reduce((a, b) => a + b, 0) / ivs.length : null;
  });
}
async function hvSeries(sym) {
  return cached('hvser' + sym, 3600000, async () => {
    const c = (await barsCols(sym, 'D', 300)).close.filter((x) => x > 0);
    const r = c.slice(1).map((x, i) => Math.log(x / c[i])), out = [];
    for (let i = 20; i <= r.length; i++) {
      const w = r.slice(i - 20, i), m = w.reduce((a, b) => a + b, 0) / 20;
      out.push(Math.sqrt(w.reduce((a, b) => a + (b - m) ** 2, 0) / 19) * Math.sqrt(252));
    }
    return out; // one 20-day realized vol per trading day, oldest first
  });
}
async function hvRank(sym, iv) {
  const s = await hvSeries(sym);
  const rank = (n) => { const w = s.slice(-n); return w.length >= Math.min(n, 40) ? w.filter((v) => v <= iv).length / w.length : null; };
  return { high_52w: rank(252), high_26w: rank(126), high_13w: rank(63) };
}
async function hv30(sym) {
  const d = await barsCols(sym, 'D', 40);
  const c = d.close.filter((x) => x > 0).slice(-31);
  if (c.length < 21) return null;
  const r = c.slice(1).map((x, i) => Math.log(x / c[i]));
  const m = r.reduce((a, b) => a + b, 0) / r.length;
  return Math.sqrt(r.reduce((a, b) => a + (b - m) ** 2, 0) / (r.length - 1)) * Math.sqrt(252);
}

// ---- TradingView -> Webull ----
async function tradingview(tool, args) {
  if (tool === 'mcp-tv-get-symbol-data-batch') {
    const map = Object.fromEntries((args.symbols || []).map((s) => [String(s).split(':').pop(), s]));
    const syms = Object.keys(map).filter((s) => s !== 'VIX');
    const snaps = await cached('tv_batch' + syms.join(','), TTL.tv_batch, () => webull('get_stock_snapshot', { symbols: syms.join(','), category: 'US_STOCK' }));
    const data = {};
    for (const q of snaps) { const tv = map[q.symbol]; if (tv) data[tv] = { name: q.symbol, close: num(q.price), change: num(q.change_ratio) != null ? num(q.change_ratio) * 100 : null }; }
    return { data };
  }
  if (tool === 'mcp-tv-get-ohlcv') {
    // 5-min history for the level backtest: page back through Webull (1200 bars per call).
    const sym = String(args.symbol || '').split(':').pop(), want = Math.min(Number(args.count) || 5000, 8000);
    return cached('tv_ohlcv' + sym + want, TTL.tv_ohlcv, async () => {
      const seen = new Map(); let end = null;
      for (let i = 0; i < 7 && seen.size < want; i++) {
        const res = await wbRaw('get_stock_bars', { symbols: [sym], category: 'US_STOCK', timespan: 'M5', count: '1200', trading_sessions: 'RTH', ...(end ? { end_time: end } : {}) });
        const rows = (list(res).find((x) => x.symbol === sym) || {}).result || [];
        if (!rows.length) break;
        let oldest = Infinity;
        for (const b of rows) { const t = Date.parse(b.time); oldest = Math.min(oldest, t); seen.set(t, b); }
        if (!isFinite(oldest) || (end && oldest >= end)) break;
        end = oldest - 1;
      }
      const s = [...seen.entries()].sort((a, b) => a[0] - b[0]).map(([t, b]) => ({ t: t / 1000, o: num(b.open), h: num(b.high), l: num(b.low), c: num(b.close), v: num(b.volume) || 0 }));
      return { bars: { t: s.map((b) => b.t), o: s.map((b) => b.o), h: s.map((b) => b.h), l: s.map((b) => b.l), c: s.map((b) => b.c), v: s.map((b) => b.v) } };
    });
  }
  if (tool === 'mcp-tv-get-economic-calendar') return { result: await econCalendar() };
  if (tool === 'mcp-tv-get-earnings-calendar') {
    const syms = (args.symbols || []).map((s) => [String(s).split(':').pop(), s]);
    const out = await Promise.all(syms.map(async ([sym, tv]) => { try { return await nextEarnings(sym, tv); } catch { return null; } }));
    return { data: { earnings: out.filter(Boolean) } };
  }
  if (tool === 'mcp-tv-run-screener') return sectors();
  noDisp('TradingView ' + tool);
}

// Economic calendar (US, today .. +7 days). High importance: Fed decisions/chair, CPI, PPI, PCE, jobs, GDP, retail sales, ISM, JOLTS.
const HIGH = /(FOMC|Fed(eral)? (Funds|Interest Rate)|Interest Rate Decision|Powell|Fed Chair|\bCPI\b|Consumer Price|\bPPI\b|Producer Price|\bPCE\b|Nonfarm|Non-Farm|Payrolls|Unemployment Rate|\bGDP\b|Retail Sales|\bISM\b|JOLTS|Jobless Claims)/i;
const pick = (o, ks) => { for (const k of ks) if (o[k] != null && o[k] !== '') return o[k]; return null; };
async function econCalendar() {
  return cached('econ', 600000, async () => {
    const start = etDate(Date.now() - 86400000), end = etDate(Date.now() + 7 * 86400000);
    const rows = []; let key = null;
    for (let i = 0; i < 6; i++) {
      const page = await wbRaw('get_macroeconomic_calendar', { region: 'US', start_date: start, end_date: end, ...(key ? { pagination_key: key } : {}) });
      rows.push(...list(page)); key = page && page.pagination_key; if (!key) break;
    }
    return rows.filter((e) => e.publish_time && e.event_name).map((e) => ({
      date: new Date(e.publish_time).toISOString(), title: e.event_name,
      importance: HIGH.test(e.event_name) ? 1 : 0,
      actual: pick(e, ['actual_value', 'actual', 'value']), forecast: pick(e, ['forecast_value', 'consensus_value', 'forecast', 'consensus', 'estimate_value']),
      previous: pick(e, ['prior_value', 'previous_value', 'previous']), unit: e.unit || '',
    }));
  });
}

// Next earnings date per ticker (Webull gives the date, not the hour).
async function nextEarnings(sym, tv) {
  const rows = list(await wb('get_stock_earnings_calendar', { symbol: sym, category: 'US_STOCK' }, 6 * 3600000));
  const today = etDate(Date.now());
  const next = rows.filter((r) => r.expected_publish_date && r.expected_publish_date >= today && (r.eps_actual == null || r.eps_actual === ''))
    .sort((a, b) => a.expected_publish_date.localeCompare(b.expected_publish_date))[0];
  if (!next) return null;
  return { symbol: tv, name: sym, release_next_date: next.expected_publish_date, release_next_at: next.expected_publish_date + 'T17:00:00Z',
    time_unknown: true, next_date_confirmed: false, eps_forecast_next_fq: num(next.eps_est), revenue_forecast_next_fq: num(next.rev_est) };
}

// Market sectors (Webull's own industry groups) + which group each panel ticker belongs to (looked up once a day).
async function sectors() {
  const secs = list(await wb('get_market_sectors', { category: 'US_STOCK' }, 300000));
  const of = await cached('sector_of', 24 * 3600000, async () => {
    const m = {};
    for (const s of secs) {
      const det = await wbRaw('get_market_sectors_detail', { sector_id: s.id, category: 'US_STOCK', sort_by: 'MARKET_VALUE', direction: 'DESC', page_size: 60 }).catch(() => null);
      for (const r of (det && det.data) || []) if (PANEL.includes(r.symbol)) m[r.symbol] = s.name;
    }
    return m;
  });
  const top = await cached('sector_top', 300000, async () => {
    const out = {};
    for (const s of secs.slice(0, 12)) {
      const det = await wbRaw('get_market_sectors_detail', { sector_id: s.id, category: 'US_STOCK', sort_by: 'MARKET_VALUE', direction: 'DESC', page_size: 3 }).catch(() => null);
      out[s.name] = ((det && det.data) || []).map((r) => r.symbol + ' ' + ((num(r.change_ratio) || 0) * 100 >= 0 ? '+' : '') + ((num(r.change_ratio) || 0) * 100).toFixed(1) + '%');
    }
    return out;
  });
  return { sectors: secs.map((s) => ({ name: s.name, w: num(s.market_value) || 0, chg: (num(s.change_ratio) || 0) * 100,
    up: Number(s.advanced) || 0, n: (Number(s.advanced) || 0) + (Number(s.declined) || 0) + (Number(s.flat) || 0), top: top[s.name] || [] })), of };
}

export async function callTool(server, tool, args) {
  if (server === 'Webull') return webull(tool, args || {});
  if (server === 'Interactive Brokers (IBKR)') return ibkr(tool, args || {});
  if (server === 'Trading view') return tradingview(tool, args || {});
  if (server === 'Crypto.com') return cryptocom(tool, args || {});
  noDisp(server);
}
// Regular session clock in New York time (holidays fall back to HTTP anyway: the stream stays silent).
const nyFmt = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
function regularSession(ms = Date.now()) {
  const p = Object.fromEntries(nyFmt.formatToParts(new Date(ms)).map((x) => [x.type, x.value]));
  const min = Number(p.hour) * 60 + Number(p.minute);
  return !['Sat', 'Sun'].includes(p.weekday) && min >= 570 && min < 960;
}
// Latest streamed snapshots from the bridge (memory only, no Webull call). Refreshed at most twice a second.
async function streamState() {
  try { return await cached('stream', 500, async () => (await fetch(BRIDGE + '/stream', { signal: AbortSignal.timeout(2000) })).json()); } catch { return null; }
}
export async function streamInfo() {
  const s = await streamState();
  return s ? { enUso: regularSession() && !!s.connected, horario: '9:30-16:00 ET', conectado: !!s.connected, mensajes: s.msgs, ultimo: s.last ? new Date(s.last).toISOString() : null, simbolos: (s.data || []).length, error: s.error } : { conectado: false };
}
export async function bridgeHealth() {
  try { const r = await fetch(BRIDGE + '/salud', { signal: AbortSignal.timeout(3000) }); return r.ok; } catch { return false; }
}
