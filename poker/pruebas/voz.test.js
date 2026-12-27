import { test, beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { crearVoz } from '../app/voz.js';

const SECRETO = 's'.repeat(40);
const AHORA = 1_800_000_000_000;
const T = AHORA / 1000;
const base = { clave: 'poker', secreto: SECRETO, url: 'wss://p.test', api: 'http://voz:7880', ahora: () => AHORA };
const leer = pase => JSON.parse(Buffer.from(pase.split('.')[1], 'base64url'));
const errorOriginal = console.error;
let registros;
beforeEach(() => { registros = []; console.error = (...a) => registros.push(a.join(' ')); });
afterEach(() => { console.error = errorOriginal; });

test('el pase va firmado y solo sirve para hablar en esa mesa', () => {
  const pase = crearVoz(base).pase('m1', { id: 'u1', nombre: 'Ana' });
  const [cabeza, cuerpo, firma] = pase.split('.');
  assert.equal(firma, createHmac('sha256', SECRETO).update(`${cabeza}.${cuerpo}`).digest('base64url'));
  assert.deepEqual(JSON.parse(Buffer.from(cabeza, 'base64url')), { alg: 'HS256', typ: 'JWT' });
  assert.deepEqual(leer(pase), { iss: 'poker', sub: 'u1', name: 'Ana', nbf: T, exp: T + 120,
    video: { room: 'm1', roomJoin: true, canPublish: true, canPublishSources: ['microphone'], canPublishData: false, canSubscribe: true } });
});
test('sin secreto suficiente no hay voz', () => {
  for (const secreto of [undefined, '', 'corto']) assert.equal(crearVoz({ ...base, secreto }), null);
});
test('sacar y cerrar llaman a la API con el permiso justo', async () => {
  const llamadas = [];
  const voz = crearVoz({ ...base, buscar: async (url, o) => { llamadas.push([url, JSON.parse(o.body), leer(o.headers.Authorization.slice(7)).video]); return { ok: true }; } });
  await voz.sacar('m1', 'u1');
  await voz.cerrar('m1');
  assert.deepEqual(llamadas, [
    ['http://voz:7880/twirp/livekit.RoomService/RemoveParticipant', { room: 'm1', identity: 'u1' }, { roomAdmin: true, room: 'm1' }],
    ['http://voz:7880/twirp/livekit.RoomService/DeleteRoom', { room: 'm1' }, { roomCreate: true }],
  ]);
});
test('si la API falla no se propaga y el registro no lleva la clave', async () => {
  await crearVoz({ ...base, buscar: async () => { throw new Error('caída'); } }).sacar('m1', 'u1');
  await crearVoz({ ...base, buscar: async () => ({ ok: false, status: 500 }) }).cerrar('m1');
  assert.equal(registros.length, 2);
  assert.ok(!registros.join().includes(SECRETO));
});
test('no encontrar al participante o la sala no es un error', async () => {
  await crearVoz({ ...base, buscar: async () => ({ ok: false, status: 404 }) }).sacar('m1', 'u1');
  assert.equal(registros.length, 0);
});
test('la API que no contesta se corta a los 3 segundos', async () => {
  let senal;
  const voz = crearVoz({ ...base, buscar: (_, o) => { senal = o.signal; return new Promise((_ok, mal) => o.signal.addEventListener('abort', () => mal(o.signal.reason))); } });
  const vivo = setTimeout(() => {}, 5000); // AbortSignal.timeout no mantiene vivo el proceso
  const inicio = Date.now();
  await voz.sacar('m1', 'u1');
  clearTimeout(vivo);
  assert.ok(senal.aborted && Date.now() - inicio < 3500);
});
