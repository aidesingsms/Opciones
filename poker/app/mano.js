// Una mano de Texas Hold'em sin límite. Funciones puras: cada acción devuelve una mano nueva.
import { repartir } from './botes.js';
import { ErrorJuego } from './errores.js';

const SIGUIENTE_FASE = { preflop: 'flop', flop: 'turn', turn: 'river', river: 'fin' };
const CARTAS_DE_FASE = { flop: 3, turn: 1, river: 1, fin: 0 };

const buscar = (m, id) => m.jugadores.find(j => j.id === id);
const enJuego = m => m.jugadores.filter(j => !j.retirado);
const conFichas = m => m.jugadores.filter(j => !j.retirado && !j.todoDentro);

/** Jugadores en orden de asiento, empezando a la izquierda de `asiento`. */
export function desdeIzquierda(jugadores, asiento) {
  const orden = [...jugadores].sort((a, b) => a.asiento - b.asiento);
  return [...orden.filter(j => j.asiento > asiento), ...orden.filter(j => j.asiento <= asiento)];
}

function poner(j, cantidad) {
  const n = Math.min(cantidad, j.fichas);
  j.fichas -= n;
  j.apostado += n;
  j.total += n;
  j.todoDentro = j.fichas === 0;
}

/** `ante`: lo que pone cada uno para recibir cartas; va al bote y no cuenta como apuesta de la ronda. */
export function iniciarMano({ jugadores, boton, ciegas, ante = 0, mazo }) {
  if (jugadores.length < 2 || jugadores.length > 9) throw new ErrorJuego('Se juega con 2 a 9 jugadores');
  const apuestaMinima = Math.max(ciegas.grande, ante, 1);
  const m = {
    fase: 'preflop', comunes: [], turno: null, boton, apuestaMinima,
    apuestaActual: ciegas.grande, subidaMinima: apuestaMinima, mazo: [...mazo], resultado: null,
    // enfrento: apuesta que tenía delante la última vez que actuó en esta ronda (null = no ha actuado)
    jugadores: jugadores.map(({ id, asiento, fichas }) => ({
      id, asiento, fichas, cartas: [], apostado: 0, total: 0, retirado: false, todoDentro: false, enfrento: null,
    })),
  };
  const orden = desdeIzquierda(m.jugadores, boton);
  for (let vuelta = 0; vuelta < 2; vuelta++) for (const j of orden) j.cartas.push(m.mazo.shift());
  for (const j of orden) {
    poner(j, ante);
    j.apostado = 0;
  }
  if (ciegas.grande === 0) return avanzar(m, boton);
  const [chica, grande] = orden.length === 2 ? [orden[1], orden[0]] : orden;
  poner(chica, ciegas.chica);
  poner(grande, ciegas.grande);
  return avanzar(m, grande.asiento);
}

function rondaTerminada(m) {
  const activos = conFichas(m);
  if (activos.length === 0) return true;
  if (activos.length === 1) {
    const [solo] = activos;
    return solo.apostado >= Math.max(...enJuego(m).filter(j => j !== solo).map(j => j.apostado));
  }
  return activos.every(j => j.enfrento !== null && j.apostado === m.apuestaActual);
}

function siguienteFase(m) {
  m.fase = SIGUIENTE_FASE[m.fase];
  const cartas = CARTAS_DE_FASE[m.fase];
  if (cartas) {
    m.mazo.shift(); // carta quemada
    m.comunes.push(...m.mazo.splice(0, cartas));
  }
  m.apuestaActual = 0;
  m.subidaMinima = m.apuestaMinima;
  for (const j of m.jugadores) { j.apostado = 0; j.enfrento = null; }
}

/** Deja el turno en quien corresponde después de `asiento`, cambiando de fase si la ronda acabó. */
function avanzar(m, asiento) {
  let desde = asiento;
  while (m.fase !== 'fin') {
    if (enJuego(m).length === 1) { m.fase = 'fin'; break; }
    if (!rondaTerminada(m)) {
      m.turno = desdeIzquierda(conFichas(m), desde)
        .find(j => j.enfrento === null || j.apostado < m.apuestaActual).id;
      return m;
    }
    siguienteFase(m);
    desde = m.boton;
  }
  return terminar(m);
}

function terminar(m) {
  m.turno = null;
  const { premios, resultado } = repartir(desdeIzquierda(m.jugadores, m.boton), m.comunes);
  for (const j of m.jugadores) j.fichas += premios.get(j.id);
  m.resultado = resultado;
  return m;
}

export function accionesLegales(m, id) {
  if (m.turno === null || m.turno !== id) return null;
  const j = buscar(m, id);
  const falta = m.apuestaActual - j.apostado;
  const maximo = j.apostado + j.fichas;
  const reabierta = j.enfrento === null || m.apuestaActual - j.enfrento >= m.subidaMinima;
  const puedeSubir = reabierta && maximo > m.apuestaActual && conFichas(m).length > 1;
  return {
    pasar: falta === 0,
    igualar: falta > 0 ? Math.min(falta, j.fichas) : null,
    subirMin: puedeSubir ? Math.min(m.apuestaActual + m.subidaMinima, maximo) : null,
    subirMax: puedeSubir ? maximo : null,
  };
}

function subir(m, j, hasta, legales) {
  const valida = Number.isInteger(hasta) && legales.subirMin !== null
    && hasta >= legales.subirMin && hasta <= legales.subirMax;
  if (!valida) throw new ErrorJuego('Esa subida no es válida');
  m.subidaMinima = Math.max(m.subidaMinima, hasta - m.apuestaActual);
  m.apuestaActual = hasta;
  poner(j, hasta - j.apostado);
}

export function actuar(mano, id, accion) {
  const legales = accionesLegales(mano, id);
  if (!legales) throw new ErrorJuego('No es tu turno');
  const m = structuredClone(mano);
  const j = buscar(m, id);
  switch (accion?.tipo) {
    case 'retirarse': j.retirado = true; break;
    case 'pasar':
      if (!legales.pasar) throw new ErrorJuego('No puedes pasar: hay una apuesta');
      break;
    case 'igualar':
      if (legales.igualar === null) throw new ErrorJuego('No hay nada que igualar');
      poner(j, legales.igualar);
      break;
    case 'subir': subir(m, j, accion.hasta, legales); break;
    default: throw new ErrorJuego('Acción desconocida');
  }
  j.enfrento = m.apuestaActual;
  return avanzar(m, j.asiento);
}

/** Retira a alguien aunque no sea su turno (se fue de la mesa). Lo apostado queda en el bote;
 *  si ya estaba todo dentro, su mano se juega hasta el final. */
export function abandonar(mano, id) {
  const m = structuredClone(mano);
  const j = buscar(m, id);
  if (!j || j.retirado || j.todoDentro || m.fase === 'fin') return m;
  j.retirado = true;
  const sigueIgual = m.turno !== id && enJuego(m).length > 1 && !rondaTerminada(m);
  return sigueIgual ? m : avanzar(m, j.asiento);
}
