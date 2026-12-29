// Cómo poner la app en la pantalla de inicio. Se ve sin entrar: es el enlace que se comparte.
import { el } from './dom.js';

let oferta = null; // Chrome avisa cuando se puede instalar con un botón
let alOfrecer = () => {};
addEventListener('beforeinstallprompt', e => {
  e.preventDefault();
  oferta = e;
  alOfrecer();
});

export const yaInstalada = () => navigator.standalone === true || matchMedia('(display-mode: standalone)').matches;
const esApple = () => /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
const esAndroid = () => /Android/.test(navigator.userAgent);

function pasos() {
  if (esApple()) {
    return ['Abre esta página en Safari.', 'Toca el botón Compartir (un cuadrado con una flecha hacia arriba). Si no lo ves, toca los tres puntos.',
      'Baja y toca “Agregar a inicio” (Add to Home Screen).', 'Toca “Agregar”. El ícono de Poker queda con tus otras apps.'];
  }
  if (esAndroid()) {
    return ['Abre esta página en Chrome.', 'Toca los tres puntos de arriba a la derecha.', 'Toca “Instalar app” o “Agregar a la pantalla principal” (Install app).', 'Confirma. El ícono de Poker queda con tus otras apps.'];
  }
  return ['Abre esta página en Chrome o Edge.', 'Toca el ícono de instalar, al final de la barra de direcciones.', 'Confirma con “Instalar”.'];
}

export function contenidoInstalar({ alAbrir, alCompartir }) {
  const abrir = el('button', { type: 'button', onclick: alAbrir }, 'Abrir la app');
  const cabeza = el('div', { class: 'instalar-cabeza' }, el('img', { src: '/icono-192.png', width: 88, height: 88, alt: '' }), el('h1', {}, 'Poker entre amigos'));
  if (yaInstalada()) return [cabeza, el('p', {}, 'Ya la tienes instalada.'), abrir];
  const lugar = el('div', { class: 'grupo' });
  alOfrecer = () => lugar.replaceChildren(el('button', { type: 'button', class: 'principal', onclick: async () => {
    const actual = oferta;
    oferta = null; // Chrome solo deja usar cada oferta una vez
    lugar.replaceChildren();
    await actual?.prompt();
  } }, 'Instalar ahora'));
  if (oferta) alOfrecer();
  return [cabeza, el('p', {}, 'Ponla en la pantalla de inicio de tu teléfono. No ocupa casi espacio y se actualiza sola.'), lugar,
    el('ol', { class: 'pasos' }, pasos().map(p => el('li', {}, p))),
    el('p', {}, 'Al abrirla la primera vez, entra con tu mismo nombre y PIN.'),
    el('button', { type: 'button', onclick: alCompartir }, 'Compartir este enlace'), abrir];
}
