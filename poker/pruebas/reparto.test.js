import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ordenDeReparto, planear } from '../app/publico/reparto.js';
import { avatarDe, AVATARES } from '../app/publico/dibujos.js';

const jugadores = [0, 3, 5].map(a => ({ id: `j${a}`, asiento: a, enMano: true, esBoton: a === 3 }));
const v = (numero, comunes = [], resultado = null) => ({ jugadores, mano: { numero, comunes, resultado } });
const nada = { llegadas: new Map(), resultado: 0 };

test('se reparte desde la izquierda del botón, saltando a quien no juega', () => {
  assert.deepEqual(ordenDeReparto(jugadores), ['j5', 'j0', 'j3']);
  assert.deepEqual(ordenDeReparto([...jugadores, { id: 'x', asiento: 4, enMano: false }]), ['j5', 'j0', 'j3']);
});
test('mano nueva: dos vueltas, una carta a la vez', () => {
  const { llegadas } = planear(v(1), v(2), nada, 1000);
  assert.deepEqual([...llegadas.keys()], ['j5-0', 'j0-0', 'j3-0', 'j5-1', 'j0-1', 'j3-1']);
  const t = [...llegadas.values()];
  assert.ok(t.every((x, i) => i === 0 ? x > 1000 : x > t[i - 1]));
});
test('al entrar o recargar no se vuelve a repartir', () => {
  assert.equal(planear(null, v(2, ['As', 'Ks', 'Qs']), nada, 0).llegadas.size, 0);
});
test('un cambio cualquiera no reinicia lo que ya va en camino', () => {
  const uno = planear(v(1), v(2), nada, 1000);
  assert.deepEqual(planear(v(2), v(2), uno, 1100), uno);
});
test('todos con todo: calle por calle y el resultado al final', () => {
  const { llegadas, resultado } = planear(v(2), v(2, ['1', '2', '3', '4', '5'], {}), nada, 0);
  assert.ok(llegadas.get('c3') - llegadas.get('c2') > 1000 && llegadas.get('c4') - llegadas.get('c3') > 1000);
  assert.ok(resultado > llegadas.get('c4') && resultado < 6000);
});
test('si todos se retiran, el resultado es inmediato y no se repite después', () => {
  const r = planear(v(2), v(2, [], {}), nada, 500);
  assert.equal(r.resultado, 500);
  assert.equal(planear(v(2, [], {}), v(2, [], {}), r, 900).resultado, 500);
});
test('avatar elegido, o uno fijo por cuenta', () => {
  assert.equal(avatarDe({ id: 'x', avatar: 3 }), 3);
  for (const avatar of [null, undefined, 99, -1]) {
    const n = avatarDe({ id: 'abc-123', avatar });
    assert.ok(n >= 0 && n < AVATARES && n === avatarDe({ id: 'abc-123', avatar: null }));
  }
});
