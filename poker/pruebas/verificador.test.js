import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Mesa } from '../app/mesa.js';
import { crearVerificador } from '../app/publico/verificador.js';
import * as S from '../app/publico/sello.js';

const CONFIG = { fichas: 60, ante: 1, chica: 0, grande: 0, recompras: true, pausa: 3 };
const copiar = x => JSON.parse(JSON.stringify(x));
const respiro = () => new Promise(r => setImmediate(r));

/** Mesa real con un verificador por jugador. `trampa` altera lo que el servidor le manda a cada quien. */
function armar(trampa = {}) {
  const mesa = new Mesa({ id: 'm1', anfitrion: { id: 'A', nombre: 'Ana' }, config: CONFIG });
  mesa.pedirAsiento('B', 'Beto'); mesa.aprobar('A', 'B');
  const guardados = {};
  const v = Object.fromEntries(['A', 'B'].map(id => [id, crearVerificador({
    ordenar: async (orden, c) => mesa[orden](id, c.mano, c.sello ?? c.aporte),
    pedirSello: async () => (trampa.sello ?? (x => x))(copiar(mesa.sello(id)), id),
    guardar: (mano, codigo) => { guardados[`${id}${mano}`] = codigo; }, alCambiar() {},
  })]));
  const mandar = async () => { for (let i = 0; i < 4; i++) { for (const id of ['A', 'B']) await v[id].recibir((trampa.vista ?? (x => x))(copiar(mesa.vista(id)), id)); await respiro(); } };
  return { mesa, v, mandar, guardados };
}
const pasar = (mesa, id) => mesa.actuar(id, mesa.vista(id).turnoId, { tipo: 'pasar' });
async function hastaElFinal({ mesa, mandar }) {
  await mandar(); mesa.empezar('A'); await mandar();
  for (let i = 0; i < 4; i++) { pasar(mesa, 'B'); pasar(mesa, 'A'); await mandar(); }
}

test('mano honesta: los dos aportan y todo queda verificado de principio a fin', async () => {
  const x = armar();
  await x.mandar(); x.mesa.empezar('A'); await x.mandar();
  assert.deepEqual(['A', 'B'].map(i => [x.v[i].estado, x.v[i].aporte, x.v[i].comprobadas]), [['verificada', true, 2], ['verificada', true, 2]]);
  for (let i = 0; i < 4; i++) { pasar(x.mesa, 'B'); pasar(x.mesa, 'A'); await x.mandar(); }
  assert.deepEqual([x.v.A.estado, x.v.A.comprobadas], ['verificada', 9]);
  assert.equal(x.guardados.A1, x.guardados.B1);
  assert.equal(x.v.A.codigo, S.codigoCorto(x.guardados.A1));
  x.mesa.detener();
});
const alerta = (nombre, trampa, motivo, soloA = true) => test(`detecta: ${nombre}`, async () => {
  const x = armar(trampa);
  await hastaElFinal(x);
  assert.equal(x.v.A.estado, 'alerta');
  assert.match(x.v.A.motivo, motivo);
  if (soloA) assert.equal(x.v.B.estado, 'verificada');
  x.mesa.detener();
});
const soloA = f => (d, id) => (id === 'A' ? f(d) ?? d : d);
alerta('una carta común cambiada', { vista: soloA(v => { if (v.mano?.comunes.length === 5) v.mano.comunes[4] = v.mano.comunes[4] === 'As' ? 'Ks' : 'As'; }) }, /carta/);
alerta('una carta propia cambiada', { vista: soloA(v => { const yo = v.jugadores.find(j => j.id === 'A'); if (yo.cartas) yo.cartas[0] = yo.cartas[0] === 'As' ? 'Ks' : 'As'; }) }, /carta/);
alerta('la carta que muestra el rival, cambiada', { vista: soloA(v => { const b = v.jugadores.find(j => j.id === 'B'); if (b.cartas) b.cartas[1] = b.cartas[1] === 'As' ? 'Ks' : 'As'; }) }, /carta/);
alerta('una carta sin su prueba', { vista: soloA(v => { if (v.mano?.comunes.length) delete v.mano.pruebas[5]; }) }, /carta/);
alerta('otra baraja sellada a mitad de la mano', { vista: soloA(v => { if (v.mano?.comunes.length >= 3) v.mano.codigo = 'f'.repeat(64); }) }, /cambió/);
alerta('ignorar mi azar', { sello: soloA(s => { s.aportes = s.aportes.filter(a => a.id !== 'A'); s.codigo = S.codigoDe({ mesa: 'm1', ...s }); }) }, /azar|código/);
alerta('un secreto distinto del sellado antes', { sello: soloA(s => { s.selloSecreto = 'a'.repeat(64); s.codigo = S.codigoDe({ mesa: 'm1', ...s }); }) }, /secreto|código/);
alerta('el orden de reparto cambiado', { sello: soloA(s => { s.orden.reverse(); }) }, /orden|código/);
test('detecta: repetir el sorteo después de que revelé', async () => {
  let otro = false;
  const x = armar({ vista: soloA(v => { if (otro) { v.mano = null; v.sorteo = { mano: 1, selloSecreto: 'b'.repeat(64), fase: 'sellando' }; } }) });
  await x.mandar(); x.mesa.empezar('A'); await x.mandar();
  otro = true;
  await x.v.A.recibir((() => { const v = copiar(x.mesa.vista('A')); v.mano = null; v.sorteo = { mano: 1, selloSecreto: 'b'.repeat(64), fase: 'sellando' }; return v; })());
  assert.match(x.v.A.motivo, /repitió/);
  x.mesa.detener();
});
test('no revelo si mi sello no está en la lista o el secreto cambió', async () => {
  for (const cambio of [s => { s.sellos.A = 'c'.repeat(64); }, s => { s.selloSecreto = 'd'.repeat(64); }]) {
    const enviados = [];
    const v = crearVerificador({ ordenar: async (o, c) => enviados.push([o, c]), pedirSello: async () => ({}), guardar() {}, alCambiar() {} });
    const base = { id: 'm1', miId: 'A', yo: 'jugando', jugadores: [], mano: null };
    await v.recibir({ ...base, sorteo: { mano: 1, selloSecreto: 'a'.repeat(64), fase: 'sellando' } });
    const sorteo = { mano: 1, selloSecreto: 'a'.repeat(64), fase: 'revelando', sellos: { A: enviados[0][1].sello } };
    cambio(sorteo);
    await v.recibir({ ...base, sorteo });
    assert.deepEqual(enviados.map(e => e[0]), ['sellar']);
  }
});
test('entrar a mitad de la mano: comprueba las cartas, sin decir que aporté', async () => {
  const x = armar();
  x.mesa.empezar('A'); await x.mandar();
  assert.deepEqual([x.v.A.estado, x.v.A.aporte], ['verificada', false]);
  x.mesa.detener();
});
test('si la comprobación no se puede hacer (red), no acusa: queda pendiente y reintenta', async () => {
  let falla = true;
  const x = armar({ sello: s => { if (falla) throw new Error('sin red'); return s; } });
  x.mesa.empezar('A'); await x.mandar();
  assert.equal(x.v.A.estado, 'pendiente');
  falla = false; await x.mandar();
  assert.equal(x.v.A.estado, 'verificada');
  x.mesa.detener();
});
