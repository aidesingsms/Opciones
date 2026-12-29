import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { abrirAlmacen } from '../app/almacen.js';

const nuevo = () => abrirAlmacen(':memory:');
const MIN = 60_000, DIA = 86_400_000;

test('ni el PIN ni el token quedan en claro', () => {
  const dir = mkdtempSync(join(tmpdir(), 'poker-'));
  const ruta = join(dir, 'p.db');
  const a = abrirAlmacen(ruta);
  const { token } = a.entrar('Ana', '483920');
  a.cerrar();
  const bytes = readFileSync(ruta).toString('latin1');
  assert.ok(bytes.includes('Ana'));
  assert.ok(!bytes.includes('483920') && !bytes.includes(token));
  rmSync(dir, { recursive: true });
});
test('mayúsculas y espacios no crean otra cuenta', () => {
  const a = nuevo();
  assert.equal(a.entrar('Orlando', '123456').id, a.entrar('  orlando ', '123456').id);
  assert.throws(() => a.entrar('ORLANDO', '654321'), /PIN incorrecto/);
});
test('cinco fallos bloquean 15 minutos, aun con el PIN correcto', () => {
  const a = nuevo();
  a.entrar('Ana', '123456', 0);
  for (let i = 0; i < 5; i++) assert.throws(() => a.entrar('Ana', '000000', 0), /PIN incorrecto/);
  assert.throws(() => a.entrar('Ana', '123456', 14 * MIN), /Demasiados intentos/);
  assert.equal(a.entrar('Ana', '123456', 15 * MIN).nombre, 'Ana');
});
test('acertar borra los fallos anteriores', () => {
  const a = nuevo();
  a.entrar('Ana', '123456');
  for (let k = 0; k < 2; k++) {
    for (let i = 0; i < 4; i++) assert.throws(() => a.entrar('Ana', '000000'), /PIN incorrecto/);
    a.entrar('Ana', '123456');
  }
});
test('nombre y PIN inválidos', () => {
  const a = nuevo();
  for (const pin of ['12345', '1234567', 'abcdef', 123456, undefined, null]) assert.throws(() => a.entrar('Ana', pin), /6 números/);
  for (const n of ['A', 'x'.repeat(21), '   ', 5, undefined, 'a\nb']) assert.throws(() => a.entrar(n, '123456'), /nombre/);
});
test('la sesión vence a los 30 días', () => {
  const a = nuevo();
  const { token, id } = a.entrar('Ana', '123456', 0);
  assert.deepEqual(a.sesion(token, 30 * DIA - 1), { id, nombre: 'Ana', esAnfitrion: false, esDueno: false, avatar: null });
  assert.equal(a.sesion(token, 30 * DIA), null);
  assert.equal(a.sesion('otro'), null);
  assert.equal(a.sesion(undefined), null);
});
test('crear anfitrión: cuenta nueva o existente con PIN nuevo', () => {
  const a = nuevo();
  const { token } = a.entrar('Orlando', '111111');
  a.crearAnfitrion('orlando', '222222');
  assert.equal(a.sesion(token), null);
  assert.throws(() => a.entrar('Orlando', '111111'), /PIN incorrecto/);
  assert.equal(a.entrar('Orlando', '222222').esAnfitrion, true);
});
test('la mesa guardada se recupera idéntica hasta cerrar la noche', () => {
  const a = nuevo();
  const datos = { id: 'm1', jugadores: [{ id: 'x', fichas: 5 }] };
  assert.deepEqual(a.mesasAbiertas(), []);
  a.guardarMesa({ id: 'm1', jugadores: [] });
  a.guardarMesa(datos);
  assert.deepEqual(a.mesasAbiertas(), [datos]);
  a.cerrarNoche('m1', [{ id: 'x', nombre: 'X', neto: 0 }], 1000);
  assert.deepEqual(a.mesasAbiertas(), []);
});
test('solo veo las noches en que jugué, la más reciente primero', () => {
  const a = nuevo();
  const f = (id, neto) => ({ id, nombre: id.toUpperCase(), comprado: 100, final: 100 + neto, neto });
  a.cerrarNoche('m1', [f('x', 5), f('y', -5)], 1000);
  a.cerrarNoche('m2', [f('y', 1), f('z', -1)], 2000);
  assert.deepEqual(a.noches('y').map(n => n.fecha), [2000, 1000]);
  assert.deepEqual(a.noches('x'), [{ mesa: 'm1', fecha: 1000, tabla: [f('x', 5), f('y', -5)], manos: 0, revisadas: 0 }]);
});
test('el avatar se guarda en la cuenta', () => {
  const a = nuevo();
  const { id, token } = a.entrar('Ana', '123456');
  for (const malo of [-1, 12, 1.5, '3', null, undefined]) assert.throws(() => a.elegirAvatar(id, malo), /avatar/);
  a.elegirAvatar(id, 11);
  assert.equal(a.sesion(token).avatar, 11);
  assert.equal(a.entrar('Ana', '123456').avatar, 11);
});
test('una base anterior, sin avatares, se actualiza sin perder cuentas', () => {
  const dir = mkdtempSync(join(tmpdir(), 'poker-'));
  const ruta = join(dir, 'p.db');
  const a = abrirAlmacen(ruta);
  a.entrar('Ana', '123456'); a.cerrar();
  const db = new DatabaseSync(ruta); db.exec('ALTER TABLE cuentas DROP COLUMN avatar'); db.close();
  const b = abrirAlmacen(ruta);
  assert.equal(b.entrar('Ana', '123456').avatar, null);
  b.cerrar();
  rmSync(dir, { recursive: true });
});
test('el dueño es el primer anfitrión creado; los demás no', () => {
  const a = nuevo();
  a.entrar('Beto', '111111');
  a.crearAnfitrion('Ana', '222222'); a.crearAnfitrion('Caro', '333333'); a.crearAnfitrion('Ana', '444444');
  assert.deepEqual(['Ana', 'Caro'].map((n, i) => { const c = a.entrar(n, ['444444', '333333'][i]); return [c.esAnfitrion, c.esDueno]; }), [[true, true], [true, false]]);
});
test('una base anterior: el anfitrión que ya existía pasa a ser dueño', () => {
  const dir = mkdtempSync(join(tmpdir(), 'poker-')), ruta = join(dir, 'p.db');
  const a = abrirAlmacen(ruta);
  a.entrar('Beto', '111111'); a.crearAnfitrion('Ana', '222222'); a.cerrar();
  const db = new DatabaseSync(ruta); db.exec('ALTER TABLE cuentas DROP COLUMN dueno'); db.close();
  const b = abrirAlmacen(ruta);
  assert.deepEqual(b.cuentas().map(c => [c.nombre, c.esAnfitrion, c.esDueno]), [['Ana', true, true], ['Beto', false, false]]);
  b.cerrar(); rmSync(dir, { recursive: true });
});
test('invitación de anfitrión: un solo uso y vence a los 7 días', () => {
  const a = nuevo();
  const [beto, caro] = ['Beto', 'Caro'].map(n => a.entrar(n, '111111'));
  const t = a.invitarAnfitrion(0);
  assert.throws(() => a.usarInvitacion('falsa', beto.id, 0), /no sirve/);
  assert.throws(() => a.usarInvitacion(t, beto.id, 7 * DIA), /no sirve/);
  a.usarInvitacion(t, beto.id, 7 * DIA - 1);
  assert.equal(a.sesion(beto.token).esAnfitrion, true);
  assert.throws(() => a.usarInvitacion(t, caro.id, 1), /no sirve/);
  assert.equal(a.sesion(caro.token).esAnfitrion, false);
});
test('quien ya es anfitrión no gasta la invitación', () => {
  const a = nuevo();
  a.crearAnfitrion('Ana', '111111');
  const ana = a.entrar('Ana', '111111'), beto = a.entrar('Beto', '111111');
  const t = a.invitarAnfitrion();
  a.usarInvitacion(t, ana.id);
  a.usarInvitacion(t, beto.id);
  assert.equal(a.sesion(beto.token).esAnfitrion, true);
});
test('dar y quitar el permiso; el dueño no se lo puede quitar', () => {
  const a = nuevo();
  a.crearAnfitrion('Ana', '111111');
  const ana = a.entrar('Ana', '111111'), beto = a.entrar('Beto', '111111');
  a.permitirAnfitrion(beto.id, true); assert.equal(a.sesion(beto.token).esAnfitrion, true);
  a.permitirAnfitrion(beto.id, false); assert.equal(a.sesion(beto.token).esAnfitrion, false);
  assert.throws(() => a.permitirAnfitrion(ana.id, false), /dueño/);
  assert.throws(() => a.permitirAnfitrion('nadie', true), /no existe/);
});
test('revisión: solo se guarda el secreto de las manos pedidas por quien las jugó', () => {
  const a = nuevo();
  const orden = ['x', 'y'].map(id => ({ id, nombre: id }));
  for (const mano of [1, 2]) a.registrarMano('m1', { mano, secreto: `s${mano}`, codigo: `c${mano}`, orden });
  a.registrarMano('m1', { mano: 3, secreto: 's3', codigo: 'c3', orden: [orden[1]] });
  for (const malo of [9, '1', null, 1.5]) assert.throws(() => a.pedirRevision('m1', malo, 'x'), /no existe/);
  assert.throws(() => a.pedirRevision('m1', 3, 'x'), /quien jugó/);
  a.pedirRevision('m1', 2, 'x');
  assert.throws(() => a.registro('m1', 'x'), /no existe/); // con la noche abierta no se revela nada
  const fila = id => ({ id, nombre: id, comprado: 1, final: 1, neto: 0 });
  a.cerrarNoche('m1', [fila('x'), fila('y')], 5);
  const r = a.registro('m1', 'x');
  assert.deepEqual(r.manos.map(m => [m.mano, m.secreto, m.codigo]), [[1, undefined, 'c1'], [2, 's2', 'c2'], [3, undefined, 'c3']]);
  assert.throws(() => a.registro('m1', 'z'), /no existe/);
  assert.deepEqual([a.noches('x')[0].manos, a.noches('x')[0].revisadas], [3, 1]);
});
