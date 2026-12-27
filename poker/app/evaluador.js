// Mejor mano de 5 entre 5 y 7 cartas.
import { RANGOS } from './cartas.js';

const NOMBRES = ['Carta alta', 'Pareja', 'Doble pareja', 'Trío', 'Escalera', 'Color', 'Full', 'Póker', 'Escalera de color'];
const CATEGORIA = { 11111: 0, 2111: 1, 221: 2, 311: 3, 32: 6, 41: 7 };

function cartaAltaEscalera(rangos) {
  if (new Set(rangos).size !== 5) return 0;
  if (rangos[0] - rangos[4] === 4) return rangos[0];
  return rangos.join() === '14,5,4,3,2' ? 5 : 0;
}

function evaluarCinco(cartas) {
  const rangos = cartas.map(c => RANGOS.indexOf(c[0]) + 2).sort((a, b) => b - a);
  const color = cartas.every(c => c[1] === cartas[0][1]);
  const alta = cartaAltaEscalera(rangos);
  if (alta) return [color ? 8 : 4, alta];
  if (color) return [5, ...rangos];
  const cuenta = new Map();
  for (const r of rangos) cuenta.set(r, (cuenta.get(r) ?? 0) + 1);
  const grupos = [...cuenta].sort((a, b) => b[1] - a[1] || b[0] - a[0]);
  return [CATEGORIA[grupos.map(g => g[1]).join('')], ...grupos.map(g => g[0])];
}

function compararValores(a, b) {
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    const d = (a[i] ?? 0) - (b[i] ?? 0);
    if (d) return d;
  }
  return 0;
}

function* combinacionesDeCinco(cartas, desde = 0, elegidas = []) {
  if (elegidas.length === 5) { yield elegidas; return; }
  for (let i = desde; i < cartas.length; i++) yield* combinacionesDeCinco(cartas, i + 1, [...elegidas, cartas[i]]);
}

export function evaluar(cartas) {
  let valor = null;
  for (const cinco of combinacionesDeCinco(cartas)) {
    const v = evaluarCinco(cinco);
    if (!valor || compararValores(v, valor) > 0) valor = v;
  }
  return { valor, nombre: NOMBRES[valor[0]] };
}

/** Positivo si gana `a`, 0 si empatan. */
export const comparar = (a, b) => compararValores(a.valor, b.valor);
