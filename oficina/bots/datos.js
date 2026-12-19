// app Bots BTC v1 · lógica de datos (sin dependencias). En el navegador deja funciones globales;
// en node se usa con require() para las pruebas (datos.test.js).
(function (raiz) {
  const LATIDO_MAX_MS = 120000;   // más viejo que esto = bot sin latido
  const MAX_ULTIMAS = 10;

  /** @param {number} ms @returns {string} AAAA-MM-DD en hora de Nueva York */
  function diaET(ms) {
    return new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(new Date(ms));
  }

  const num = (x) => { const n = parseFloat(x); return Number.isFinite(n) ? n : null; };
  const r2 = (x) => Math.round(x * 100) / 100;

  function estadoDe(parado, latidoTs, vivo, enJuego, ahoraMs) {
    if (parado) return "parado";
    if (!vivo || !latidoTs || ahoraMs - latidoTs > LATIDO_MAX_MS) return "sin_latido";
    if ((num(enJuego) || 0) > 0) return "posicion";
    return "operando";
  }

  /** Operaciones llenadas con resultado, la más nueva primero. */
  function ultimasDe(filas, esStop) {
    return (filas || [])
      .filter((o) => (num(o.llenado) || 0) > 0 && num(o.pnl) !== null)
      .map((o) => ({ ts: o.ts_et, lado: o.lado, precio: num(o.precio_prom), pnl: num(o.pnl), stop: esStop(o) }))
      .sort((a, b) => (a.ts < b.ts ? 1 : -1))
      .slice(0, MAX_ULTIMAS);
  }

  /** @returns {{nombre, estado, pnlHoy, opsHoy, ganadasHoy, ultimo, ultimas}} */
  function resumirKalshi(api, ahoraMs) {
    const e = api.estado || {};
    const hoy = e.hoy && e.hoy.dia === diaET(ahoraMs) ? e.hoy : {};
    return {
      nombre: "Kalshi",
      estado: estadoDe(api.parado || e.parado, e.ts, true, e.en_juego, ahoraMs),
      pnlHoy: r2(num(hoy.pnl) || 0),
      opsHoy: num(hoy.operaciones) || 0,
      ganadasHoy: num(hoy.ganadas) || 0,
      ultimo: e.ultimo || "",
      ultimas: ultimasDe(api.ops, (o) => String(o.venta_q || "").trim() !== ""),
    };
  }

  function resumirPM(api, ahoraMs) {
    const l = api.latido || {};
    const hoy = diaET(ahoraMs);
    const curva = api.curva || [];
    const deHoy = curva.filter((c) => String(c.t).slice(0, 10) === hoy);
    const antes = curva.filter((c) => String(c.t).slice(0, 10) < hoy);
    const base = antes.length ? num(antes[antes.length - 1].pnl) || 0 : 0;
    let prev = base, ganadas = 0;
    for (const c of deHoy) { const v = num(c.pnl) || 0; if (v > prev) ganadas++; prev = v; }
    return {
      nombre: "Polymarket",
      estado: estadoDe(api.parado || l.parado || l.limite_alcanzado, l.ts, api.vivo, l.en_juego, ahoraMs),
      pnlHoy: deHoy.length ? r2(prev - base) : 0,
      opsHoy: deHoy.length,
      ganadasHoy: ganadas,
      ultimo: l.ultimo || "",
      ultimas: ultimasDe(api.operaciones, (o) => /stop/i.test(o.nota || "")),
    };
  }

  const api = { diaET, resumirKalshi, resumirPM };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else Object.assign(raiz, api);
})(typeof globalThis !== "undefined" ? globalThis : this);
