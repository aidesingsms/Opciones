// Ayuda para crear elementos. El texto entra siempre como texto, nunca como HTML.
/** Crea un elemento: el('p', { class: 'x', onclick }, 'texto', hijo…) */
export function el(etiqueta, props = {}, ...hijos) {
  const nodo = document.createElement(etiqueta);
  for (const [k, v] of Object.entries(props)) {
    if (v === false || v === null || v === undefined) continue;
    if (k.startsWith('on')) nodo.addEventListener(k.slice(2), v);
    else nodo.setAttribute(k, v === true ? '' : v);
  }
  nodo.append(...hijos.flat().filter(h => h !== null && h !== undefined && h !== false));
  return nodo;
}

const PALOS = { s: '♠\uFE0E', h: '♥\uFE0E', d: '♦\uFE0E', c: '♣\uFE0E' };
export function carta(c) {
  const rango = c[0] === 'T' ? '10' : c[0];
  return el('span', { class: `carta ${c[1]}${c[0] === 'T' ? ' diez' : ''}`, 'data-carta': c }, rango + PALOS[c[1]]);
}
