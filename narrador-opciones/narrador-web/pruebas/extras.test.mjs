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
