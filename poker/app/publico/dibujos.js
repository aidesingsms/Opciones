// Dibujos de la mesa en SVG: 12 avatares y el dealer. Sin imágenes externas.
const SVG = 'http://www.w3.org/2000/svg';

function svg(caja, clase, formas) {
  const nodo = document.createElementNS(SVG, 'svg');
  nodo.setAttribute('viewBox', caja);
  nodo.setAttribute('class', clase);
  nodo.setAttribute('aria-hidden', 'true');
  for (const [etiqueta, atributos] of formas.filter(Boolean)) {
    const f = document.createElementNS(SVG, etiqueta);
    for (const [k, v] of Object.entries(atributos)) f.setAttribute(k, v);
    nodo.append(f);
  }
  return nodo;
}
const trazo = (d, fill, extra = {}) => ['path', { d, fill, ...extra }];
const linea = (d, stroke, ancho = 1.6) => ['path', { d, fill: 'none', stroke, 'stroke-width': ancho, 'stroke-linecap': 'round' }];
const circulo = (cx, cy, r, fill) => ['circle', { cx, cy, r, fill }];
const elipse = (cx, cy, rx, ry, fill) => ['ellipse', { cx, cy, rx, ry, fill }];

// Cada peinado: lo que va detrás de la cabeza y lo que va delante.
const PEINADOS = {
  corto: { delante: c => [trazo('M19 23C18 9 27 6 33 7C42 6 47 12 45 23C43 17 40 15 32 15C25 15 21 17 19 23Z', c)] },
  raya: { delante: c => [trazo('M19 24C17 10 25 6 32 6C41 5 47 12 45 24C43 18 41 15 36 13C32 17 25 18 19 24Z', c)] },
  largo: { detras: c => [trazo('M17 22C16 6 48 6 47 22L49 47C44 50 20 50 15 47Z', c)], delante: c => [trazo('M20 23C20 11 27 9 32 9C38 9 44 11 44 23C41 17 36 14 31 13C27 17 23 18 20 23Z', c)] },
  rizos: { detras: c => [circulo(18, 19, 8, c), circulo(46, 19, 8, c), circulo(17, 29, 7, c), circulo(47, 29, 7, c)], delante: c => [circulo(24, 11, 7, c), circulo(33, 9, 8, c), circulo(41, 12, 7, c)] },
  mono: { detras: c => [circulo(32, 5, 6.5, c)], delante: c => [trazo('M19 23C18 9 27 7 32 7C38 7 46 9 45 23C42 16 38 14 32 14C26 14 22 16 19 23Z', c)] },
  calvo: { delante: () => [] },
  punk: { delante: c => [trazo('M27 13L25 3L30 8L32 1L35 8L40 3L37 13C34 11 30 11 27 13Z', c)] },
};
const BARBA = c => trazo('M20 27C20 40 26 43 32 43C38 43 44 40 44 27C42 32 38 32 32 31C26 32 22 32 20 27ZM28 35C30 37 34 37 36 35C34 34 30 34 28 35Z', c, { 'fill-rule': 'evenodd' });
const EXTRAS = {
  gafas: () => [['rect', { x: 22, y: 21, width: 9, height: 6.5, rx: 2.5, fill: '#15181c' }], ['rect', { x: 33, y: 21, width: 9, height: 6.5, rx: 2.5, fill: '#15181c' }], linea('M31 23H33', '#15181c')],
  lentes: () => [['rect', { x: 22, y: 20.5, width: 9, height: 7.5, rx: 3.5, fill: '#ffffff40', stroke: '#2b2b2b', 'stroke-width': 1.3 }], ['rect', { x: 33, y: 20.5, width: 9, height: 7.5, rx: 3.5, fill: '#ffffff40', stroke: '#2b2b2b', 'stroke-width': 1.3 }], linea('M31 23.5H33', '#2b2b2b', 1.3)],
  gorra: c => [trazo('M18 19C17 5 47 5 46 19Z', c), trazo('M18 18C28 15 44 16 54 21C44 21 28 20 18 21Z', c), linea('M32 7V17', '#0003', 1)],
  sombrero: c => [elipse(32, 17, 23, 4, c), trazo('M21 16C22 3 28 6 32 6C36 6 42 3 43 16Z', c), trazo('M21.5 13H42.5V16.5H21.5Z', '#0006')],
  audifonos: c => [linea('M18 25C17 5 47 5 46 25', c, 3), ['rect', { x: 14.5, y: 21, width: 6, height: 10, rx: 3, fill: c }], ['rect', { x: 43.5, y: 21, width: 6, height: 10, rx: 3, fill: c }]],
};
// piel, pelo, ropa, peinado, extra (con color) y barba
const GENTE = [
  ['#e8b48c', '#2a1d15', '#b8433a', 'corto', 'gafas'], ['#f3cda9', '#7a3f1d', '#3b6fb5', 'largo'], ['#8d5a3a', '#17120f', '#e0a52f', 'corto', null, null, true],
  ['#c98d62', '#21160f', '#5a4a8c', 'rizos'], ['#f1c6a0', '#c9973c', '#2c7a5b', 'raya', 'lentes'], ['#a86f48', '#1b130e', '#c25a86', 'mono'],
  ['#e3ab82', '#3a261a', '#39424d', 'corto', 'gorra', '#c2362b'], ['#f0c39c', '#8f8f8f', '#7b2f34', 'calvo', 'sombrero', '#3a2a1c', true], ['#6e432a', '#120d0a', '#2b9aa0', 'rizos', 'lentes'],
  ['#edbd95', '#b5402a', '#40518f', 'largo', 'audifonos', '#23272e'], ['#d49a6f', '#2a1d15', '#1f1f24', 'punk', 'gafas'], ['#b87b52', '#5b5b5b', '#8a6a2c', 'calvo', null, null, true],
];
export const AVATARES = GENTE.length;

