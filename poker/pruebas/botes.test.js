import { test } from 'node:test';
import assert from 'node:assert/strict';
import { calcularBotes } from '../app/botes.js';
import { iniciarMano, actuar, accionesLegales, abandonar } from '../app/mano.js';
import { crearMazo, barajar } from '../app/cartas.js';
import { mano, de, mazoCon } from './ayudas.js';

const t = (id, total, retirado = false) => ({ id, total, retirado });
const jugar = (m, ...pasos) => pasos.reduce((x, [id, tipo, hasta]) => actuar(x, id, { tipo, hasta }), m);
const con = (fichas, texto, chica = 5, grande = 10) => iniciarMano({
  jugadores: fichas.map((f, i) => ({ id: 'ABC'[i], asiento: i, fichas: f })), boton: 0,
  ciegas: { chica, grande }, mazo: mazoCon(texto) });

test('bote principal y bote lateral', () => {
  assert.deepEqual(calcularBotes([t('A', 100), t('B', 300), t('C', 300)]), {
    botes: [{ monto: 300, aspirantes: ['A', 'B', 'C'] }, { monto: 400, aspirantes: ['B', 'C'] }], devolver: null });
});
test('se devuelve lo que nadie igualó', () => {
  assert.deepEqual(calcularBotes([t('A', 500), t('B', 200)]), {
    botes: [{ monto: 400, aspirantes: ['A', 'B'] }], devolver: { id: 'A', monto: 300 } });
});
test('lo del retirado queda en el bote, sin aspirar a él', () => {
  assert.deepEqual(calcularBotes([t('A', 100), t('B', 50, true), t('C', 100)]).botes,
    [{ monto: 250, aspirantes: ['A', 'C'] }]);
});
test('quien se fue habiendo apostado más deja todo en el bote', () => {
  assert.deepEqual(calcularBotes([t('A', 200, true), t('B', 50)]), {
    botes: [{ monto: 250, aspirantes: ['B'] }], devolver: null });
});
test('gana la mejor mano y se muestran las cartas', () => {
  // Reparto con dos: B, A, B, A. A lleva ases, B lleva 7-2.
  const m = jugar(con([1000, 1000], '7s As 2d Ah 3c Kd Qd 9h 4c 8c 5d Js'), ['A', 'subir', 1000], ['B', 'igualar']);
  assert.deepEqual([de(m, 'A').fichas, de(m, 'B').fichas], [2000, 0]);
  assert.deepEqual(m.resultado.botes, [{ monto: 2000, ganadores: ['A'], nombre: 'Pareja', detalle: 'Pareja de A' }]);
  assert.deepEqual(m.resultado.mostradas.toSorted(), ['A', 'B']);
  assert.deepEqual(Object.keys(m.resultado.mejores), ['A']);
  assert.ok(m.resultado.mejores.A.includes('As') && m.resultado.mejores.A.includes('Ah') && m.resultado.mejores.A.length === 5);
});
test('empate con ficha sobrante: va al primero a la izquierda del botón', () => {
  // Escalera real en la mesa; A abandona dejando 5: bote de 25 entre B y C.
  let m = con([1000, 1000, 1000], '2s 2h 2d 3s 3h 3d 4c Ts Js Qs 5c Ks 6c As');
  m = jugar(m, ['A', 'igualar'], ['B', 'igualar'], ['C', 'pasar']);
  for (const j of m.jugadores) if (j.id === 'A') { j.total = 5; j.fichas = 995; }
  m = abandonar(m, 'A');
  for (let i = 0; i < 3; i++) m = jugar(m, ['B', 'pasar'], ['C', 'pasar']);
  assert.deepEqual([de(m, 'B').fichas, de(m, 'C').fichas], [1003, 1002]);
  assert.deepEqual(m.resultado.botes, [{ monto: 25, ganadores: ['B', 'C'], nombre: 'Escalera de color', detalle: 'Escalera real' }]);
});
test('si todos se retiran, el ganador no muestra', () => {
  const m = jugar(mano(1000, 1000, 1000), ['A', 'retirarse'], ['B', 'retirarse']);
  assert.deepEqual(m.resultado, { botes: [{ monto: 10, ganadores: ['C'], nombre: null, detalle: null }], mostradas: [], mejores: {} });
  assert.equal(de(m, 'C').fichas, 1005);
});

test('conservación: 2,000 manos al azar', () => {
  let semilla = 7;
  const azar = n => { semilla = (semilla * 48271) % 2147483647; return semilla % n; };
  for (let k = 0; k < 2000; k++) {
    const n = 2 + azar(8);
    const jugadores = Array.from({ length: n }, (_, i) => ({ id: `j${i}`, asiento: i, fichas: 1 + azar(1000) }));
    const suma = jugadores.reduce((s, j) => s + j.fichas, 0);
    let m = iniciarMano({ jugadores, boton: azar(n), ante: azar(4),
      ciegas: azar(2) ? { chica: 5, grande: 10 } : { chica: 0, grande: 0 }, mazo: barajar(crearMazo(), azar) });
    let pasos = 0;
    while (m.fase !== 'fin') {
      assert.ok(++pasos < 500, 'la mano no termina');
      const enMesa = m.jugadores.reduce((s, j) => s + j.fichas + j.total, 0);
      assert.equal(enMesa, suma);
      if (azar(25) === 0) { m = abandonar(m, `j${azar(n)}`); continue; }
      const l = accionesLegales(m, m.turno);
      const opciones = [{ tipo: 'retirarse' }];
      if (l.pasar) opciones.push({ tipo: 'pasar' }, { tipo: 'pasar' });
      if (l.igualar !== null) opciones.push({ tipo: 'igualar' }, { tipo: 'igualar' }, { tipo: 'igualar' });
      if (l.subirMin !== null) opciones.push({ tipo: 'subir', hasta: l.subirMin }, { tipo: 'subir', hasta: l.subirMax });
      m = actuar(m, m.turno, opciones[azar(opciones.length)]);
    }
    assert.equal(m.jugadores.reduce((s, j) => s + j.fichas, 0), suma);
    assert.ok(m.jugadores.every(j => Number.isInteger(j.fichas) && j.fichas >= 0));
    assert.ok(m.resultado.botes.every(b => b.ganadores.length > 0));
  }
});
