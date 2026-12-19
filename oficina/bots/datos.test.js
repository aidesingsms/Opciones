// Pruebas de la lógica de la app Bots BTC: node --test oficina/bots/datos.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const { diaET, resumirKalshi, resumirPM } = require("./datos.js");

// 19-dic-2026 12:00 ET = 17:00 UTC
const AHORA = Date.UTC(2026, 11, 19, 17, 0, 0);

function kalshi(extra = {}) {
  return {
    ok: true, parado: false,
    estado: { ts: AHORA - 5000, parado: false, en_juego: 0, ultimo: "vigilando",
      hoy: { dia: "2026-12-19", operaciones: 9, ganadas: 8, perdidas: 1, acierto: 0.889, pnl: 4.59 } },
    ops: [
      { ts_et: "2026-12-19 10:00:00", lado: "UP", llenado: "22.0", precio_prom: "0.88", pnl: "2.47", venta_q: "", nota: "llenada" },
      { ts_et: "2026-12-19 11:00:00", lado: "DOWN", llenado: "22.0", precio_prom: "0.88", pnl: "-9.36", venta_q: "22", nota: "stop" },
      { ts_et: "2026-12-19 11:30:00", lado: "UP", llenado: "", precio_prom: "", pnl: "", venta_q: "", nota: "faltaban 28 s" },
    ],
    ...extra,
  };
}

function pm(curva, extra = {}) {
  return {
    ok: true, vivo: true, parado: false,
    latido: { ts: AHORA - 3000, limite_alcanzado: false, en_juego: 0, ultimo: "11:42 SIN OPERAR" },
    curva,
    operaciones: [
      { ts_et: "2026-12-19 11:42:43", lado: "UP", llenado: "", precio_prom: "", pnl: "", nota: "faltaban 28 s" },
      { ts_et: "2026-12-19 10:52:36", lado: "UP", llenado: "22", precio_prom: "0.86", pnl: "2.90", nota: "llenada" },
      { ts_et: "2026-12-19 04:42:25", lado: "UP", llenado: "22", precio_prom: "0.86", pnl: "-16.62", nota: "llenada · VENDIDA POR STOP" },
    ],
    ...extra,
  };
}

test("diaET usa la hora de Nueva York", () => {
  assert.equal(diaET(Date.UTC(2026, 11, 20, 3, 0, 0)), "2026-12-19"); // 22:00 ET del 19
});

test("kalshi_hoy", () => {
  const b = resumirKalshi(kalshi(), AHORA);
  assert.equal(b.opsHoy, 9);
  assert.equal(b.ganadasHoy, 8);
  assert.equal(b.pnlHoy, 4.59);
  assert.equal(b.estado, "operando");
});

test("kalshi_stop", () => {
  const b = resumirKalshi(kalshi(), AHORA);
  assert.equal(b.ultimas.length, 2);
  assert.equal(b.ultimas[0].ts, "2026-12-19 11:00:00"); // la más nueva primero
  assert.equal(b.ultimas[0].stop, true);
  assert.equal(b.ultimas[0].pnl, -9.36);
  assert.equal(b.ultimas[1].stop, false);
});

test("estado_sin_latido, parado y posición", () => {
  const viejo = kalshi(); viejo.estado.ts = AHORA - 180000;
  assert.equal(resumirKalshi(viejo, AHORA).estado, "sin_latido");
  assert.equal(resumirKalshi(kalshi({ parado: true }), AHORA).estado, "parado");
  const abierta = kalshi(); abierta.estado.en_juego = 18.5;
  assert.equal(resumirKalshi(abierta, AHORA).estado, "posicion");
});

test("kalshi sin datos de hoy no da NaN", () => {
  const k = kalshi(); delete k.estado.hoy;
  const b = resumirKalshi(k, AHORA);
  assert.equal(b.opsHoy, 0);
  assert.equal(b.pnlHoy, 0);
});

test("pm_hoy_curva", () => {
  const b = resumirPM(pm([
    { t: "2026-12-18 23:00:00", pnl: -34.63 },
    { t: "2026-12-19 10:13:39", pnl: -31.94 },
    { t: "2026-12-19 10:52:36", pnl: -29.04 },
  ]), AHORA);
  assert.equal(b.pnlHoy, 5.59);
  assert.equal(b.opsHoy, 2);
  assert.equal(b.ganadasHoy, 2);
});

test("pm_hoy_primer_dia", () => {
  const b = resumirPM(pm([{ t: "2026-12-19 01:00:00", pnl: 0.21 }, { t: "2026-12-19 02:00:00", pnl: 0.49 }]), AHORA);
  assert.equal(b.pnlHoy, 0.49);
  assert.equal(b.opsHoy, 2);
  assert.equal(b.ganadasHoy, 2);
});

test("pm_sin_ops", () => {
  const b = resumirPM(pm([{ t: "2026-12-18 10:00:00", pnl: -3 }]), AHORA);
  assert.equal(b.pnlHoy, 0);
  assert.equal(b.opsHoy, 0);
  assert.equal(b.ganadasHoy, 0);
});

test("pm_ultimas y sin latido", () => {
  const b = resumirPM(pm([]), AHORA);
  assert.equal(b.ultimas.length, 2);
  assert.equal(b.ultimas[0].pnl, 2.9);
  assert.equal(b.ultimas[1].stop, true);
  assert.equal(resumirPM(pm([], { vivo: false }), AHORA).estado, "sin_latido");
  assert.equal(resumirPM(pm([], { parado: true }), AHORA).estado, "parado");
});
