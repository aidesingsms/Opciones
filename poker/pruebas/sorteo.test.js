import { test, beforeEach, afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import { Mesa } from '../app/mesa.js';
import * as S from '../app/publico/sello.js';

const CONFIG = { fichas: 60, ante: 1, chica: 0, grande: 0, recompras: true, pausa: 5 };
beforeEach(() => mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 1_000_000 }));
afterEach(() => mock.timers.reset());
const azar = () => randomBytes(32).toString('hex');

function crear(ids = 'ABC') {
  const registros = [];
  const mesa = new Mesa({ id: 'm1', anfitrion: { id: 'A', nombre: 'Ana' }, config: CONFIG, alRegistrar: r => registros.push(r) });
  for (const id of ids.slice(1)) { mesa.pedirAsiento(id, `N${id}`); mesa.aprobar('A', id); }
  return { mesa, registros };
}
const sellar = (mesa, id, aporte = azar()) => {
  const { mano } = mesa.vista(id).sorteo;
  mesa.sellar(id, mano, S.sellarAporte('m1', mano, id, aporte));
  return aporte;
};

test('el sello del secreto se publica antes de pedir nada y no cambia al recibir aportes', () => {
  const { mesa } = crear();
  const { selloSecreto, fase, mano } = mesa.vista('B').sorteo;
  assert.ok(S.esHex(selloSecreto));
  assert.deepEqual([fase, mano], ['sellando', 1]);
  sellar(mesa, 'B');
  assert.equal(mesa.vista('B').sorteo.selloSecreto, selloSecreto);
  assert.equal(mesa.vista('B').sorteo.sellos, undefined, 'los sellos ajenos no se ven hasta cerrar la lista');
});
test('todos aportan: la baraja sale de todos y la mano se puede rehacer', () => {
  const { mesa, registros } = crear();
  const aportes = Object.fromEntries([...'ABC'].map(id => [id, sellar(mesa, id)]));
  mesa.empezar('A');
  const { fase, sellos } = mesa.vista('A').sorteo;
  assert.deepEqual([fase, Object.keys(sellos).toSorted(), mesa.vista('A').mano], ['revelando', ['A', 'B', 'C'], null]);
  for (const id of 'ABC') mesa.aportar(id, 1, aportes[id]);
  const v = mesa.vista('A');
  assert.equal(v.mano.numero, 1);
  const [r] = registros;
  assert.deepEqual(S.revisarMano({ mesa: 'm1', ...r }), []);
  assert.equal(v.mano.codigo, r.codigo);
  // Orden: desde la izquierda del botón (A) → B, C, A
  assert.deepEqual(r.orden.map(o => o.id), ['B', 'C', 'A']);
  const mazo = S.barajaDe({ mesa: 'm1', ...r });
  assert.deepEqual(v.jugadores.find(j => j.id === 'A').cartas, [mazo[2], mazo[5]]);
});
test('las pruebas que recibo son solo de las cartas que puedo ver', () => {
  const { mesa } = crear('AB');
  mesa.empezar('A');
  const v = mesa.vista('A'), sello = mesa.sello('A');
  assert.deepEqual(Object.keys(v.mano.pruebas).map(Number), [1, 3]); // B, A, B, A
  const mias = v.jugadores.find(j => j.id === 'A').cartas;
  [1, 3].forEach((p, i) => assert.equal(S.sellarCarta(p, mias[i], v.mano.pruebas[p]), sello.cartas[p]));
  assert.equal(sello.secreto, undefined);
  assert.ok(!JSON.stringify([v, sello]).includes('"secreto"'));
  mesa.actuar('B', mesa.vista('B').turnoId, { tipo: 'pasar' }); mesa.actuar('A', v.turnoId === mesa.vista('A').turnoId ? v.turnoId : mesa.vista('A').turnoId, { tipo: 'pasar' });
  const f = mesa.vista('A');
  assert.deepEqual(Object.keys(f.mano.pruebas).map(Number), [1, 3, 5, 6, 7]);
  f.mano.comunes.forEach((c, i) => { const p = S.posicionComun(i, 2); assert.equal(S.sellarCarta(p, c, f.mano.pruebas[p]), sello.cartas[p]); });
});
test('quien selló y no revela no frena más de 2 segundos y queda anotado', () => {
  const { mesa, registros } = crear();
  const a = sellar(mesa, 'A'); sellar(mesa, 'B');
  mesa.empezar('A');
  mesa.aportar('A', 1, a);
  mock.timers.tick(1_999);
  assert.equal(mesa.vista('A').mano, null);
  mock.timers.tick(1);
  assert.equal(mesa.vista('A').mano.numero, 1);
  const porId = Object.fromEntries(registros[0].aportes.map(x => [x.id, x.aporte]));
  assert.deepEqual(porId, { A: a, B: null });
  assert.deepEqual(S.revisarMano({ mesa: 'm1', ...registros[0] }), []);
});
test('sin sellos se reparte de inmediato, como siempre', () => {
  const { mesa } = crear();
  mesa.empezar('A');
  assert.equal(mesa.vista('A').mano.numero, 1);
});
test('no se aceptan aportes tramposos', () => {
  const { mesa } = crear();
  assert.throws(() => mesa.sellar('B', 1, 'corto'), /sello/);
  assert.throws(() => mesa.sellar('B', 2, azar()), /mano/);
  assert.throws(() => mesa.sellar('Z', 1, azar()), /sentado/);
  const b = sellar(mesa, 'B'); sellar(mesa, 'A');
  assert.throws(() => mesa.aportar('B', 1, b), /revelar/); // antes de cerrar la lista
  mesa.empezar('A');
  assert.throws(() => mesa.sellar('C', 1, azar()), /cerr/);   // ya vio los sellos de otros
  assert.throws(() => mesa.aportar('B', 1, azar()), /coincide/);
  mesa.aportar('B', 1, b);
  assert.throws(() => mesa.aportar('B', 1, b), /revelar/);
});
test('se puede volver a sellar antes de cerrar (recargar la página)', () => {
  const { mesa } = crear('AB');
  sellar(mesa, 'B');
  const b = sellar(mesa, 'B');
  mesa.empezar('A');
  mesa.aportar('B', 1, b);
  assert.equal(mesa.vista('A').mano.numero, 1);
});
test('pausar o levantarse mientras se revela no rompe la mesa', () => {
  const { mesa } = crear();
  const a = sellar(mesa, 'A'); sellar(mesa, 'B');
  mesa.empezar('A');
  mesa.pausar('A');
  mesa.aportar('A', 1, a);
  mock.timers.tick(60_000);
  assert.equal(mesa.vista('A').mano, null);
  mesa.reanudar('A');
  mesa.irse('B');
  mock.timers.tick(5_000);
  mock.timers.tick(2_000);
  assert.deepEqual([mesa.vista('A').mano.numero, mesa.vista('A').mano.fase], [1, 'preflop']);
  assert.equal(mesa.sello('A').selloSecreto.length, 64);
});
test('cada mano tiene su propio sorteo y el siguiente se abre al terminar', () => {
  const { mesa, registros } = crear('AB');
  mesa.empezar('A');
  assert.equal(mesa.vista('A').sorteo, null);
  mesa.actuar('B', mesa.vista('B').turnoId, { tipo: 'retirarse' });
  assert.equal(mesa.vista('A').sorteo.mano, 2);
  mock.timers.tick(5_000);
  assert.notEqual(registros[0].secreto, registros[1].secreto);
  assert.equal(registros.length, 2);
});
test('el registro no viaja en el estado guardado de la mesa', () => {
  const { mesa, registros } = crear('AB');
  mesa.empezar('A');
  assert.ok(!JSON.stringify(mesa.datos()).includes(registros[0].secreto));
});
