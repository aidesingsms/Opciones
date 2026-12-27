import { test } from 'node:test';
import assert from 'node:assert/strict';
import { PassThrough } from 'node:stream';
import { setImmediate as respiro } from 'node:timers/promises';
import { crearConexiones } from '../app/conexiones.js';

// Una salida que nadie lee: igual que un teléfono atascado, no se cierra al llamar a end().
const atascada = () => new PassThrough({ highWaterMark: 64 });
const leer = s => String(s.read() ?? '');

test('la pestaña sobrante recibe aviso y ya no se le escribe', async () => {
  const c = crearConexiones({ maxPorUsuario: 2, maxPendiente: 10_000 });
  const salidas = [atascada(), atascada(), atascada()];
  for (const s of salidas) c.agregar(s, 'ana', 'm1');
  c.difundir('m1', () => ({ hola: 1 }));
  await respiro(); // aquí caía el proceso: "write after end" sin quien lo atendiera
  assert.match(leer(salidas[0]), /event: reemplazada/);
  assert.match(leer(salidas[2]), /"hola":1/);
});
test('quien no lee se desconecta al pasar el tope, sin afectar a los demás', async () => {
  const c = crearConexiones({ maxPorUsuario: 5, maxPendiente: 1000 });
  const mala = atascada(), buena = atascada();
  buena.resume();
  c.agregar(mala, 'ana', 'm1'); c.agregar(buena, 'beto', 'm1');
  for (let i = 0; i < 50; i++) { c.difundir('m1', () => ({ relleno: 'x'.repeat(100) })); await respiro(); }
  assert.deepEqual([mala.destroyed, buena.destroyed], [true, false]);
});
test('un error de la conexión no tumba el proceso', async () => {
  const c = crearConexiones({ maxPorUsuario: 5, maxPendiente: 1000 });
  const s = atascada();
  c.agregar(s, 'ana', 'm1');
  s.destroy(new Error('se cortó'));
  await respiro();
  c.difundir('m1', () => ({}));
});
test('cada quien recibe su propia vista y solo de su mesa', () => {
  const c = crearConexiones({ maxPorUsuario: 5, maxPendiente: 1000 });
  const a = atascada(), b = atascada(), otra = atascada();
  c.agregar(a, 'ana', 'm1'); c.agregar(b, 'beto', 'm1'); c.agregar(otra, 'caro', 'm2');
  c.difundir('m1', id => ({ para: id }));
  assert.match(leer(a), /ana/); assert.match(leer(b), /beto/); assert.equal(leer(otra), '');
});
test('el latido es un evento que la página puede notar', () => {
  const c = crearConexiones({ maxPorUsuario: 5, maxPendiente: 1000 });
  const s = atascada();
  c.agregar(s, 'ana', 'm1');
  c.latir();
  assert.match(leer(s), /event: latido\ndata: /);
});
