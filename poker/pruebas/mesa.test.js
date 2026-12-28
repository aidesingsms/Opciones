import { test, beforeEach, afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { Mesa } from '../app/mesa.js';
import { crearMazo } from '../app/cartas.js';
import { mazoCon } from './ayudas.js';

const CONFIG = { fichas: 1000, chica: 5, grande: 10, recompras: true, pausa: 5 };
beforeEach(() => mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 1_000_000 }));
afterEach(() => mock.timers.reset());

function crear(ids = 'AB', config = CONFIG) {
  const mesa = new Mesa({ id: 'm1', anfitrion: { id: 'A', nombre: 'Ana' }, config, mazoNuevo: crearMazo });
  for (const id of ids.slice(1)) { mesa.pedirAsiento(id, `Nombre ${id}`); mesa.aprobar('A', id); }
  return mesa;
}
const empezada = (ids, config) => { const m = crear(ids, config); m.empezar('A'); return m; };
const jugador = (mesa, id, quien = 'A') => mesa.vista(quien).jugadores.find(j => j.id === id);
const turno = mesa => mesa.vista('A').mano.turno;
const actuar = (mesa, id, tipo, hasta) => mesa.actuar(id, mesa.vista(id).turnoId, { tipo, hasta });
const suma = mesa => mesa.datos().jugadores.reduce((s, j) => s + j.fichas, 0);

