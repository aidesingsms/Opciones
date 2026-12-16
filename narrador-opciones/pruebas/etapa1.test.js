// quantiva-e1 v1 — pruebas de las funciones puras del bloque quantiva-e1 de index.html (node --test)
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function cargar() {
  const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'index.html'), 'utf8');
  const a = html.indexOf('// ---------- quantiva-e1 v1'), b = html.indexOf('// ---------- fin quantiva-e1');
  assert.ok(a >= 0 && b > a, 'falta el bloque quantiva-e1 en index.html');
  const ctx = { console };
  vm.createContext(ctx);
  vm.runInContext(html.slice(a, b) + '\n;this.Q = QE1;', ctx);
  return ctx.Q;
}

test('historialTope', () => {
  const Q = cargar(); let H = [];
  for (let i = 0; i < 65; i++) H = Q.historialAgregar(H, { at: i, title: 't' + i, text: 'x', key: 'k' + i });
  assert.equal(H.length, 60);
  assert.equal(H[0].key, 'k64');
});

test('historialSinDuplicar', () => {
  const Q = cargar(); let H = [];
  H = Q.historialAgregar(H, { at: 1, title: 'a', text: 'x', key: 'k' });
  const H2 = Q.historialAgregar(H, { at: 2, title: 'a', text: 'x', key: 'k' });
  assert.equal(H2.length, 1);
  assert.equal(H.length, 1, 'no muta el arreglo original');
});

test('agendaOrden', () => {
  const Q = cargar();
  const ms = (s) => Date.parse(s);
  const ev = [{ t: ms('2026-12-17T13:30:00Z'), nombre: 'manana' }, { t: ms('2026-12-15T15:00:00Z'), nombre: 'ayer' },
    { t: ms('2026-12-16T19:00:00Z'), nombre: 'hoy tarde' }, { t: ms('2026-12-16T13:30:00Z'), nombre: 'hoy temprano' }];
  const g = Q.agruparAgenda(ev, '2026-12-16');
  assert.deepEqual(Array.from(g, (d) => d.dia), ['2026-12-16', '2026-12-17']);
  assert.deepEqual(Array.from(g[0].eventos, (e) => e.nombre), ['hoy temprano', 'hoy tarde']);
});

test('vacios', () => {
  const Q = cargar();
  assert.equal(Q.textoVacio('tecuento'), 'Todavía no he dicho nada hoy.');
  assert.equal(Q.textoVacio('avisos'), 'Sin avisos hoy todavía.');
  assert.equal(Q.textoVacio('noticias'), 'Sin noticias en las últimas 24 h.');
  assert.equal(Q.textoVacio('agenda'), 'Sin eventos esta semana.');
});

const IND0 = { bb: true, vwap: true, vol: true, vp: true, ob: true, ema9: false, ema21: false, ema50: false, sma200: false, vwapc: false, rsi: false, macd: false, atr: false };

test('modos', () => {
  const Q = cargar();
  const r = Q.aplicarModo('niveles', IND0);
  assert.deepEqual(Object.keys(r).filter((k) => r[k]).sort(), ['ob', 'vp', 'vwap']);
  assert.equal(IND0.bb, true, 'no muta el objeto original');
  assert.equal(Q.modoActual(r), 'niveles');
});

test('modoPersonal', () => {
  const Q = cargar();
  const r = Object.assign({}, Q.aplicarModo('niveles', IND0), { ema9: true });
  assert.equal(Q.modoActual(r), 'personal');
});

test('medirValores', () => {
  const Q = cargar();
  const m = Q.medir(600, 603, 1.5);
  assert.equal(m.dif, 3);
  assert.ok(Math.abs(m.pct - 0.5) < 1e-9);
  assert.equal(m.atr, 2);
  assert.equal(Q.medir(600, 597, null).atr, null);
});

test('medirReinicio', () => {
  const Q = cargar();
  Q.MED.p1 = 600;
  Q.medirReset();
  assert.equal(Q.MED.p1, null);
  assert.equal(Q.MED.p2, null);
});

test('agendaSoloImportantes', () => {
  const Q = cargar();
  const ev = [{ nombre: 'a', impacto: 'alto' }, { nombre: 'b', impacto: 'bajo' }, { nombre: 'c', impacto: 'medio' }, { nombre: 'd' }];
  assert.deepEqual(Array.from(Q.soloImportantes(ev), (e) => e.nombre), ['a', 'c']);
  assert.equal(Q.soloImportantes(null).length, 0);
});
