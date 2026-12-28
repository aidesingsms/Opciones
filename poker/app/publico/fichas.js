// Fichas de la mesa. Los montos van en unidades de $0.50, así todo es entero.
// Un montón es { 10: n, 4: n, 2: n, 1: n }: cuántas fichas de $5, $2, $1 y $0.50 hay.
export const FICHAS = [10, 4, 2, 1];
const UNIDADES_POR_DOLAR = 2;
/** Cuántas chicas conviene tener a mano: con $30 da 8 de $0.50, 8 de $1, 4 de $2 y 2 de $5. */
const COMODAS = { 1: 8, 2: 8, 4: 4 };

export function dinero(n) {
  const dolares = Math.abs(n) / UNIDADES_POR_DOLAR;
  const decimales = Number.isInteger(dolares) ? 0 : 2;
  return `${n < 0 ? '-' : ''}$${dolares.toLocaleString('en-US', { minimumFractionDigits: decimales, maximumFractionDigits: decimales })}`;
}
export const aUnidades = dolares => Math.round(Number(dolares) * UNIDADES_POR_DOLAR);
export const aDolares = unidades => unidades / UNIDADES_POR_DOLAR;

const vacio = () => ({ 10: 0, 4: 0, 2: 0, 1: 0 });
export const valor = m => FICHAS.reduce((s, f) => s + f * m[f], 0);

/** Suma `n` al montón con las fichas más grandes posibles (que no pasen de `mayor`). */
export function agregar(m, n, mayor = FICHAS[0]) {
  const nuevo = { ...m };
  let falta = n;
  for (const f of FICHAS.filter(x => x <= mayor)) {
    nuevo[f] += Math.floor(falta / f);
    falta %= f;
  }
  return nuevo;
}

/** Montón cómodo para empezar: primero chicas, el resto en grandes. */
export function repartir(n) {
  const m = vacio();
  let falta = n;
  for (const f of [1, 2, 4]) {
    m[f] = Math.min(COMODAS[f], Math.floor(falta / f));
    falta -= m[f] * f;
  }
  return agregar(m, falta);
}

/** Fichas del montón que suman justo `n`, o null si no hay forma sin cambio. */
function exactas(m, n) {
  for (let a = Math.min(m[10], Math.floor(n / 10)); a >= 0; a--) {
    for (let b = Math.min(m[4], Math.floor((n - a * 10) / 4)); b >= 0; b--) {
      const falta = n - a * 10 - b * 4;
      const c = Math.min(m[2], Math.floor(falta / 2));
      if (falta - c * 2 <= m[1]) return { 10: a, 4: b, 2: c, 1: falta - c * 2 };
    }
  }
  return null;
}

/** Saca `n` del montón; si no hay justo, da cambio. `n` no puede pasar del valor del montón. */
export function quitar(m, n) {
  const puestas = exactas(m, n);
  if (!puestas) return { puestas: agregar(vacio(), n), monton: repartir(valor(m) - n) };
  return { puestas, monton: Object.fromEntries(FICHAS.map(f => [f, m[f] - puestas[f]])) };
}

/** Saca una ficha `f`; si se acabaron, cambia una más grande o junta chicas. Null si no alcanza. */
export function sacar(m, f) {
  if (m[f] > 0) return { ...m, [f]: m[f] - 1 };
  if (valor(m) < f) return null;
  const grande = FICHAS.findLast(x => x > f && m[x] > 0);
  if (!grande) return quitar(m, f).monton;
  return agregar({ ...m, [grande]: m[grande] - 1 }, grande - f, f);
}

/** Lleva el montón a valer `total`, moviendo solo la diferencia. */
export function ajustar(m, total) {
  const diferencia = total - valor(m);
  return diferencia >= 0 ? agregar(m, diferencia) : quitar(m, -diferencia).monton;
}

/** Entre manos, como en la mesa real: quien se quedó sin alguna ficha chica cambia las grandes. */
export function darCambio(m) {
  return [1, 2, 4].some(f => m[f] === 0) ? repartir(valor(m)) : m;
}

/** Fichas que hay que poner para apostar `parte` del bote; si hay algo que igualar, se cuenta después de igualarlo. */
export function apuestaDelBote(parte, bote, apostado, { igualar, subirMin, subirMax }) {
  const falta = igualar ?? 0;
  const poner = falta + Math.round((bote + falta) * parte);
  return Math.min(subirMax - apostado, Math.max(subirMin - apostado, poner));
}
