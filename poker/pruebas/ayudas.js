import { crearMazo } from '../app/cartas.js';
import { iniciarMano } from '../app/mano.js';

export const mano = (...fichas) => iniciarMano({
  jugadores: fichas.map((f, i) => ({ id: 'ABCDEFGHI'[i], asiento: i, fichas: f })),
  boton: 0, ciegas: { chica: 5, grande: 10 }, mazo: crearMazo(),
});
export const de = (m, id) => m.jugadores.find(j => j.id === id);
/** Mazo cuyo inicio es el indicado y el resto va en orden. */
export function mazoCon(texto) {
  const primeras = texto.split(' ');
  return [...primeras, ...crearMazo().filter(c => !primeras.includes(c))];
}
