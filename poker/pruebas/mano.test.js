import { test } from 'node:test';
import assert from 'node:assert/strict';
import { iniciarMano, actuar, accionesLegales, abandonar } from '../app/mano.js';
import { mano, de, mazoCon } from './ayudas.js';

const igualar = { tipo: 'igualar' }, pasar = { tipo: 'pasar' }, retirarse = { tipo: 'retirarse' };
const subir = hasta => ({ tipo: 'subir', hasta });
const jugar = (m, ...pasos) => pasos.reduce((x, [id, a]) => actuar(x, id, a), m);

test('dos jugadores: el botón es ciega chica y actúa primero; tras el flop, el otro', () => {
  let m = mano(1000, 1000);
  assert.deepEqual([de(m, 'A').apostado, de(m, 'B').apostado, m.turno], [5, 10, 'A']);
  m = jugar(m, ['A', igualar], ['B', pasar]);
  assert.deepEqual([m.fase, m.comunes.length, m.turno], ['flop', 3, 'B']);
});
test('tres jugadores: ciegas a la izquierda del botón', () => {
  const m = mano(1000, 1000, 1000);
  assert.deepEqual([de(m, 'B').apostado, de(m, 'C').apostado, m.turno], [5, 10, 'A']);
});
test('reparte por vueltas y quema una carta antes de cada calle', () => {
  let m = iniciarMano({ jugadores: [{ id: 'A', asiento: 0, fichas: 100 }, { id: 'B', asiento: 1, fichas: 100 }],
    boton: 0, ciegas: { chica: 5, grande: 10 }, mazo: mazoCon('As Ks Ad Kd 2c 3c 4c 5c 6c 7c 8c 9c') });
  assert.deepEqual([de(m, 'B').cartas, de(m, 'A').cartas], [['As', 'Ad'], ['Ks', 'Kd']]);
  m = jugar(m, ['A', igualar], ['B', pasar], ['B', pasar], ['A', pasar], ['B', pasar], ['A', pasar]);
  assert.deepEqual(m.comunes, ['3c', '4c', '5c', '7c', '9c']);
});
test('la ciega grande puede subir', () => {
  const l = accionesLegales(jugar(mano(1000, 1000, 1000), ['A', igualar], ['B', igualar]), 'C');
  assert.deepEqual([l.pasar, l.igualar, l.subirMin], [true, null, 20]);
});
test('subida mínima', () => {
  assert.equal(accionesLegales(jugar(mano(1000, 1000, 1000), ['A', subir(30)]), 'B').subirMin, 50);
});
test('todo dentro corto no reabre las apuestas', () => {
  let m = jugar(mano(1000, 150, 1000), ['A', subir(100)], ['B', subir(150)]);
  assert.equal(accionesLegales(m, 'C').subirMin, 240);
  m = actuar(m, 'C', igualar);
  const l = accionesLegales(m, 'A');
  assert.deepEqual([l.igualar, l.subirMin], [50, null]);
});
test('todo dentro por debajo del mínimo', () => {
  const l = accionesLegales(mano(15, 1000, 1000), 'A');
  assert.deepEqual([l.subirMin, l.subirMax], [15, 15]);
});
test('ciega grande con 4 fichas: los demás siguen pagando 10', () => {
  const m = mano(1000, 1000, 4);
  assert.deepEqual([m.apuestaActual, accionesLegales(m, 'A').igualar], [10, 10]);
});
test('todos dentro: se reparten las cinco comunes', () => {
  const m = jugar(mano(1000, 1000), ['A', subir(1000)], ['B', igualar]);
  assert.deepEqual([m.fase, m.comunes.length, m.turno], ['fin', 5, null]);
});
test('no se puede subir si nadie más puede pagar', () => {
  assert.equal(accionesLegales(jugar(mano(1000, 100), ['A', igualar], ['B', subir(100)]), 'A').subirMin, null);
});
test('si solo queda uno, termina', () => {
  const m = jugar(mano(1000, 1000, 1000), ['A', retirarse], ['B', retirarse]);
  assert.deepEqual([m.fase, m.turno], ['fin', null]);
});
test('acciones inválidas: lanzan y no cambian nada', () => {
  const m = mano(1000, 1000, 1000);
  const antes = structuredClone(m);
  for (const h of [10.5, -20, '50', NaN, 5000, 11, undefined, null]) assert.throws(() => actuar(m, 'A', subir(h)));
  for (const a of [pasar, { tipo: 'robar' }, null, {}]) assert.throws(() => actuar(m, 'A', a));
  assert.throws(() => actuar(m, 'B', igualar));
  assert.deepEqual(m, antes);
});
test('abandonar fuera de turno conserva el turno y lo apostado', () => {
  const m = abandonar(mano(1000, 1000, 1000), 'C');
  assert.deepEqual([m.turno, de(m, 'C').retirado, de(m, 'C').total], ['A', true, 10]);
});
test('abandonar en su turno lo pasa al siguiente', () => {
  assert.equal(abandonar(mano(1000, 1000, 1000), 'A').turno, 'B');
});

const conAnte = (...fichas) => iniciarMano({ jugadores: fichas.map((f, i) => ({ id: 'ABCD'[i], asiento: i, fichas: f })),
  boton: 0, ciegas: { chica: 0, grande: 0 }, ante: 1, mazo: mazoCon('As') });
test('todos ponen una ficha para recibir cartas y habla el primero a la izquierda del botón', () => {
  const m = conAnte(60, 60, 60);
  assert.deepEqual(m.jugadores.map(j => [j.fichas, j.apostado, j.total]), [[59, 0, 1], [59, 0, 1], [59, 0, 1]]);
  assert.deepEqual([m.fase, m.turno], ['preflop', 'B']);
  const l = accionesLegales(m, 'B');
  assert.deepEqual([l.pasar, l.igualar, l.subirMin, l.subirMax], [true, null, 1, 59]);
});
test('sin ciegas, si todos pasan se destapa el flop', () => {
  const m = jugar(conAnte(60, 60, 60), ['B', pasar], ['C', pasar], ['A', pasar]);
  assert.deepEqual([m.fase, m.turno], ['flop', 'B']);
});
test('de a dos sin ciegas habla el que no reparte', () => assert.equal(conAnte(60, 60).turno, 'B'));
test('quien queda sin fichas al pagar la entrada juega hasta el final', () => {
  const m = jugar(conAnte(60, 1, 60), ['C', subir(10)], ['A', igualar]);
  assert.deepEqual([de(m, 'B').todoDentro, m.fase, m.turno], [true, 'flop', 'C']);
});
test('si todos menos uno quedan sin fichas al entrar, se destapa todo', () => {
  assert.deepEqual([conAnte(60, 1).fase, conAnte(1, 1, 1).fase], ['fin', 'fin']);
});
test('la entrada queda en el bote si todos se retiran', () => {
  const m = jugar(conAnte(60, 60, 60), ['B', subir(4)], ['C', retirarse], ['A', retirarse]);
  assert.deepEqual([de(m, 'B').fichas, m.resultado.botes[0].monto], [62, 3]);
});
