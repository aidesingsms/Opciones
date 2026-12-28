// etrade v3 — datos de mercado y cierre del día para el puente E*TRADE (solo lectura, nunca opera)
//
//   prima({ticker, lado, precio})  -> contrato ATM del vencimiento más cercano (0DTE o el siguiente)
//   resumen(fecha)                 -> trades del día emparejados por contrato, P&L neto, comisiones y saldo
//
// Firma las peticiones con el mismo token diario de /etrade (código del paquete etrade-mcp).

const SOLO_DIGITOS = /^\d{4}-\d{2}-\d{2}$/;

export function crearMercado({ PKG, envEtrade, estadoToken, llamarHerramienta, log }) {
  let modulo = null;
  const cargar = async () => (modulo ??= await import(`${PKG}/index.js`));
  const cacheVenc = new Map(); // "SPY|2026-12-01" -> ["2026-12-01", ...]

  async function etGet(ruta, params = {}) {
    const m = await cargar();
    const cfg = m.loadEnv(envEtrade());
    const tok = m.readToken(cfg.tokenFilePath);
    if (!tok) throw new Error("sin sesión de E*TRADE");
    const base = process.env.ETRADE_API_BASE_PRUEBA || cfg.apiBaseUrl;
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "")
      .map(([k, v]) => [k, String(v)])).toString();
    const url = `${base}${ruta}${qs ? "?" + qs : ""}`;
    const auth = m.signRequest({ consumerKey: cfg.consumerKey, consumerSecret: cfg.consumerSecret }, tok, { url, method: "GET" });
    const res = await fetch(url, { headers: { Authorization: auth, Accept: "application/json" }, signal: AbortSignal.timeout(8000) });
    const texto = await res.text();
    if (!res.ok) throw new Error(`E*TRADE ${res.status}: ${texto.slice(0, 200)}`);
    return texto ? JSON.parse(texto) : {};
  }

  const lista = (x) => (Array.isArray(x) ? x : x ? [x] : []);
  const num = (x) => (x === undefined || x === null || x === "" || Number.isNaN(Number(x)) ? null : Number(x));
  const hoyET = () => new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(new Date());
  const redondear = (x) => Math.round(x * 100) / 100;
  const dos = (n) => String(n).padStart(2, "0");

  async function vencimientos(ticker) {
    const clave = `${ticker}|${hoyET()}`;
    if (cacheVenc.has(clave)) return cacheVenc.get(clave);
    const r = await etGet("/v1/market/optionexpiredate", { symbol: ticker, expiryType: "ALL" });
    const fechas = lista(r?.OptionExpireDateResponse?.ExpirationDate)
      .map((d) => `${d.year}-${dos(d.month)}-${dos(d.day)}`).sort();
    if (fechas.length) cacheVenc.set(clave, fechas);
    return fechas;
  }

  function pata(par, lado) {
    return lado === "CALL" ? (par.Call || par.call || par.optioncall || par.OptionCall)
                           : (par.Put || par.put || par.optionPut || par.optionput || par.OptionPut);
  }

  async function prima({ ticker, lado, precio }) {
    ticker = String(ticker || "").toUpperCase();
    lado = String(lado || "").toUpperCase();
    precio = num(precio);
    if (!/^[A-Z.]{1,6}$/.test(ticker) || !["CALL", "PUT"].includes(lado) || !precio) {
      return { ok: false, error: "parámetros: ticker, lado=CALL|PUT, precio" };
    }
    if (!estadoToken().valido) return { ok: false, error: "sin sesión de E*TRADE (escribe /etrade en Vigía)" };
    const hoy = hoyET();
    const venc = (await vencimientos(ticker)).find((f) => f >= hoy);
    if (!venc) return { ok: false, error: `sin vencimientos para ${ticker}` };
    const [y, mo, d] = venc.split("-").map(Number);
    const r = await etGet("/v1/market/optionchains", {
      symbol: ticker, expiryYear: y, expiryMonth: mo, expiryDay: d, strikePriceNear: precio.toFixed(2),
      noOfStrikes: 6, includeWeekly: "true", skipAdjusted: "true", chainType: lado, priceType: "ATNM",
    });
    const cr = r?.OptionChainResponse || {};
    const patas = lista(cr.OptionPair).map((p) => pata(p, lado)).filter((p) => p && num(p.strikePrice) !== null);
    if (!patas.length) return { ok: false, error: `cadena vacía para ${ticker} ${venc}` };
    const atm = patas.reduce((a, b) => (Math.abs(num(b.strikePrice) - precio) < Math.abs(num(a.strikePrice) - precio) ? b : a));
    const g = atm.OptionGreeks || atm.optionGreek || atm.OptionGreek || atm.optionGreeks || {};
    const bid = num(atm.bid), ask = num(atm.ask);
    const mid = bid !== null && ask !== null ? (bid + ask) / 2 : null;
    const dte = Math.round((Date.parse(venc) - Date.parse(hoy)) / 86400000);
    return {
      ok: true, ticker, lado, precio_subyacente: precio, vence: venc, dte,
      strike: num(atm.strikePrice), contrato: `${ticker} ${num(atm.strikePrice)} ${lado} ${venc.slice(5).replace("-", "/")}`,
      osi: atm.osiKey || atm.symbol || null, bid, ask,
      mid: mid === null ? null : Math.round(mid * 1000) / 1000,
      spread_pct: mid ? Math.round(((ask - bid) / mid) * 10000) / 100 : null,
      ultimo: num(atm.lastPrice), volumen: num(atm.volume), oi: num(atm.openInterest),
      delta: num(g.delta), gamma: num(g.gamma), theta: num(g.theta), vega: num(g.vega), iv: num(g.iv),
      quote_type: cr.quoteType || null, ts: new Date().toISOString(),
    };
  }

  // ---------- cierre del día ----------
  async function herramienta(nombre, args) {
    const r = await llamarHerramienta(nombre, args);
    const texto = (r?.content || []).map((c) => c.text || "").join("");
    if (r?.isError) {
      if (/Unexpected end of JSON input/i.test(texto)) return null; // E*TRADE responde vacío cuando no hay movimientos
      throw new Error(texto.slice(0, 200) || `${nombre} falló`);
    }
    try { return JSON.parse(texto); } catch { return null; }
  }

  function emparejar(txs) {
    const porContrato = new Map();
    for (const t of txs) {
      const b = t.brokerage || {}, p = b.product || {};
      const q = num(b.quantity);
      if (!p.symbol || !q) continue;
      const esOpcion = p.securityType === "OPTN";
      const clave = esOpcion
        ? `${p.symbol}|${p.callPut}|${p.strikePrice}|${p.expiryYear}-${p.expiryMonth}-${p.expiryDay}`
        : `${p.symbol}|ACCION`;
      if (!porContrato.has(clave)) porContrato.set(clave, { p, esOpcion, movs: [] });
      let ms = num(t.transactionDate) || 0;
      if (ms < 1e12) ms *= 1000;
      porContrato.get(clave).movs.push({ ms, q, monto: num(t.amount) || 0, precio: num(b.price), fee: num(b.fee) || 0 });
    }
    const trades = [], abiertas = [];
    for (const { p, esOpcion, movs } of porContrato.values()) {
      movs.sort((a, b) => a.ms - b.ms);
      const etiqueta = esOpcion
        ? `${p.symbol} ${num(p.strikePrice)} ${p.callPut} ${dos(p.expiryMonth)}/${dos(p.expiryDay)}`
        : `${p.symbol} acciones`;
      let pos = 0, actual = null;
      for (const m of movs) {
        if (!actual) actual = { contrato: etiqueta, simbolo: p.symbol, lado: esOpcion ? p.callPut : "ACCION", desde: m.ms, movs: [] };
        actual.movs.push(m);
        pos += m.q;
        if (Math.abs(pos) < 1e-9) {
          const compras = actual.movs.filter((x) => x.q > 0), ventas = actual.movs.filter((x) => x.q < 0);
          const prom = (xs) => { const n = xs.reduce((s, x) => s + Math.abs(x.q), 0); return n ? xs.reduce((s, x) => s + Math.abs(x.q) * (x.precio || 0), 0) / n : null; };
          const pnl = actual.movs.reduce((s, x) => s + x.monto, 0);
          const costo = actual.movs.filter((x) => x.monto < 0).reduce((s, x) => s - x.monto, 0);
          trades.push({
            contrato: actual.contrato, simbolo: actual.simbolo, lado: actual.lado,
            desde: new Date(actual.desde).toISOString(), hasta: new Date(m.ms).toISOString(),
            segundos: Math.round((m.ms - actual.desde) / 1000),
            cantidad: compras.reduce((s, x) => s + x.q, 0) || ventas.reduce((s, x) => s - x.q, 0),
            corto: actual.movs[0].q < 0,
            entrada: actual.movs[0].q > 0 ? prom(compras) : prom(ventas),
            salida: actual.movs[0].q > 0 ? prom(ventas) : prom(compras),
            pnl: Math.round(pnl * 100) / 100,
            pct: costo ? Math.round((pnl / costo) * 1000) / 10 : null,
            comisiones: Math.round(actual.movs.reduce((s, x) => s + x.fee, 0) * 100) / 100,
          });
          actual = null; pos = 0;
        }
      }
      if (actual) {
        abiertas.push({
          contrato: actual.contrato, cantidad: pos, desde: new Date(actual.desde).toISOString(),
          monto: redondear(actual.movs.reduce((s, x) => s + x.monto, 0)), // etrade v4: para unir trades que pasan la noche
          comisiones: redondear(actual.movs.reduce((s, x) => s + x.fee, 0)),
        });
      }
    }
    trades.sort((a, b) => a.desde.localeCompare(b.desde));
    return { trades, abiertas };
  }

  async function resumen(fecha) {
    fecha = SOLO_DIGITOS.test(String(fecha || "")) ? fecha : hoyET();
    if (!estadoToken().valido) return { ok: false, sin_sesion: true, fecha, error: "sin sesión de E*TRADE (escribe /etrade en Vigía)" };
    const [y, mo, d] = fecha.split("-");
    const mmddyyyy = `${mo}${d}${y}`;
    const lc = await herramienta("etrade_list_accounts", {});
    const cuentas = lista(lc?.AccountListResponse?.Accounts?.Account).filter((a) => a.accountStatus === "ACTIVE");
    const salida = [];
    for (const a of cuentas) {
      const cta = String(a.accountId || "").slice(-4);
      let saldo = null;
      try {
        const b = await herramienta("etrade_get_balance", { accountIdKey: a.accountIdKey, instType: a.accountMode === "IRA" ? "IRA" : "BROKERAGE" });
        const c = b?.BalanceResponse?.Computed || {};
        saldo = { valor: num(c.RealTimeValues?.totalAccountValue), efectivo: num(c.cashAvailableForInvestment), poder_compra: num(c.cashBuyingPower) };
      } catch (e) { log(`saldo ••${cta} falló:`, e.message); }
      // etrade v2.1: si E*TRADE no responde los movimientos de una cuenta, se anota y se sigue con las demás
      const txs = [];
      let error = null;
      try {
        let marker;
        for (let i = 0; i < 10; i++) {
          const r = await herramienta("etrade_list_transactions", { accountIdKey: a.accountIdKey, startDate: mmddyyyy, endDate: mmddyyyy, count: 50, ...(marker ? { marker } : {}) });
          const tr = r?.TransactionListResponse;
          txs.push(...lista(tr?.Transaction));
          if (!tr?.moreTransactions || !tr?.marker) break;
          marker = tr.marker;
        }
      } catch (e) {
        error = String(e.message || e).slice(0, 150);
        log(`movimientos ••${cta} sin respuesta:`, error);
      }
      const { trades, abiertas } = emparejar(txs);
      salida.push({
        cuenta: cta, tipo: a.accountType, saldo, trades, abiertas, error,
        pnl: Math.round(trades.reduce((s, t) => s + t.pnl, 0) * 100) / 100,
        comisiones: Math.round(trades.reduce((s, t) => s + t.comisiones, 0) * 100) / 100,
      });
    }
    const todos = salida.flatMap((c) => c.trades);
    return {
      ok: true, fecha, cuentas: salida, n: todos.length, ganadores: todos.filter((t) => t.pnl > 0).length,
      pnl: Math.round(todos.reduce((s, t) => s + t.pnl, 0) * 100) / 100,
      comisiones: Math.round(todos.reduce((s, t) => s + t.comisiones, 0) * 100) / 100,
    };
  }

  // ---------- etrade v3: cotizaciones y cadenas para el conector de Claude ----------
  const SIMBOLO = /^[A-Z.]{1,6}(:\d{4}:\d{1,2}:\d{1,2}:(CALL|PUT):\d+(\.\d+)?)?$/;
  const exigirSesion = () => { if (!estadoToken().valido) throw new Error("La sesión de E*TRADE no está activa. Escribe /etrade en Vigía (Telegram) para iniciar sesión."); };

  function resumirCotizacion(q) {
    const a = q.All || q.Intraday || q.Option || {};
    const p = q.Product || {};
    return {
      simbolo: p.symbol || null, tipo: p.securityType || null,
      ultimo: num(a.lastTrade), bid: num(a.bid), ask: num(a.ask),
      bid_size: num(a.bidSize), ask_size: num(a.askSize),
      apertura: num(a.open), maximo: num(a.high), minimo: num(a.low), cierre_anterior: num(a.previousClose),
      cambio: num(a.changeClose), cambio_pct: num(a.changeClosePercentage),
      volumen: num(a.totalVolume), vwap: num(a.averagePrice ?? a.vwap),
      iv: num(a.impliedVolatility ?? q.Option?.impliedVolatility), oi: num(a.openInterest ?? q.Option?.openInterest),
      hora: q.dateTimeUTC ? new Date(num(q.dateTimeUTC) * 1000).toISOString() : (q.dateTime || null),
      estado: q.quoteStatus || null,
    };
  }

  async function cotizar({ simbolos }) {
    const lista_ = lista(simbolos).map((s) => String(s).trim().toUpperCase()).filter(Boolean);
    if (!lista_.length || lista_.length > 25) throw new Error("simbolos: entre 1 y 25");
    const malos = lista_.filter((s) => !SIMBOLO.test(s));
    if (malos.length) throw new Error(`símbolo inválido: ${malos.join(", ")} (acciones: SPY; opciones: SPY:2026:12:02:CALL:680)`);
    exigirSesion();
    const r = await etGet(`/v1/market/quote/${lista_.map((s) => encodeURIComponent(s).replace(/%3A/gi, ":")).join(",")}`,
      { detailFlag: "ALL" });
    const qr = r?.QuoteResponse || {};
    const avisos = lista(qr.Messages?.Message).map((m) => m.description).filter(Boolean);
    return { cotizaciones: lista(qr.QuoteData).map(resumirCotizacion), ...(avisos.length ? { avisos } : {}) };
  }

  async function vencimientosTool({ simbolo }) {
    const s = String(simbolo || "").trim().toUpperCase();
    if (!/^[A-Z.]{1,6}$/.test(s)) throw new Error("simbolo inválido");
    exigirSesion();
    const hoy = hoyET();
    const fechas = (await vencimientos(s)).filter((f) => f >= hoy);
    return { simbolo: s, hoy, vencimientos: fechas.map((f) => ({ fecha: f, dte: Math.round((Date.parse(f) - Date.parse(hoy)) / 86400000) })) };
  }

  function resumirPata(x) {
    if (!x) return null;
    const g = x.OptionGreeks || x.optionGreek || x.OptionGreek || x.optionGreeks || {};
    const bid = num(x.bid), ask = num(x.ask);
    return {
      osi: x.osiKey || x.symbol || null, bid, ask,
      mid: bid !== null && ask !== null ? Math.round(((bid + ask) / 2) * 1000) / 1000 : null,
      ultimo: num(x.lastPrice), volumen: num(x.volume), oi: num(x.openInterest), itm: x.inTheMoney === "y" || x.inTheMoney === true,
      iv: num(g.iv), delta: num(g.delta), gamma: num(g.gamma), theta: num(g.theta), vega: num(g.vega),
    };
  }

  async function cadena({ simbolo, vencimiento, lado, strike_cerca, num_strikes }) {
    const s = String(simbolo || "").trim().toUpperCase();
    if (!/^[A-Z.]{1,6}$/.test(s)) throw new Error("simbolo inválido");
    const tipo = String(lado || "CALLPUT").toUpperCase();
    if (!["CALL", "PUT", "CALLPUT"].includes(tipo)) throw new Error("lado: CALL, PUT o CALLPUT");
    const n = Math.min(Math.max(Number(num_strikes) || 10, 1), 40);
    exigirSesion();
    const hoy = hoyET();
    let venc = vencimiento ? String(vencimiento) : null;
    if (venc && !SOLO_DIGITOS.test(venc)) throw new Error("vencimiento: AAAA-MM-DD");
    if (!venc) venc = (await vencimientos(s)).find((f) => f >= hoy);
    if (!venc) throw new Error(`sin vencimientos para ${s}`);
    let cerca = num(strike_cerca);
    let subyacente = null;
    if (cerca === null) {
      const q = await cotizar({ simbolos: [s] });
      subyacente = q.cotizaciones[0]?.ultimo ?? null;
      cerca = subyacente;
    }
    const [y, mo, d] = venc.split("-").map(Number);
    const r = await etGet("/v1/market/optionchains", {
      symbol: s, expiryYear: y, expiryMonth: mo, expiryDay: d, chainType: tipo, noOfStrikes: n,
      strikePriceNear: cerca !== null ? cerca.toFixed(2) : undefined, includeWeekly: "true", skipAdjusted: "true", priceType: "ATNM",
    });
    const cr = r?.OptionChainResponse || {};
    const filas = lista(cr.OptionPair).map((p) => {
      const c = pata(p, "CALL"), pu = pata(p, "PUT");
      return { strike: num((c || pu)?.strikePrice), ...(tipo !== "PUT" ? { call: resumirPata(c) } : {}), ...(tipo !== "CALL" ? { put: resumirPata(pu) } : {}) };
    }).filter((f) => f.strike !== null).sort((a, b) => a.strike - b.strike);
    return {
      simbolo: s, vencimiento: venc, dte: Math.round((Date.parse(venc) - Date.parse(hoy)) / 86400000),
      subyacente: subyacente ?? num(cr.nearPrice), tipo_cotizacion: cr.quoteType || null, strikes: filas,
    };
  }

  return { prima, resumen, emparejar, cotizar, vencimientosTool, cadena };
}
