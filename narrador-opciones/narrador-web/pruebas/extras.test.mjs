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
