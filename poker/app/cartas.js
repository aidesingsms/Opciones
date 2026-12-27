// Cartas como texto: rango + palo ('As' = as de picas). Palos: s picas, h corazones, d diamantes, c tréboles.
import { randomInt } from 'node:crypto';

export const RANGOS = '23456789TJQKA';
const PALOS = 'shdc';

export const crearMazo = () => [...PALOS].flatMap(p => [...RANGOS].map(r => r + p));

/** Fisher–Yates con azar criptográfico; devuelve un mazo nuevo. */
export function barajar(mazo, entero = randomInt) {
  const m = [...mazo];
  for (let i = m.length - 1; i > 0; i--) {
    const k = entero(i + 1);
    [m[i], m[k]] = [m[k], m[i]];
  }
  return m;
}
