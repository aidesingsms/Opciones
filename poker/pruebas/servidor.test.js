import { test, beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { request } from 'node:http';
import { abrirAlmacen } from '../app/almacen.js';
import { revisarMano } from '../app/publico/sello.js';
import { crearServidor } from '../app/servidor.js';

const ORIGEN = 'https://poker.test';
const CONFIG = { fichas: 1000, chica: 5, grande: 10, recompras: true };
let almacen, servidor, base, registros;
const errorOriginal = console.error;

beforeEach(async () => {
  registros = [];
  console.error = (...a) => registros.push(a.join(' '));
  almacen = abrirAlmacen(':memory:');
  almacen.crearAnfitrion('Ana', '111111');
  await arrancar();
});
afterEach(async () => { console.error = errorOriginal; await servidor.apagar(); almacen.cerrar(); });

async function arrancar(voz) {
  servidor = crearServidor({ almacen, origen: ORIGEN, voz });
  await new Promise(r => servidor.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${servidor.address().port}`;
}
const post = (ruta, cuerpo = {}, cookie = '', extra = {}) => fetch(base + ruta, {
  method: 'POST', headers: { origin: ORIGEN, cookie, 'x-forwarded-for': '1.1.1.1', ...extra },
  body: typeof cuerpo === 'string' ? cuerpo : JSON.stringify(cuerpo) });
async function entrar(nombre, pin = '111111') {
  const r = await post('/api/entrar', { nombre, pin });
  assert.equal(r.status, 200);
  return r.headers.get('set-cookie').split(';')[0];
}
/** Abre el SSE y permite esperar la primera vista que cumpla una condición. */
async function escuchar(id, cookie) {
  const control = new AbortController();
  const r = await fetch(`${base}/api/mesa/${id}/eventos`, { headers: { cookie }, signal: control.signal });
  assert.equal(r.status, 200);
  const lector = r.body.pipeThrough(new TextDecoderStream()).getReader();
  let texto = '';
  return {
    cerrar: () => control.abort(),
    async hasta(cumple) {
      for (;;) {
        let fin;
        while ((fin = texto.indexOf('\n\n')) >= 0) {
          const bloque = texto.slice(0, fin);
          texto = texto.slice(fin + 2);
          if (!bloque.startsWith('data: ')) continue;
          const vista = JSON.parse(bloque.slice(6));
          if (cumple(vista)) return vista;
        }
        const { value, done } = await lector.read();
        if (done) throw new Error('se cerró la conexión');
        texto += value;
      }
    },
  };
}
async function partida() {
  const ana = await entrar('Ana'), beto = await entrar('Beto');
  const { id } = await (await post('/api/mesa', CONFIG, ana)).json();
  await post(`/api/mesa/${id}/pedirAsiento`, {}, beto);
  const ea = await escuchar(id, ana);
  const { solicitudes } = await ea.hasta(v => v.solicitudes.length === 1);
  assert.equal((await post(`/api/mesa/${id}/aprobar`, { id: solicitudes[0].id }, ana)).status, 200);
  assert.equal((await post(`/api/mesa/${id}/empezar`, {}, ana)).status, 200);
  const va = await ea.hasta(v => v.mano);
  return { id, ana, beto, ea, va };
}
const misCartas = v => v.jugadores.find(j => j.id === v.miId).cartas;

test('sin sesión: 401', async () => {
  assert.equal((await post('/api/mesa', CONFIG)).status, 401);
  assert.equal((await fetch(`${base}/api/noches`)).status, 401);
  assert.equal((await fetch(`${base}/api/yo`)).status, 401);
});
test('la cookie es HttpOnly, Secure y SameSite', async () => {
  const c = (await post('/api/entrar', { nombre: 'Beto', pin: '111111' })).headers.get('set-cookie');
  for (const parte of ['HttpOnly', 'Secure', 'SameSite=Lax', 'Path=/']) assert.ok(c.includes(parte));
});
test('POST desde otro sitio o sin Origin: 403', async () => {
  assert.equal((await post('/api/entrar', { nombre: 'Beto', pin: '111111' }, '', { origin: 'https://malo.com' })).status, 403);
  const r = await fetch(`${base}/api/entrar`, { method: 'POST', body: '{}' });
  assert.equal(r.status, 403);
});
test('cuerpo grande 413; JSON roto o que no es objeto 400', async () => {
  assert.equal((await post('/api/entrar', 'x'.repeat(5000))).status, 413);
  for (const c of ['{roto', 'null', '[]', '5', '']) assert.equal((await post('/api/entrar', c)).status, 400);
});
test('solo el anfitrión crea mesa, y cada uno solo una a la vez', async () => {
  const ana = await entrar('Ana'), beto = await entrar('Beto');
  assert.equal((await post('/api/mesa', CONFIG, beto)).status, 403);
  const r = await post('/api/mesa', CONFIG, ana);
  const { id } = await r.json();
  assert.match(id, /^[\w-]{12}$/);
  assert.equal((await post('/api/mesa', CONFIG, ana)).status, 409);
  const yo = async c => (await fetch(`${base}/api/yo`, { headers: { cookie: c } })).json();
  assert.deepEqual((await yo(ana)).mesas, [{ id, anfitrion: 'Ana', mia: true }]);
  assert.deepEqual((await yo(beto)).mesas, []);
});
test('acción inválida: 400 y la mesa no cambia; turno viejo: 409', async () => {
  const { id, ana, va, ea } = await partida();
  for (const hasta of ['50', -20, 10.5, null]) {
    assert.equal((await post(`/api/mesa/${id}/actuar`, { turnoId: va.turnoId, accion: { tipo: 'subir', hasta } }, ana)).status, 400);
  }
  const igualar = { turnoId: va.turnoId, accion: { tipo: 'igualar' } };
  const dos = await Promise.all([post(`/api/mesa/${id}/actuar`, igualar, ana), post(`/api/mesa/${id}/actuar`, igualar, ana)]);
  assert.deepEqual(dos.map(r => r.status).toSorted(), [200, 409]);
  const v = await ea.hasta(x => x.turnoId !== va.turnoId);
  assert.equal(v.jugadores.find(j => j.id === v.miId).fichas, 990);
  ea.cerrar();
});
test('nadie actúa por otro: la identidad sale de la cookie', async () => {
  const { id, beto, va, ea } = await partida();
  const r = await post(`/api/mesa/${id}/actuar`, { turnoId: va.turnoId, id: va.miId, accion: { tipo: 'retirarse' } }, beto);
  assert.equal(r.status, 400);
  ea.cerrar();
});
test('dos pestañas ven lo mismo; cerrar una no saca al jugador; reconectar conserva las cartas', async () => {
  const { id, beto, ea } = await partida();
  const p1 = await escuchar(id, beto), p2 = await escuchar(id, beto);
  const v1 = await p1.hasta(v => v.mano), v2 = await p2.hasta(v => v.mano);
  assert.deepEqual(misCartas(v1), misCartas(v2));
  p1.cerrar(); p2.cerrar();
  const p3 = await escuchar(id, beto);
  const v3 = await p3.hasta(() => true);
  assert.deepEqual([misCartas(v3), v3.yo], [misCartas(v1), 'jugando']);
  p3.cerrar(); ea.cerrar();
});
test('reiniciar el servicio: la mesa vuelve en pausa con las fichas del inicio de la mano', async () => {
  const { id, ana, ea } = await partida();
  ea.cerrar();
  await servidor.apagar();
  await arrancar();
  const e = await escuchar(id, ana);
  const v = await e.hasta(() => true);
  assert.deepEqual([v.pausada, v.mano, v.jugadores.map(j => j.fichas)], [true, null, [1000, 1000]]);
  e.cerrar();
});
test('cerrar guarda la noche y permite crear otra mesa', async () => {
  const { id, ana, beto, ea } = await partida();
  assert.equal((await post(`/api/mesa/${id}/cerrar`, {}, ana)).status, 200);
  const v = await ea.hasta(x => x.cerrada);
  assert.equal(v.tabla.length, 2);
  const noches = await (await fetch(`${base}/api/noches`, { headers: { cookie: beto } })).json();
  assert.equal(noches[0].tabla.length, 2);
  assert.equal((await post('/api/mesa', CONFIG, ana)).status, 200);
  ea.cerrar();
});
test('cerrar una mesa sin haber jugado no deja noche en el historial', async () => {
  const ana = await entrar('Ana');
  const { id } = await (await post('/api/mesa', CONFIG, ana)).json();
  assert.equal((await post(`/api/mesa/${id}/cerrar`, {}, ana)).status, 200);
  assert.deepEqual(await (await fetch(`${base}/api/noches`, { headers: { cookie: ana } })).json(), []);
  assert.deepEqual(almacen.mesasAbiertas(), []);
});
test('más de 20 entradas por minuto desde una IP: 429, sin afectar a otra', async () => {
  // El cliente puede inventar el comienzo de X-Forwarded-For; solo cuenta el último valor, que pone Caddy.
  const intento = (ip, k = 0) => post('/api/entrar', { nombre: 'x', pin: '1' }, '', { 'x-forwarded-for': `9.9.9.${k}, ${ip}` });
  for (let i = 0; i < 20; i++) assert.equal((await intento('2.2.2.2', i)).status, 400);
  assert.equal((await intento('2.2.2.2')).status, 429);
  assert.equal((await intento('3.3.3.3')).status, 400);
});
test('más de 40 órdenes en 10 segundos de un mismo jugador: 429', async () => {
  const { id, ana, beto, ea } = await partida();
  const estados = [];
  for (let i = 0; i < 45; i++) estados.push((await post(`/api/mesa/${id}/reaccionar`, { emoji: '👍' }, beto)).status);
  assert.equal(estados[0], 200);
  assert.equal(estados.at(-1), 429);
  assert.equal((await post(`/api/mesa/${id}/reaccionar`, { emoji: '👍' }, ana)).status, 200);
  ea.cerrar();
});
test('rutas desconocidas y escapes de carpeta: 404', async () => {
  const crudo = path => new Promise((ok, mal) => {
    const { port } = servidor.address();
    request({ port, host: '127.0.0.1', path }, r => { r.resume(); ok(r.statusCode); }).on('error', mal).end();
  });
  for (const r of ['/../almacen.js', '/almacen.js', '/%2e%2e/almacen.js', '/publico/index.html', '/nada', '//']) assert.equal(await crudo(r), 404);
  const ana = await entrar('Ana');
  assert.equal((await post('/api/mesa/noexiste/empezar', {}, ana)).status, 404);
  const { id } = await (await post('/api/mesa', CONFIG, ana)).json();
  for (const orden of ['constructor', 'detener', 'datos', 'vista']) assert.equal((await post(`/api/mesa/${id}/${orden}`, {}, ana)).status, 404);
});
test('error inesperado: 500 genérico; los registros no llevan cartas ni PIN', async () => {
  const { va, ea, ana } = await partida();
  almacen.noches = () => { throw new Error('detalle interno'); };
  const r = await fetch(`${base}/api/noches`, { headers: { cookie: ana } });
  assert.equal(r.status, 500);
  assert.ok(!(await r.text()).includes('detalle'));
  await post('/api/entrar', '{"nombre":"Ana","pin":"111111"', '');
  const texto = registros.join('\n');
  assert.ok(texto.includes('detalle interno') && !texto.includes('111111'));
  for (const c of misCartas(va)) assert.ok(!texto.includes(c));
  ea.cerrar();
});
test('salud y cabeceras de seguridad', async () => {
  const r = await fetch(`${base}/salud`);
  assert.equal(r.status, 200);
  assert.match(r.headers.get('content-security-policy'), /default-src 'self'/);
});

/** Voz de mentira: anota lo que se le pide y nunca termina de contestar. */
function vozLenta() {
  const llamadas = [];
  const colgar = (...a) => { llamadas.push(a); return new Promise(() => {}); };
  return { llamadas, url: 'wss://voz.test', pase: (sala, u) => `pase-${sala}-${u.nombre}`,
    sacar: (...a) => colgar('sacar', ...a), cerrar: (...a) => colgar('cerrar', ...a) };
}
async function conVoz() {
  await servidor.apagar();
  const voz = vozLenta();
  await arrancar(voz);
  return voz;
}
test('voz: solo entra quien está sentado y mientras se juega', async () => {
  await conVoz();
  const ana = await entrar('Ana'), beto = await entrar('Beto'), xavi = await entrar('Xavi');
  const { id } = await (await post('/api/mesa', CONFIG, ana)).json();
  const pedirVoz = c => post(`/api/mesa/${id}/voz`, {}, c);
  assert.equal((await pedirVoz('')).status, 401);
  assert.equal((await pedirVoz(ana)).status, 409);
  const e = await escuchar(id, ana);
  await post(`/api/mesa/${id}/pedirAsiento`, {}, beto);
  const { solicitudes } = await e.hasta(v => v.solicitudes.length === 1);
  await post(`/api/mesa/${id}/aprobar`, { id: solicitudes[0].id }, ana);
  await post(`/api/mesa/${id}/empezar`, {}, ana);
  assert.equal((await e.hasta(v => v.mano)).voz, true);
  assert.equal((await pedirVoz(xavi)).status, 403);
  await post(`/api/mesa/${id}/ausentar`, {}, beto);
  const r = await pedirVoz(beto);
  assert.equal(r.status, 200);
  assert.deepEqual(await r.json(), { url: 'wss://voz.test', pase: `pase-${id}-Beto` });
  await post(`/api/mesa/${id}/irse`, {}, beto);
  assert.equal((await pedirVoz(beto)).status, 403);
  await post(`/api/mesa/${id}/cerrar`, {}, ana);
  assert.equal((await pedirVoz(ana)).status, 409);
  e.cerrar();
});
test('voz: levantarse saca de la llamada y terminar la cierra, sin frenar el juego', async () => {
  const voz = await conVoz();
  const { id, ana, beto, ea, va } = await partida();
  const betoId = va.jugadores.find(j => j.nombre === 'Beto').id;
  const inicio = Date.now();
  assert.equal((await post(`/api/mesa/${id}/irse`, {}, beto)).status, 200);
  assert.equal((await post(`/api/mesa/${id}/cerrar`, {}, ana)).status, 200);
  assert.ok(Date.now() - inicio < 200);
  assert.deepEqual(voz.llamadas, [['sacar', id, betoId], ['cerrar', id]]);
  ea.cerrar();
});
test('sin voz configurada: 404, la vista lo dice y la CSP no abre nada', async () => {
  const { id, ana, ea, va } = await partida();
  assert.equal(va.voz, false);
  assert.equal((await post(`/api/mesa/${id}/voz`, {}, ana)).status, 404);
  assert.ok(!(await fetch(`${base}/salud`)).headers.get('content-security-policy').includes('connect-src'));
  ea.cerrar();
});
test('con voz, la CSP permite solo su dirección', async () => {
  await conVoz();
  assert.match((await fetch(`${base}/salud`)).headers.get('content-security-policy'), /connect-src 'self' wss:\/\/voz\.test;/);
});
test('elegir avatar: se guarda y los demás lo ven en la mesa', async () => {
  const { id, beto, ea } = await partida();
  assert.equal((await post('/api/avatar', { avatar: 99 }, beto)).status, 400);
  assert.equal((await post('/api/avatar', { avatar: 4 }, beto)).status, 200);
  await ea.hasta(v => v.jugadores.some(j => j.nombre === 'Beto' && j.avatar === 4));
  assert.equal((await (await fetch(`${base}/api/yo`, { headers: { cookie: beto } })).json()).avatar, 4);
  assert.equal((await post(`/api/mesa/${id}/cambiarAvatar`, { avatar: 1 }, beto)).status, 404);
  ea.cerrar();
});
test('mostrar solo acepta sí o no', async () => {
  const { id, ana, va, ea } = await partida();
  await post(`/api/mesa/${id}/actuar`, { turnoId: va.turnoId, accion: { tipo: 'retirarse' } }, ana);
  assert.equal((await post(`/api/mesa/${id}/mostrar`, { mostrar: 'x' }, ana)).status, 400);
  ea.cerrar();
});

/** Entra, recibe el permiso por invitación y arma su mesa. */
async function anfitrionInvitado(nombre, dueno) {
  const cookie = await entrar(nombre);
  const { token } = await (await post('/api/invitacion', {}, dueno)).json();
  assert.equal((await post('/api/usar-invitacion', { token }, cookie)).status, 200);
  return cookie;
}
const crearMesa = async cookie => (await (await post('/api/mesa', CONFIG, cookie)).json()).id;
const yoDe = async cookie => (await fetch(`${base}/api/yo`, { headers: { cookie } })).json();

test('solo el dueño invita y administra anfitriones', async () => {
  const ana = await entrar('Ana'), beto = await anfitrionInvitado('Beto', ana);
  assert.deepEqual([(await yoDe(ana)).esDueno, (await yoDe(beto)).esDueno, (await yoDe(beto)).esAnfitrion], [true, false, true]);
  assert.equal((await post('/api/invitacion', {}, beto)).status, 403);
  const lista = c => fetch(`${base}/api/anfitriones`, { headers: { cookie: c } });
  assert.equal((await lista(beto)).status, 403);
  const cuentas = await (await lista(ana)).json();
  assert.deepEqual(Object.keys(cuentas[0]).toSorted(), ['esAnfitrion', 'esDueno', 'id', 'nombre']);
  const { id } = cuentas.find(c => c.nombre === 'Beto');
  assert.equal((await post('/api/anfitriones', { id, puede: false }, beto)).status, 403);
  assert.equal((await post('/api/anfitriones', { id, puede: 'no' }, ana)).status, 400);
  assert.equal((await post('/api/anfitriones', { id, puede: false }, ana)).status, 200);
  assert.equal((await post('/api/mesa', CONFIG, beto)).status, 403);
});
test('dos mesas a la vez: cada una con su gente, y el dueño no ve ni manda en la ajena', async () => {
  const ana = await entrar('Ana'), beto = await anfitrionInvitado('Beto', ana);
  const deAna = await crearMesa(ana), deBeto = await crearMesa(beto);
  assert.deepEqual((await yoDe(ana)).mesas.map(m => m.id), [deAna]);
  for (const orden of ['empezar', 'pausar', 'cerrar', 'configurar']) assert.equal((await post(`/api/mesa/${deBeto}/${orden}`, CONFIG, ana)).status, 403);
  const e = await escuchar(deBeto, ana);
  const v = await e.hasta(() => true);
  assert.deepEqual([v.yo, v.soyAnfitrion, v.jugadores, v.solicitudes], ['sin asiento', false, undefined, undefined]);
  e.cerrar();
  const caro = await entrar('Caro');
  await post(`/api/mesa/${deBeto}/pedirAsiento`, {}, caro);
  const ea = await escuchar(deAna, ana), eb = await escuchar(deBeto, beto);
  assert.equal((await ea.hasta(() => true)).solicitudes.length, 0);
  const { solicitudes } = await eb.hasta(x => x.solicitudes.length === 1);
  await post(`/api/mesa/${deBeto}/aprobar`, { id: solicitudes[0].id }, beto);
  assert.equal((await post(`/api/mesa/${deBeto}/empezar`, {}, beto)).status, 200);
  await eb.hasta(x => x.mano);
  assert.equal((await post(`/api/mesa/${deBeto}/cerrar`, {}, beto)).status, 200);
  assert.deepEqual((await yoDe(ana)).mesas.map(m => m.id), [deAna]); // la otra sigue
  ea.cerrar(); eb.cerrar();
});
test('cada persona se sienta en una sola mesa', async () => {
  const ana = await entrar('Ana'), beto = await anfitrionInvitado('Beto', ana), caro = await entrar('Caro');
  const deAna = await crearMesa(ana), deBeto = await crearMesa(beto);
  assert.equal((await post(`/api/mesa/${deBeto}/pedirAsiento`, {}, ana)).status, 409);
  // Caro pide en las dos; al aceptarla en una, la otra ya no puede sentarla.
  for (const m of [deAna, deBeto]) assert.equal((await post(`/api/mesa/${m}/pedirAsiento`, {}, caro)).status, 200);
  const { id } = await yoDe(caro);
  assert.equal((await post(`/api/mesa/${deAna}/aprobar`, { id }, ana)).status, 200);
  assert.equal((await post(`/api/mesa/${deBeto}/aprobar`, { id }, beto)).status, 409);
  await post(`/api/mesa/${deAna}/irse`, {}, caro);
  assert.equal((await post(`/api/mesa/${deBeto}/aprobar`, { id }, beto)).status, 200);
  assert.deepEqual((await yoDe(caro)).mesas.map(m => m.id), [deBeto]);
});
test('quien está sentado en otra mesa no puede armar la suya hasta levantarse', async () => {
  const ana = await entrar('Ana'), beto = await anfitrionInvitado('Beto', ana);
  const deAna = await crearMesa(ana);
  await post(`/api/mesa/${deAna}/pedirAsiento`, {}, beto);
  await post(`/api/mesa/${deAna}/aprobar`, { id: (await yoDe(beto)).id }, ana);
  assert.equal((await post('/api/mesa', CONFIG, beto)).status, 409);
  await post(`/api/mesa/${deAna}/irse`, {}, beto);
  assert.equal((await post('/api/mesa', CONFIG, beto)).status, 200);
});
test('máximo tres mesas abiertas; al cerrar una se libera el cupo', async () => {
  const ana = await entrar('Ana');
  const otros = [];
  for (const n of ['Beto', 'Caro', 'Dani']) otros.push(await anfitrionInvitado(n, ana));
  const id = await crearMesa(ana);
  assert.equal((await post('/api/mesa', CONFIG, otros[0])).status, 200);
  assert.equal((await post('/api/mesa', CONFIG, otros[1])).status, 200);
  assert.equal((await post('/api/mesa', CONFIG, otros[2])).status, 409);
  await post(`/api/mesa/${id}/cerrar`, {}, ana);
  assert.equal((await post('/api/mesa', CONFIG, otros[2])).status, 200);
});
test('reiniciar conserva todas las mesas', async () => {
  const ana = await entrar('Ana'), beto = await anfitrionInvitado('Beto', ana);
  const ids = [await crearMesa(ana), await crearMesa(beto)];
  await servidor.apagar(); await arrancar();
  assert.deepEqual([(await yoDe(ana)).mesas[0].id, (await yoDe(beto)).mesas[0].id], ids);
});
test('una mesa olvidada 12 horas se cierra sola y guarda la noche; una activa no', async () => {
  const { id, ana, ea } = await partida();
  servidor.salon.cerrarAbandonadas(Date.now() + 11 * 3_600_000);
  assert.equal((await yoDe(ana)).mesas[0].id, id);
  servidor.salon.cerrarAbandonadas(Date.now() + 13 * 3_600_000);
  assert.ok((await ea.hasta(v => v.cerrada)).tabla);
  assert.equal((await (await fetch(`${base}/api/noches`, { headers: { cookie: ana } })).json()).length, 1);
  ea.cerrar();
});
test('sorteo, revisión y registro de la noche, de punta a punta', async () => {
  const { id, ana, beto, ea, va } = await partida();
  const sello = await (await fetch(`${base}/api/mesa/${id}/sello`, { headers: { cookie: ana } })).json();
  assert.equal(sello.codigo, va.mano.codigo);
  assert.equal(sello.secreto, undefined);
  const caro = await entrar('Caro');
  assert.equal((await fetch(`${base}/api/mesa/${id}/sello`, { headers: { cookie: caro } })).status, 404);
  assert.equal((await post(`/api/mesa/${id}/pedirRevision`, { mano: 1 }, caro)).status, 403);
  assert.equal((await post(`/api/mesa/${id}/pedirRevision`, { mano: 1 }, beto)).status, 200);
  assert.deepEqual((await ea.hasta(v => v.revisiones?.length)).revisiones, [{ mano: 1, pidio: 'Beto' }]);
  assert.equal((await fetch(`${base}/api/noche/${id}`, { headers: { cookie: ana } })).status, 404);
  await post(`/api/mesa/${id}/cerrar`, {}, ana);
  assert.equal((await post(`/api/mesa/${id}/pedirRevision`, { mano: 1 }, beto)).status, 409);
  const registro = await (await fetch(`${base}/api/noche/${id}`, { headers: { cookie: ana } })).json();
  assert.deepEqual(revisarMano({ mesa: id, ...registro.manos[0] }), []);
  assert.equal(registro.manos[0].codigo, va.mano.codigo);
  assert.equal((await fetch(`${base}/api/noche/${id}`, { headers: { cookie: caro } })).status, 404);
  ea.cerrar();
});
test('la app se puede instalar: enlace, manifiesto e íconos del tamaño que dicen', async () => {
  const pagina = await fetch(`${base}/instalar`);
  assert.equal(pagina.status, 200);
  assert.match(await pagina.text(), /rel="manifest"/);
  const r = await fetch(`${base}/manifest.webmanifest`);
  assert.match(r.headers.get('content-type'), /application\/manifest\+json/);
  const m = await r.json();
  assert.deepEqual([m.start_url, m.scope, m.display], ['/', '/', 'standalone']);
  assert.ok(m.icons.some(i => i.purpose === 'maskable'));
  for (const { src, sizes } of [...m.icons, { src: '/icono-180.png', sizes: '180x180' }]) {
    const png = Buffer.from(await (await fetch(base + src)).arrayBuffer());
    assert.equal(png.subarray(1, 4).toString(), 'PNG');
    assert.equal(`${png.readUInt32BE(16)}x${png.readUInt32BE(20)}`, sizes);
  }
});