/** Quien no eligió recibe siempre el mismo, según su cuenta. */
export function avatarDe({ id, avatar }) {
  if (Number.isInteger(avatar) && avatar >= 0 && avatar < AVATARES) return avatar;
  return [...id].reduce((s, c) => (s * 31 + c.codePointAt(0)) % 9973, 7) % AVATARES;
}

export function dibujarAvatar(n) {
  const [piel, pelo, ropa, peinado, extra, colorExtra, barba] = GENTE[n];
  const { detras, delante } = PEINADOS[peinado];
  return svg('0 0 64 64', 'avatar', [
    ...(detras?.(pelo) ?? []),
    trazo('M3 64C3 49 18 44 32 44C46 44 61 49 61 64Z', ropa), trazo('M24 44C26 52 38 52 40 44L37 41H27Z', '#00000026'),
    trazo('M27 34H37V45C35 49 29 49 27 45Z', piel), trazo('M27 38C30 42 34 42 37 38V41C34 44 30 44 27 41Z', '#0000002e'),
    elipse(19.5, 25.5, 2.6, 3.8, piel), elipse(44.5, 25.5, 2.6, 3.8, piel), elipse(32, 24, 12.5, 15, piel),
    barba && BARBA(pelo),
    circulo(27, 24.5, 1.7, '#1a1512'), circulo(37, 24.5, 1.7, '#1a1512'),
    linea('M24 20.2C25.5 19 28 19 29.5 20', pelo), linea('M34.5 20C36 19 38.5 19 40 20.2', pelo),
    linea('M32 26V29.5H30.8', '#0000003a', 1.2), linea('M27.5 33.5C30 36 34 36 36.5 33.5', '#7a2f28', 1.7),
    ...delante(pelo), ...(extra ? EXTRAS[extra](colorExtra) : []),
  ]);
}

/** Dealer con chaleco, corbatín y visera; los brazos se mueven al repartir. */
export function dibujarDealer() {
  const piel = '#dba67c';
  const nodo = svg('0 0 100 84', 'dealer', [
    trazo('M16 84C14 58 30 50 50 50C70 50 86 58 84 84Z', '#f4f1e8'), trazo('M29 84L33 53L46 51L50 66L54 51L67 53L71 84Z', '#1c2026'),
    trazo('M46 51L50 68L54 51Z', '#f4f1e8'), circulo(50, 73, 1.4, '#e2b95c'), circulo(50, 79, 1.4, '#e2b95c'),
    trazo('M44 42H56V52C53 56 47 56 44 52Z', piel), trazo('M44 46C48 50 52 50 56 46V49C52 53 48 53 44 49Z', '#0000002e'),
    elipse(35.5, 30, 2.8, 4, piel), elipse(64.5, 30, 2.8, 4, piel), elipse(50, 29, 14.5, 17, piel),
    circulo(44, 30, 1.8, '#1a1512'), circulo(56, 30, 1.8, '#1a1512'), linea('M50 31V35H48.6', '#0000003a', 1.3), linea('M44.5 39C47 41.5 53 41.5 55.5 39', '#7a2f28', 1.8),
    trazo('M36 26C34 8 66 8 64 26C60 19 56 17 50 17C44 17 40 19 36 26Z', '#231913'),
    trazo('M34 22C40 17 60 17 66 22L70 27C58 23 42 23 30 27Z', '#1f8a5b', { opacity: '.88' }), linea('M34 21.5C42 17 58 17 66 21.5', '#12573a', 2.4),
    trazo('M50 56L40 51V61ZM50 56L60 51V61Z', '#b3261e'), circulo(50, 56, 2.2, '#8b1b15'),
    trazo('M16 84C15 72 20 62 27 59L33 70L30 84Z', '#e4dfd0', { class: 'brazo izquierdo' }), trazo('M84 84C85 72 80 62 73 59L67 70L70 84Z', '#e4dfd0', { class: 'brazo derecho' }),
  ]);
  return nodo;
}
