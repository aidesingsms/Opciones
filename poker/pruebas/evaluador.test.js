import { test } from 'node:test';
import assert from 'node:assert/strict';
import { crearMazo, barajar } from '../app/cartas.js';
import { evaluar, comparar } from '../app/evaluador.js';

const e = t => evaluar(t.split(' '));

test('orden de las manos', () => {
  const manos = ['As Kd 9h 5c 3s', 'As Ad 9h 5c 3s', 'As Ad 9h 9c 3s', 'As Ad Ah 5c 3s', '5s 6d 7h 8c 9s',
    'As Js 9s 5s 3s', 'As Ad Ah 5c 5s', 'As Ad Ah Ac 3s', '5s 6s 7s 8s 9s'].map(e);
  for (let i = 1; i < manos.length; i++) assert.ok(comparar(manos[i], manos[i - 1]) > 0);
  assert.deepEqual(manos.map(m => m.nombre), ['Carta alta', 'Pareja', 'Doble pareja', 'Trío', 'Escalera',
    'Color', 'Full', 'Póker', 'Escalera de color']);
});
test('A-2-3-4-5 es la escalera más baja', () => {
  assert.equal(e('As 2d 3h 4c 5s').nombre, 'Escalera');
  assert.ok(comparar(e('As 2d 3h 4c 5s'), e('2d 3h 4c 5s 6d')) < 0);
});
test('Q-K-A-2-3 no es escalera', () => assert.equal(e('Qs Kd Ah 2c 3s').nombre, 'Carta alta'));
test('desempata el acompañante', () => assert.ok(comparar(e('As Ad Kh 5c 3s'), e('Ah Ac Qh 5d 3d')) > 0));
test('dos tríos en 7 cartas = full', () => assert.equal(e('As Ad Ah Kc Ks Kd 2h').nombre, 'Full'));
test('la mesa manda: empate', () =>
  assert.equal(comparar(e('Ts Js Qs Ks As 2d 3c'), e('Ts Js Qs Ks As 4d 5c')), 0));
test('barajar conserva 52 cartas y no toca el original', () => {
  const mazo = crearMazo();
  const copia = [...mazo];
  assert.equal(new Set(barajar(mazo)).size, 52);
  assert.deepEqual(mazo, copia);
});
test('barajar usa Fisher–Yates con el azar recibido', () => {
  assert.deepEqual(barajar(['a', 'b', 'c'], () => 0), ['b', 'c', 'a']);
});
test('explica con qué se gana y cuáles son las cinco cartas', () => {
  const casos = { 'As Kd 9h 5c 3s': 'Carta alta: A', 'Ks Kd 9h 5c 3s': 'Pareja de K', 'As Ad 9h 9c 3s': 'Doble pareja: A y 9',
    '6s 6d 6h 5c 3s': 'Trío de 6', '6d 7h 8c 9s Ts': 'Escalera al 10', 'As 2d 3h 4c 5s': 'Escalera al 5', 'As Js 9s 5s 3s': 'Color al A',
    'Ks Kd Kh 5c 5s': 'Full: K con 5', '9s 9d 9h 9c 3s': 'Póker de 9', '5s 6s 7s 8s 9s': 'Escalera de color al 9', 'Ts Js Qs Ks As': 'Escalera real' };
  for (const [cartas, detalle] of Object.entries(casos)) assert.equal(e(cartas).detalle, detalle);
  assert.deepEqual(e('6c 6h 7d 8s 6d 2c Kd').cartas.toSorted(), ['6c', '6d', '6h', '8s', 'Kd']);
});
