import { test } from 'node:test';
import assert from 'node:assert/strict';
import { apuestaDelBote, darCambio, repartir, valor, quitar, agregar, sacar, ajustar, dinero } from '../app/publico/fichas.js';

test('los $30 se reparten como acordamos', () => assert.deepEqual(repartir(60), { 10: 2, 4: 4, 2: 8, 1: 8 }));
test('cualquier monto se reparte exacto y sin fichas negativas', () => {
  for (let n = 0; n <= 700; n++) {
    const m = repartir(n);
    assert.equal(valor(m), n);
    assert.ok(Object.values(m).every(c => c >= 0 && Number.isInteger(c)));
  }
});
test('paga exacto con lo que tiene, aunque la ficha grande no sirva', () => {
  const { puestas, monton } = quitar({ 10: 1, 4: 3, 2: 0, 1: 0 }, 12);
  assert.deepEqual([puestas, monton], [{ 10: 0, 4: 3, 2: 0, 1: 0 }, { 10: 1, 4: 0, 2: 0, 1: 0 }]);
});
test('si no alcanza exacto, da cambio y no pierde valor', () => {
  const { puestas, monton } = quitar({ 10: 2, 4: 0, 2: 0, 1: 0 }, 3);
  assert.deepEqual([valor(puestas), valor(monton)], [3, 17]);
});
test('sacar una ficha que se acabó cambia una más grande', () => {
  const m = sacar({ 10: 1, 4: 0, 2: 0, 1: 0 }, 1);
  assert.equal(valor(m), 9);
});
test('sacar una ficha grande teniendo solo chicas las junta', () => {
  assert.equal(valor(sacar({ 10: 0, 4: 0, 2: 5, 1: 4 }, 10)), 4);
  assert.equal(sacar({ 10: 0, 4: 0, 2: 1, 1: 0 }, 10), null);
});
test('ajustar conserva el montón: solo entra o sale la diferencia', () => {
  const m = repartir(60);
  assert.deepEqual(ajustar(m, 59), { 10: 2, 4: 4, 2: 8, 1: 7 });
  assert.deepEqual(ajustar(m, 74), { 10: 3, 4: 5, 2: 8, 1: 8 });
  assert.deepEqual(ajustar(m, 60), m);
  assert.equal(valor(ajustar(m, 0)), 0);
});
test('no modifica lo que recibe', () => {
  const m = Object.freeze(repartir(60));
  quitar(m, 7); agregar(m, 7); sacar(m, 4); ajustar(m, 30);
});
test('montos en dólares', () => assert.deepEqual([1, 2, 53, 2400, 0, -3].map(dinero), ['$0.50', '$1', '$26.50', '$1,200', '$0', '-$1.50']));
test('entre manos se cambia si se acabó alguna ficha chica; si no, se deja igual', () => {
  assert.deepEqual(darCambio({ 10: 6, 4: 0, 2: 0, 1: 0 }), repartir(60));
  const m = { 10: 1, 4: 1, 2: 1, 1: 1 };
  assert.equal(darCambio(m), m);
  assert.equal(valor(darCambio({ 10: 0, 4: 0, 2: 0, 1: 3 })), 3);
});
test('apuesta rápida: parte del bote', () => {
  const l = { igualar: null, subirMin: 1, subirMax: 59 };
  assert.equal(apuestaDelBote(1, 12, 0, l), 12);        // bote de $6 → $6
  assert.equal(apuestaDelBote(0.5, 13, 0, l), 7);       // $3.25 se redondea a $3.50
  // Ante una apuesta de $5 en un bote de $10: igualar $5 y subir el bote ($15) = poner $20
  assert.equal(apuestaDelBote(1, 20, 0, { igualar: 10, subirMin: 20, subirMax: 59 }), 40);
  assert.equal(apuestaDelBote(0.5, 3, 0, { igualar: 2, subirMin: 20, subirMax: 59 }), 20); // nunca menos que el mínimo
  assert.equal(apuestaDelBote(1, 400, 4, { igualar: 10, subirMin: 20, subirMax: 59 }), 55); // ni más de lo que tengo
});