test('privacidad: solo veo mis cartas', () => {
  const mesa = empezada('ABC');
  const mias = jugador(mesa, 'A').cartas;
  assert.equal(mias.length, 2);
  const texto = JSON.stringify(mesa.vista('A'));
  assert.deepEqual(crearMazo().filter(c => texto.includes(`"${c}"`)).toSorted(), mias.toSorted());
  assert.equal(jugador(mesa, 'B').cartas, null);
});
test('privacidad: sin asiento no se ve la mesa', () => {
  const mesa = empezada('AB');
  mesa.pedirAsiento('X', 'Xavi');
  const v = mesa.vista('X');
  assert.deepEqual([v.yo, v.jugadores, v.mano], ['pendiente', undefined, undefined]);
  assert.equal(mesa.vista('Z').yo, 'sin asiento');
});
test('al llegar al final se muestran las cartas', () => {
  const mesa = empezada('AB');
  actuar(mesa, 'A', 'subir', 1000); actuar(mesa, 'B', 'igualar');
  assert.equal(jugador(mesa, 'B').cartas.length, 2);
});
test('doble toque: el segundo no cuenta', () => {
  const mesa = empezada('ABC');
  const { turnoId } = mesa.vista('A');
  mesa.actuar('A', turnoId, { tipo: 'igualar' });
  assert.throws(() => mesa.actuar('A', turnoId, { tipo: 'igualar' }), /Ese turno ya pasó/);
  assert.equal(jugador(mesa, 'A').fichas, 990);
});
test('un toque tardío no actúa en el turno siguiente del mismo jugador', () => {
  const mesa = empezada('AB');
  actuar(mesa, 'A', 'igualar');
  const viejo = mesa.vista('B').turnoId;
  mesa.actuar('B', viejo, { tipo: 'pasar' }); // en el flop B vuelve a hablar primero
  assert.equal(turno(mesa), 'B');
  assert.throws(() => mesa.actuar('B', viejo, { tipo: 'pasar' }), /Ese turno ya pasó/);
});
test('tiempo agotado: se retira si debe, pasa si puede', () => {
  const mesa = empezada('ABC');
  mock.timers.tick(30_000);
  assert.equal(jugador(mesa, 'A').retirado, true);
  actuar(mesa, 'B', 'igualar');
  mock.timers.tick(30_000);
  assert.deepEqual([jugador(mesa, 'C').retirado, mesa.vista('A').mano.fase], [false, 'flop']);
});
test('dos turnos seguidos agotados: ausente y sin cartas hasta volver', () => {
  const mesa = empezada('ABC');
  actuar(mesa, 'A', 'igualar'); actuar(mesa, 'B', 'igualar');
  mock.timers.tick(30_000); // C pasa
  actuar(mesa, 'B', 'pasar');
  mock.timers.tick(30_000); // C pasa otra vez y queda ausente
  assert.equal(jugador(mesa, 'C').estado, 'ausente');
  actuar(mesa, 'A', 'retirarse'); // C queda solo contra B y pasa sin esperar
  actuar(mesa, 'B', 'subir', 10);
  mock.timers.tick(5_000);
  assert.equal(jugador(mesa, 'C').enMano, false);
  mesa.volver('C');
  assert.equal(jugador(mesa, 'C').estado, 'jugando');
});
test('pausa: congela el reloj y las acciones', () => {
  const mesa = empezada('AB');
  mock.timers.tick(10_000);
  mesa.pausar('A');
  mock.timers.tick(300_000);
  assert.throws(() => actuar(mesa, 'A', 'igualar'), /pausa/);
  mesa.reanudar('A');
  assert.equal(mesa.vista('A').segundosRestantes, 20);
  mock.timers.tick(20_000);
  assert.equal(mesa.vista('A').mano.fase, 'fin');
});
test('pausa entre manos: no empieza otra hasta reanudar', () => {
  const mesa = empezada('AB');
  actuar(mesa, 'A', 'retirarse');
  mesa.pausar('A');
  mock.timers.tick(60_000);
  assert.equal(mesa.vista('A').mano.numero, 1);
  mesa.reanudar('A');
  mock.timers.tick(5_000);
  assert.equal(mesa.vista('A').mano.numero, 2);
});
test('irse a mitad de mano: se retira, su apuesta queda y el turno avanza', () => {
  const mesa = empezada('ABC');
  actuar(mesa, 'A', 'subir', 100);
  mesa.irse('B');
  assert.deepEqual([turno(mesa), mesa.vista('A').mano.bote], ['C', 115]);
  mesa.irse('A');
  assert.equal(jugador(mesa, 'C', 'C').fichas, 1105);
  assert.equal(mesa.vista('C').jugadores.length, 1);
  assert.equal(suma(mesa), 3000);
});
test('irse fuera de turno no reinicia el reloj del que piensa', () => {
  const mesa = empezada('ABC');
  mock.timers.tick(10_000);
  const { turnoId } = mesa.vista('A');
  mesa.irse('C');
  assert.deepEqual([mesa.vista('A').turnoId, mesa.vista('A').segundosRestantes], [turnoId, 20]);
});
test('quien se fue vuelve con sus fichas, no con fichas nuevas', () => {
  const mesa = empezada('ABC');
  actuar(mesa, 'A', 'igualar');
  mesa.irse('B');
  actuar(mesa, 'C', 'pasar');
  actuar(mesa, 'C', 'subir', 10); actuar(mesa, 'A', 'retirarse');
  mesa.pedirAsiento('B', 'Nombre B'); mesa.aprobar('A', 'B');
  assert.equal(jugador(mesa, 'B').fichas, 995);
});
/** A (995 fichas) pierde todo contra B, que lleva ases. */
const quebrar = config => {
  const mesa = empezada('AB', config);
  mesa.mazoNuevo = () => mazoCon('7s As 2d Ah 3c Kd Qd 9h 4c 8c 5d Js'); // B reparte: A recibe 7-2 y B ases
  actuar(mesa, 'A', 'retirarse');
  mock.timers.tick(5_000);
  actuar(mesa, 'B', 'subir', 1005); actuar(mesa, 'A', 'igualar'); // A tenía 995
  assert.equal(jugador(mesa, 'A').fichas, 0);
  return mesa;
};
test('sin fichas: el juego espera y sigue solo cuando el anfitrión autoriza', () => {
  const mesa = quebrar();
  mock.timers.tick(600_000);
  assert.deepEqual([mesa.vista('B').mano.numero, mesa.vista('B').esperandoRecompra], [2, ['Ana']]);
  assert.deepEqual(mesa.vista('A').recompras, [{ id: 'A', nombre: 'Ana', monto: 1000, espera: true }]);
  mesa.autorizarRecompra('A', 'A');
  assert.equal(jugador(mesa, 'A').fichas, 1000);
  assert.deepEqual(mesa.vista('B').esperandoRecompra, []);
  assert.equal(mesa.datos().jugadores.find(j => j.id === 'A').comprado, 2000);
  mock.timers.tick(5_000);
  assert.equal(mesa.vista('A').mano.numero, 3);
});
test('solo el anfitrión autoriza o niega, y solo él ve la lista', () => {
  const mesa = quebrar();
  assert.throws(() => mesa.autorizarRecompra('B', 'A'), /anfitrión/);
  assert.throws(() => mesa.negarRecompra('B', 'A'), /anfitrión/);
  assert.equal(mesa.vista('B').recompras, undefined);
  assert.throws(() => mesa.autorizarRecompra('A', 'B'), /ya no está/);
});
test('negada: los demás siguen sin él, y volver a pedir no frena', () => {
  const mesa = quebrar();
  mesa.pedirAsiento('C', 'Caro'); mesa.aprobar('A', 'C');
  mesa.negarRecompra('A', 'A');
  mock.timers.tick(5_000);
  assert.deepEqual([mesa.vista('B').mano.numero, jugador(mesa, 'A').enMano], [3, false]);
  mesa.pedirRecompra('A');
  assert.deepEqual(mesa.vista('A').esperandoRecompra, []);
  assert.equal(mesa.vista('A').recompras[0].espera, false);
  mesa.autorizarRecompra('A', 'A'); // no está en la mano: entra enseguida para la próxima
  assert.equal(jugador(mesa, 'A').fichas, 1000);
});
test('el que quebró puede decir que ya no sigue, o levantarse: el juego no se queda parado', () => {
  for (const salida of ['rechazarRecompra', 'irse']) {
    const mesa = quebrar();
    mesa.pedirAsiento('C', 'Caro'); mesa.aprobar('A', 'C');
    mock.timers.tick(5_000);
    assert.equal(mesa.vista('B').mano.numero, 2);
    mesa[salida]('A');
    mock.timers.tick(5_000);
    assert.equal(mesa.vista('B').mano.numero, 3);
    mesa.detener();
  }
});
test('pedir con fichas todavía: no frena, y si está en una mano se aplica al terminar', () => {
  const mesa = empezada('AB');
  actuar(mesa, 'A', 'retirarse');
  mesa.pedirRecompra('A');
  assert.throws(() => mesa.pedirRecompra('A'), /Ya la pediste/);
  mock.timers.tick(5_000);
  assert.equal(mesa.vista('A').mano.numero, 2);
  mesa.autorizarRecompra('A', 'A', 40);
  assert.equal(jugador(mesa, 'A').fichas, 985); // en juego: 995 menos la ciega
  actuar(mesa, 'B', 'retirarse');
  assert.equal(jugador(mesa, 'A').fichas, 1040); // ganó y se le suman las 40
  assert.equal(suma(mesa), mesa.datos().jugadores.reduce((s, j) => s + j.comprado, 0));
});
test('recompras desactivadas: no se espera a nadie', () => {
  const mesa = quebrar({ ...CONFIG, recompras: false });
  assert.deepEqual(mesa.vista('B').esperandoRecompra, []);
  assert.throws(() => mesa.pedirRecompra('A'), /desactivadas/);
});
test('desactivar las recompras mientras se espera libera el juego', () => {
  const mesa = quebrar();
  mesa.configurar('A', { ...CONFIG, recompras: false });
  assert.deepEqual(mesa.vista('B').esperandoRecompra, []);
});
test('la espera sobrevive a un reinicio', () => {
  const mesa = quebrar();
  const otra = Mesa.restaurar(JSON.parse(JSON.stringify(mesa.datos())), { mazoNuevo: crearMazo });
  otra.reanudar('A');
  mock.timers.tick(60_000);
  assert.deepEqual([otra.vista('B').esperandoRecompra, otra.vista('B').mano], [['Ana'], null]);
  otra.autorizarRecompra('A', 'A');
  mock.timers.tick(5_000);
  assert.equal(otra.vista('B').mano.numero, 3);
});
test('solo el anfitrión manda', () => {
  const mesa = crear('AB');
  mesa.pedirAsiento('C', 'Caro');
  for (const orden of [() => mesa.aprobar('B', 'C'), () => mesa.rechazar('B', 'C'), () => mesa.empezar('B'),
    () => mesa.pausar('B'), () => mesa.reanudar('B'), () => mesa.configurar('B', CONFIG), () => mesa.cerrar('B')]) {
    assert.throws(orden, /anfitrión/);
  }
  assert.equal(mesa.vista('B').solicitudes, undefined);
});
test('máximo nueve sentados', () => {
  const mesa = crear('ABCDEFGHI');
  mesa.pedirAsiento('J', 'Juan');
  assert.throws(() => mesa.aprobar('A', 'J'), /llena/);
});
test('configuración inválida', () => {
  for (const c of [{ chica: -1 }, { grande: 4 }, { fichas: 10 }, { fichas: 1000.5 }, { chica: '5' }, { recompras: 1 }, { ante: -1 }, { ante: 0.5 }, { pausa: 2 }, { pausa: 61 }, { pausa: '9' },
    { chica: 0, grande: 0, ante: 0 }]) {
    assert.throws(() => crear('AB', { ...CONFIG, ...c }));
  }
});
test('configurar rige desde la próxima mano', () => {
  const mesa = empezada('AB');
  mesa.configurar('A', { ...CONFIG, chica: 10, grande: 20 });
  assert.equal(mesa.vista('A').mano.bote, 15);
  actuar(mesa, 'A', 'retirarse');
  mock.timers.tick(5_000);
  assert.equal(mesa.vista('A').mano.bote, 30);
});
test('siguiente mano a los 5 segundos con el botón corrido', () => {
  const mesa = empezada('ABC');
  assert.equal(jugador(mesa, 'A').esBoton, true);
  actuar(mesa, 'A', 'retirarse'); actuar(mesa, 'B', 'retirarse');
  mock.timers.tick(4_999);
  assert.equal(mesa.vista('A').mano.numero, 1);
  mock.timers.tick(1);
  assert.deepEqual([mesa.vista('A').mano.numero, jugador(mesa, 'B').esBoton], [2, true]);
});
test('con menos de dos disponibles espera, y sigue cuando vuelven', () => {
  const mesa = empezada('AB');
  actuar(mesa, 'A', 'retirarse');
  mesa.ausentar('B');
  mock.timers.tick(60_000);
  assert.equal(mesa.vista('A').mano.numero, 1);
  mesa.volver('B');
  mock.timers.tick(5_000);
  assert.equal(mesa.vista('A').mano.numero, 2);
});
test('restaurar a mitad de mano: fichas del inicio y en pausa', () => {
  const mesa = empezada('AB');
  actuar(mesa, 'A', 'subir', 500);
  const otra = Mesa.restaurar(JSON.parse(JSON.stringify(mesa.datos())), { mazoNuevo: crearMazo });
  const v = otra.vista('A');
  assert.deepEqual([v.pausada, v.mano, v.jugadores.map(j => j.fichas)], [true, null, [1000, 1000]]);
  otra.reanudar('A');
  mock.timers.tick(5_000);
  assert.equal(otra.vista('A').mano.numero, 2);
});
test('cerrar anula la mano en curso y cuadra', () => {
  const mesa = empezada('ABC');
  actuar(mesa, 'A', 'retirarse'); actuar(mesa, 'B', 'retirarse');
  mock.timers.tick(5_000);
  actuar(mesa, turno(mesa), 'subir', 300);
  const tabla = mesa.cerrar('A');
  assert.equal(tabla.reduce((s, f) => s + f.neto, 0), 0);
  assert.deepEqual(tabla.map(f => [f.id, f.neto]), [['C', 5], ['A', 0], ['B', -5]]);
  assert.throws(() => mesa.volver('B'), /cerrada/);
  assert.equal(mesa.vista('B').tabla.length, 3);
  assert.equal(mesa.vista('Z').tabla, undefined);
});
test('reacciones: solo las de la lista y desaparecen', () => {
  const mesa = crear('AB');
  assert.throws(() => mesa.reaccionar('A', '<b>'));
  mesa.reaccionar('A', '👍');
  assert.equal(mesa.vista('B').reacciones[0].emoji, '👍');
  mock.timers.tick(4_000);
  assert.equal(mesa.vista('B').reacciones.length, 0);
});
test('irse estando todo dentro: la mano se juega hasta el final', () => {
  const mesa = empezada('ABC');
  actuar(mesa, 'A', 'subir', 1000);
  mesa.irse('A');
  assert.equal(jugador(mesa, 'A', 'B').retirado, false);
  actuar(mesa, 'B', 'retirarse'); actuar(mesa, 'C', 'igualar');
  assert.equal(mesa.vista('B').mano.resultado.mostradas.length, 2);
  assert.equal(suma(mesa), 3000);
});
test('cambiar las fichas antes de empezar iguala a todos', () => {
  const mesa = crear('AB');
  mesa.configurar('A', { ...CONFIG, fichas: 2000 });
  mesa.pedirAsiento('C', 'Caro'); mesa.aprobar('A', 'C');
  assert.deepEqual(mesa.vista('A').jugadores.map(j => j.fichas), [2000, 2000, 2000]);
  mesa.empezar('A');
  mesa.configurar('A', { ...CONFIG, fichas: 500 });
  assert.equal(mesa.cerrar('A').reduce((s, f) => s + f.neto, 0), 0);
});
test('las cartas de quien se fue todo dentro se ven hasta la mano siguiente', () => {
  const mesa = empezada('ABC');
  actuar(mesa, 'A', 'subir', 1000);
  mesa.irse('A');
  actuar(mesa, 'B', 'retirarse'); actuar(mesa, 'C', 'igualar');
  assert.equal(jugador(mesa, 'A', 'B').cartas.length, 2);
  mesa.pedirAsiento('D', 'Dani'); mesa.aprobar('A', 'D');
  const asientos = mesa.vista('B').jugadores.map(j => j.asiento);
  assert.equal(new Set(asientos).size, asientos.length);
  mock.timers.tick(5_000);
  assert.equal(jugador(mesa, 'A', 'B'), undefined);
});
test('la mesa de $30 con $0.50 por mano: bote, reparto y tabla en dólares', () => {
  const mesa = empezada('ABC', { ...CONFIG, fichas: 60, ante: 1, chica: 0, grande: 0 });
  assert.deepEqual([mesa.vista('A').mano.bote, turno(mesa), jugador(mesa, 'A').fichas], [3, 'B', 59]);
  const tabla = mesa.cerrar('A');
  assert.deepEqual(tabla.map(f => [f.comprado, f.neto, f.centavos]), [[60, 0, 50], [60, 0, 50], [60, 0, 50]]);
});
test('el anfitrión elige cuánto se recompra, aunque pase de la entrada', () => {
  const mesa = quebrar();
  for (const monto of [0, -5, 1.5, '40', NaN, null, 1_000_001]) assert.throws(() => mesa.autorizarRecompra('A', 'A', monto), /cantidad/);
  assert.equal(jugador(mesa, 'A').fichas, 0);
  mesa.autorizarRecompra('A', 'A', 2500);
  assert.equal(jugador(mesa, 'A').fichas, 2500);
  assert.equal(mesa.cerrar('A').reduce((s, f) => s + f.neto, 0), 0);
});
test('la pausa entre manos es la de la mesa; por defecto, 10 segundos', () => {
  const { pausa, ...sinPausa } = CONFIG;
  const mesa = empezada('AB', sinPausa);
  actuar(mesa, 'A', 'retirarse');
  assert.equal(mesa.vista('A').proximaEn, 10);
  mock.timers.tick(9_999);
  assert.equal(mesa.vista('A').mano.numero, 1);
  mock.timers.tick(1);
  assert.equal(mesa.vista('A').mano.numero, 2);
  assert.equal(mesa.vista('A').proximaEn, null);
});
test('cuando todos se retiran, solo el que ganó decide si muestra', () => {
  const mesa = empezada('AB');
  actuar(mesa, 'A', 'subir', 20); actuar(mesa, 'B', 'igualar');
  assert.throws(() => mesa.mostrar('A', true), /mostrar/);
  actuar(mesa, 'B', 'pasar'); actuar(mesa, 'A', 'subir', 10); actuar(mesa, 'B', 'retirarse');
  assert.deepEqual([mesa.vista('A').puedeMostrar, mesa.vista('B').puedeMostrar], [true, false]);
  const { cartas } = jugador(mesa, 'A');
  assert.ok(!JSON.stringify(mesa.vista('B')).includes(cartas[0]));
  assert.throws(() => mesa.mostrar('B', true), /mostrar/);
  mesa.mostrar('A', true);
  const v = mesa.vista('B');
  assert.deepEqual(v.jugadores.find(j => j.id === 'A').cartas, cartas);
  assert.equal(v.mano.resultado.mejores.A.length, 5);
  assert.ok(v.mano.resultado.botes[0].detalle);
  assert.equal(mesa.vista('A').puedeMostrar, false);
  assert.throws(() => mesa.mostrar('A', true), /mostrar/);
});
test('no mostrar: nadie las ve y ya no se pregunta', () => {
  const mesa = empezada('AB');
  actuar(mesa, 'A', 'retirarse');
  mesa.mostrar('B', false);
  assert.deepEqual([jugador(mesa, 'B').cartas, mesa.vista('B').puedeMostrar], [null, false]);
});
test('mostrar antes del flop enseña las cartas sin inventar jugada', () => {
  const mesa = empezada('AB');
  actuar(mesa, 'A', 'retirarse');
  mesa.mostrar('B', true);
  const r = mesa.vista('A').mano.resultado;
  assert.deepEqual([jugador(mesa, 'B').cartas.length, r.botes[0].detalle, r.mejores], [2, null, {}]);
});
test('si se llega al final no se pregunta: ya se mostraron', () => {
  const mesa = empezada('AB');
  actuar(mesa, 'A', 'subir', 1000); actuar(mesa, 'B', 'igualar');
  assert.equal(mesa.vista('A').puedeMostrar || mesa.vista('B').puedeMostrar, false);
});
test('el avatar de cada quien se ve en la mesa y se puede cambiar', () => {
  const mesa = crear('AB');
  mesa.cambiarAvatar('B', 7);
  assert.deepEqual(mesa.vista('A').jugadores.map(j => j.avatar), [null, 7]);
  mesa.cambiarAvatar('Z', 3); // no está: no pasa nada
});
test('al terminar, el bote no cuenta lo que nadie igualó', () => {
  const mesa = empezada('AB');
  actuar(mesa, 'A', 'subir', 500);
  assert.equal(mesa.vista('A').mano.bote, 510);
  actuar(mesa, 'B', 'retirarse');
  assert.equal(mesa.vista('A').mano.bote, 20);
});
