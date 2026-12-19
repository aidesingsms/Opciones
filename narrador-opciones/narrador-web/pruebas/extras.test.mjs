// Pruebas de la lógica de extras de aidesing.html (Aidesing Bitcoin Predictions). Correr: node --test pruebas/
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const HTML = readFileSync(new URL('../aidesing.html', import.meta.url), 'utf8');

function cargarExtras() {
  const a = HTML.indexOf('/* extras v1 inicio */'), b = HTML.indexOf('/* extras v1 fin */');
  assert.ok(a >= 0 && b > a, 'falta el bloque de extras');
  const ctx = {};
  vm.runInNewContext(HTML.slice(a, b) + '\n;Object.assign(this, { EXTRAS, giro: typeof giro === "function" ? giro : undefined, ballenas: typeof ballenas === "function" ? ballenas : undefined, nivelesHTF: typeof nivelesHTF === "function" ? nivelesHTF : undefined, rebotes: typeof rebotes === "function" ? rebotes : undefined });', ctx);
  return ctx;
}

test('nombre y bloque de extras', () => {
  assert.ok(HTML.includes('<title>Aidesing Bitcoin Predictions · BTC 5m · 15m</title>'));
  assert.ok(HTML.includes('<h1>AIDESING BITCOIN PREDICTIONS</h1>'));
  assert.ok(HTML.includes('POLYMARKET · KALSHI · BTC 5M · 15M'));
  assert.ok(HTML.includes("'Aidesing Bitcoin Predictions · ' + S.activo + ' 5m · 15m'"));
  assert.equal(cargarExtras().EXTRAS.giroUmbral, 0.70);
});

export { cargarExtras };

// ---------- Task 2: giro ----------
const vacio = () => ({ ventana: null, fuerte: null, hechos: [] });
function pasos(serie, ventana = 1) {
  const { giro } = cargarExtras(); let e = vacio(), lados = [];
  for (const [v, p] of serie.map((x) => (Array.isArray(x) ? x : [ventana, x]))) { const r = giro(e, v, p, 0.70); e = r.estado; lados.push(r.lado); }
  return { lados, e };
}
test('primer lado fuerte no es giro', () => { const r = pasos([0.80]); assert.deepEqual(r.lados, [null]); assert.equal(r.e.fuerte, 'u'); });
test('giro de u a d', () => assert.deepEqual(pasos([0.80, 0.25]).lados, [null, 'd']));
test('un rayo por ventana y lado', () => assert.deepEqual(pasos([0.80, 0.25, 0.75, 0.20]).lados, [null, 'd', 'u', null]));
test('ventana nueva reinicia', () => { const r = pasos([[1, 0.80], [1, 0.25], [2, 0.20]]); assert.deepEqual(r.lados, [null, 'd', null]); assert.equal(r.e.fuerte, 'd'); });
test('zona media no cambia el lado fuerte', () => assert.deepEqual(pasos([0.80, 0.50, 0.80]).lados, [null, null, null]));
test('pUp nulo no hace nada', () => { const r = pasos([0.80, null, 0.25]); assert.deepEqual(r.lados, [null, null, 'd']); });
test('sin aviso al cargar: entrar a mitad de ventana con lado fuerte no da rayo', () => assert.deepEqual(pasos([0.20, 0.22]).lados, [null, null]));

// ---------- Task 3: entradas grandes ----------
const tk = (t, p, v, s) => ({ t, p, v, s });
test('suma por lado y tramo', () => {
  const r = cargarExtras().ballenas([tk(10000, 45000, 1.2, 1), tk(12000, 45010, 0.9, 1)], 2, 5000);
  assert.equal(r.length, 1); assert.equal(r[0].lado, 'u'); assert.ok(Math.abs(r[0].btc - 2.1) < 1e-9);
  assert.ok(Math.abs(r[0].usd - (45000 * 1.2 + 45010 * 0.9)) < 1e-6); assert.equal(r[0].k, 'u|10000');
});
test('debajo del umbral no avisa', () => assert.equal(cargarExtras().ballenas([tk(10000, 45000, 1.9, 1)], 2, 5000).length, 0));
test('lados no se mezclan', () => assert.equal(cargarExtras().ballenas([tk(10000, 45000, 1.5, 1), tk(11000, 45000, 1.5, -1)], 2, 5000).length, 0));
test('sin duplicados', () => assert.equal(cargarExtras().ballenas([tk(10000, 45000, 1.5, 1), tk(10000, 45000, 1.5, 1)], 2, 5000).length, 0));
test('venta grande es lado d', () => { const r = cargarExtras().ballenas([tk(20000, 45000, 3, -1)], 2, 5000); assert.equal(r[0].lado, 'd'); assert.equal(r[0].k, 'd|20000'); });

// ---------- Task 4: niveles y rebotes ----------
const v = (h, l) => ({ h, l });
test('pivotes arriba y abajo', () => {
  // picos en 110 y 120, valles en 90 y 80 (2 velas a cada lado)
  const B = [v(100, 95), v(102, 96), v(110, 99), v(103, 97), v(101, 94),
             v(99, 92), v(98, 90), v(100, 93), v(101, 95), v(105, 99),
             v(108, 100), v(120, 104), v(109, 101), v(104, 96), v(100, 85),
             v(98, 80), v(99, 86), v(101, 92)];
  const r = cargarExtras().nivelesHTF(B, 100, 2);
  assert.deepEqual(Array.from(r.res), [110, 120]); assert.deepEqual(Array.from(r.sup), [90, 80]);
});
test('sin velas', () => { const r = cargarExtras().nivelesHTF([], 100, 2); assert.deepEqual([Array.from(r.res), Array.from(r.sup)], [[], []]); });
test('precio nulo no falla', () => { const r = cargarExtras().nivelesHTF([v(1, 0)], null, 2); assert.deepEqual([Array.from(r.res), Array.from(r.sup)], [[], []]); });
const vela = (o, h, l, c, t = 60000) => ({ t, o, h, l, c });
test('rebote alcista', () => { const r = cargarExtras().rebotes([vela(100.2, 100.3, 99.98, 100.10)], [100], 0.0003); assert.equal(r.length, 1); assert.equal(r[0].lado, 'u'); assert.equal(r[0].nivel, 100); });
test('rebote bajista', () => { const r = cargarExtras().rebotes([vela(99.8, 100.02, 99.7, 99.90)], [100], 0.0003); assert.equal(r.length, 1); assert.equal(r[0].lado, 'd'); });
test('toque sin alejarse no es rebote', () => assert.equal(cargarExtras().rebotes([vela(100.05, 100.06, 99.99, 100.01)], [100], 0.0003).length, 0));

// ---------- Revisión final: rebotes repetidos ----------
test('rebotes seguidos en el mismo nivel cuentan una vez cada 5 velas', () => {
  const B = [0, 1, 2, 3, 4, 5, 6].map((i) => vela(100.2, 100.3, 99.98, 100.10, (i + 1) * 60000));
  const r = cargarExtras().rebotes(B, [100], 0.0003);
  assert.deepEqual(Array.from(r, (x) => x.bt), [60000, 360000]);   // velas 1 y 6
});
