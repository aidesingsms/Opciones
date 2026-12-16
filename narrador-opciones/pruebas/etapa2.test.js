// quantiva-e2 v1 — pruebas de las funciones puras de los bloques quantiva-e1 y quantiva-e2 de index.html (node --test)
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function bloque(html, ini, fin) {
  const a = html.indexOf(ini), b = html.indexOf(fin);
  assert.ok(a >= 0 && b > a, 'falta el bloque ' + ini);
  return html.slice(a, b);
}
function cargar() {
  const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'index.html'), 'utf8');
  const ctx = { console };
  vm.createContext(ctx);
  vm.runInContext(bloque(html, '// ---------- quantiva-e1 v1', '// ---------- fin quantiva-e1') + '\n'
    + bloque(html, '// ---------- quantiva-e2 v1', '// ---------- fin quantiva-e2') + '\n;this.Q1 = QE1; this.Q2 = QE2;', ctx);
  return ctx;
}
const T0 = 1797600000000;

test('fuenteFlujo', () => {
  const { Q2 } = cargar();
  assert.equal(Q2.fuenteFlujo('SPY', ['SPY', 'QQQ'], false), 'servicio');
  assert.equal(Q2.fuenteFlujo('TSLA', ['SPY', 'QQQ'], false), 'pagina');
  assert.equal(Q2.fuenteFlujo('SPY', ['SPY'], true), 'estimado');
});

test('deltaDesdeTicks', () => {
  const { Q2 } = cargar(); const T0 = 1797600060000;   // múltiplo de 3 min
  const m = Q2.deltaDesdeTicks([{ t: T0 + 1, p: 690, v: 100, s: 1 }, { t: T0 + 2, p: 690, v: 30, s: -1 }, { t: T0 + 3, p: 690, v: 50, s: 0 },
    { t: T0 + 180001, p: 691, v: 10, s: 1 }], 180000);
  assert.deepEqual(Array.from(m.keys()), [T0, T0 + 180000]);
  const a = m.get(T0);
  assert.deepEqual([a.compra, a.venta, a.delta], [100, 30, 70]);
});

test('perfilHvnPoc', () => {
  const { Q2 } = cargar();
  const bars = [];
  for (let i = 0; i < 20; i++) bars.push({ t: T0 + i * 60000, h: 100.2, l: 100.0, c: 100.1, v: 100 });   // nodo en 100.0–100.2
  for (let i = 0; i < 5; i++) bars.push({ t: T0 + (20 + i) * 60000, h: 101.0, l: 100.6, c: 100.8, v: 10 });
  const p = Q2.perfil(bars, 0.1);
  assert.ok(p.poc >= 100.0 && p.poc <= 100.2, 'POC en el nodo: ' + p.poc);
  assert.ok(p.hvn.length >= 1 && p.hvn.length <= 5);
  assert.ok(p.hvn.every((x) => x >= 100.0 && x <= 100.2));
});

test('pocsNoVisitados', () => {
  const { Q2 } = cargar();
  const dia = (d, l, h) => ({ dia: d, bars: [{ t: 0, l, h, c: (l + h) / 2, v: 1000 }] });
  const r = Q2.pocsNoVisitados([dia('2026-12-14', 100, 100.2), dia('2026-12-15', 105, 105.2)], [{ t: 0, l: 104.9, h: 106, c: 105.5, v: 10 }]);
  assert.equal(r.length, 1);
  assert.equal(r[0].dia, '2026-12-14');
  assert.ok(Math.abs(r[0].poc - 100.1) < 0.11);
});

test('textoFootprint', () => {
  const { Q2 } = cargar();
  assert.equal(Q2.textoFootprint(1200, 80), '1.2k×80');
  assert.equal(Q2.textoFootprint(1000, 0), '1k×0');
  assert.equal(Q2.textoFootprint(15, 2500000), '15×2.5M');
});

test('modosE2', () => {
  const { Q1 } = cargar();
  const ind = { bb: 1, vwap: 1, vol: 1, vp: 1, ob: 1, delta: 0, grandes: 0, evflujo: 0, hvn: 1, pocv: 0, fprint: 0 };
  const f = Q1.aplicarModo('flujo', ind);
  assert.equal(f.delta, true); assert.equal(f.grandes, true); assert.equal(f.hvn, false);
  const n = Q1.aplicarModo('niveles', ind);
  assert.equal(n.hvn, true); assert.equal(n.pocv, true); assert.equal(n.delta, false);
});
