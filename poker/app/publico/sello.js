// La fórmula de la baraja verificable, la misma en el servidor y en la página. Está explicada en formula.txt.
const K = [];
const INICIAL = [];
for (let n = 2; K.length < 64; n++) { // raíces de los primeros primos, como define SHA-256
  if ([...Array(n).keys()].slice(2).some(d => n % d === 0)) continue;
  if (INICIAL.length < 8) INICIAL.push(((Math.sqrt(n) % 1) * 2 ** 32) | 0);
  K.push(((Math.cbrt(n) % 1) * 2 ** 32) | 0);
}
const girar = (x, n) => (x >>> n) | (x << (32 - n));

/** SHA-256 de un texto, en hexadecimal. Propio y síncrono: crypto.subtle es asíncrono y no existe sin HTTPS. */
export function H(texto) {
  const datos = new TextEncoder().encode(texto);
  const bloque = new Uint8Array((((datos.length + 8) >> 6) + 1) << 6);
  bloque.set(datos);
  bloque[datos.length] = 0x80;
  const vista = new DataView(bloque.buffer);
  vista.setUint32(bloque.length - 8, Math.floor(datos.length / 2 ** 29));
  vista.setUint32(bloque.length - 4, datos.length << 3);
  const h = [...INICIAL];
  const w = new Int32Array(64);
  for (let i = 0; i < bloque.length; i += 64) {
    for (let t = 0; t < 64; t++) {
      if (t < 16) { w[t] = vista.getInt32(i + t * 4); continue; }
      const a = w[t - 15], b = w[t - 2];
      w[t] = w[t - 16] + (girar(a, 7) ^ girar(a, 18) ^ (a >>> 3)) + w[t - 7] + (girar(b, 17) ^ girar(b, 19) ^ (b >>> 10));
    }
    let [a, b, c, d, e, f, g, z] = h;
    for (let t = 0; t < 64; t++) {
      const t1 = (z + (girar(e, 6) ^ girar(e, 11) ^ girar(e, 25)) + ((e & f) ^ (~e & g)) + K[t] + w[t]) | 0;
      const t2 = ((girar(a, 2) ^ girar(a, 13) ^ girar(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) | 0;
      [z, g, f, e, d, c, b, a] = [g, f, e, (d + t1) | 0, c, b, a, (t1 + t2) | 0];
    }
    [a, b, c, d, e, f, g, z].forEach((v, k) => { h[k] = (h[k] + v) | 0; });
  }
  return h.map(v => (v >>> 0).toString(16).padStart(8, '0')).join('');
}

export const esHex = x => typeof x === 'string' && /^[0-9a-f]{64}$/.test(x);
export const sellarSecreto = (mesa, mano, secreto) => H(`secreto|${mesa}|${mano}|${secreto}`);
export const sellarAporte = (mesa, mano, jugador, aporte) => H(`aporte|${mesa}|${mano}|${jugador}|${aporte}`);
export const salDe = (secreto, p) => H(`sal|${secreto}|${p}`);
export const sellarCarta = (p, carta, sal) => H(`carta|${p}|${carta}|${sal}`);
export const codigoCorto = codigo => codigo.slice(0, 8).toUpperCase();

const porJugador = (a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);

/** @param aportes [{ id, sello, aporte|null }] */
export function barajaDe({ mesa, mano, secreto, aportes }) {
  const lista = aportes.filter(a => a.aporte).sort(porJugador).map(a => `${a.id}:${a.aporte}`).join(',');
  const semilla = H(`semilla|${mesa}|${mano}|${secreto}|${lista}`);
  let contador = 0;
  const entero = n => {
    for (;;) {
      const x = parseInt(H(`azar|${semilla}|${contador++}`).slice(0, 8), 16);
      if (x < Math.floor(2 ** 32 / n) * n) return x % n;
    }
  };
  const mazo = [...'shdc'].flatMap(palo => [...'23456789TJQKA'].map(r => r + palo));
  for (let i = 51; i > 0; i--) {
    const k = entero(i + 1);
    [mazo[i], mazo[k]] = [mazo[k], mazo[i]];
  }
  return mazo;
}

export function codigoDe({ mesa, mano, selloSecreto, aportes, cartas, orden }) {
  const lista = [...aportes].sort(porJugador).map(a => `${a.id}:${a.sello}:${a.aporte ?? ''}`).join(',');
  return H(`mano|${mesa}|${mano}|${selloSecreto}|${lista}|${cartas.join(',')}|${orden.map(o => o.id).join(',')}`);
}

/** Lo público de una mano ya barajada: sellos de las 52 cartas y el código que lo resume todo. */
export function sellarBaraja({ mesa, mano, secreto, aportes, orden }) {
  const mazo = barajaDe({ mesa, mano, secreto, aportes });
  const selloSecreto = sellarSecreto(mesa, mano, secreto);
  const cartas = mazo.map((c, p) => sellarCarta(p, c, salDe(secreto, p)));
  return { mazo, selloSecreto, cartas, codigo: codigoDe({ mesa, mano, selloSecreto, aportes, cartas, orden }) };
}

/** Posición en la baraja de las cartas de cada quien y de las comunes. */
export const posicionPropia = (puesto, vuelta, n) => puesto + vuelta * n;
export const posicionComun = (i, n) => 2 * n + [1, 2, 3, 5, 7][i];

/** Comprueba una mano revelada por completo. Devuelve los problemas; vacío = todo cuadra. */
export function revisarMano({ mesa, mano, secreto, selloSecreto, aportes, codigo, orden }) {
  const problemas = [];
  const rehecha = sellarBaraja({ mesa, mano, secreto, aportes, orden });
  if (rehecha.selloSecreto !== selloSecreto) problemas.push('El número secreto no es el que se selló antes de repartir');
  for (const a of aportes) {
    if (a.aporte && sellarAporte(mesa, mano, a.id, a.aporte) !== a.sello) problemas.push('El azar de un jugador no coincide con su sello');
  }
  if (rehecha.codigo !== codigo) problemas.push('La baraja no sale de los números sellados');
  return problemas;
}
