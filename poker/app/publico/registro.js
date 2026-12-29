// Lo que se ve de la baraja verificable: el panel de la mano y el registro de la noche.
import { carta, el } from './dom.js';
import { barajaDe, codigoCorto, posicionComun, posicionPropia, revisarMano } from './sello.js';

const MESAS_GUARDADAS = 10;
function leerTodo() { try { return JSON.parse(localStorage.getItem('sellos')) ?? {}; } catch { return {}; } }
/** Guarda en el teléfono el código que vio de cada mano, para compararlo después con el registro. */
export function guardarCodigo(mesa, mano, codigo) {
  const { [mesa]: deEsta = {}, ...otras } = leerTodo();
  const recientes = Object.fromEntries(Object.entries(otras).slice(-MESAS_GUARDADAS + 1));
  try { localStorage.setItem('sellos', JSON.stringify({ ...recientes, [mesa]: { ...deEsta, [mano]: codigo } })); } catch { /* modo privado */ }
}

const TITULO = { verificada: '🔒 Baraja verificada', alerta: '⚠️ La baraja no cuadra', pendiente: 'Comprobando la baraja…' };
export const resumenSello = v => (v.mano === null ? '' : `${{ verificada: '🔒', alerta: '⚠️', pendiente: '…' }[v.estado]} ${v.codigo}`);

export function panelSello(v, revisiones, alPedir) {
  const formulario = el('form', { onsubmit: e => { e.preventDefault(); alPedir(Number(new FormData(formulario).get('mano'))); } },
    el('label', {}, 'Revisar la mano número', el('input', { name: 'mano', type: 'number', inputmode: 'numeric', min: 1, max: v.mano, step: 1, required: true, value: v.mano })),
    el('button', {}, 'Pedir revisión'));
  if (v.mano === null) return [el('p', {}, 'Cuando empiece la primera mano, aquí verás si la baraja está sellada y cuadra.')];
  return [
    el('div', { class: `sello-estado ${v.estado}` }, el('strong', {}, TITULO[v.estado]), v.motivo && el('p', {}, v.motivo),
      v.estado === 'verificada' && el('p', {}, `Tu teléfono comprobó ${v.comprobadas} cartas de la mano ${v.mano}. ${v.aporte ? 'Tu azar se usó para barajar.' : 'Tu azar no entró en esta mano: se empezó sin él.'}`)),
    el('div', { class: 'grupo' }, el('p', {}, `Código de la mano ${v.mano}`), el('div', { class: 'codigo' }, v.codigo),
      el('p', {}, 'Debe ser igual en todos los teléfonos. Si dudan, compárenlo por WhatsApp.')),
    el('div', { class: 'grupo' }, formulario,
      el('p', {}, 'Al terminar la noche se verán TODAS las cartas de esa mano, también las que nadie mostró. Todos sabrán quién lo pidió.'),
      revisiones.length > 0 && el('p', {}, `Pedidas: ${revisiones.map(r => `mano ${r.mano} (${r.pidio})`).join(', ')}`)),
  ];
}

function manoRevisada(mesa, m, problemas) {
  const mazo = barajaDe({ mesa, ...m });
  const n = m.orden.length;
  const fila = (nombre, cartas) => el('div', { class: 'fila-cartas' }, el('span', {}, nombre), el('div', {}, cartas.map(carta)));
  return el('div', { class: 'revisada' }, el('h2', {}, `Mano ${m.mano} · ${codigoCorto(m.codigo)}`),
    el('p', { class: problemas.length ? 'pierde' : 'gana' }, problemas.length ? `⚠️ ${problemas.join('. ')}` : '🔒 La baraja se rehízo y cuadra'),
    m.orden.map((o, puesto) => fila(o.nombre, [0, 1].map(v => mazo[posicionPropia(puesto, v, n)]))),
    fila('Mesa', [0, 1, 2, 3, 4].map(i => mazo[posicionComun(i, n)])));
}

/** Rehace las manos reveladas y compara todos los códigos con los que guardó este teléfono. */
export function contenidoRegistro(registro) {
  const guardados = leerTodo()[registro.mesa] ?? {};
  const distintos = registro.manos.filter(m => guardados[m.mano] && guardados[m.mano] !== m.codigo);
  const comparadas = registro.manos.filter(m => guardados[m.mano]).length;
  const reveladas = registro.manos.filter(m => m.secreto);
  const problemasDe = m => [...revisarMano({ mesa: registro.mesa, ...m }), ...(distintos.includes(m) ? ['El código no es el que vio este teléfono al jugarla'] : [])];
  return [
    el('p', { class: distintos.length ? 'pierde' : '' }, distintos.length
      ? `⚠️ El código cambió en ${distintos.length === 1 ? 'la mano' : 'las manos'} ${distintos.map(m => m.mano).join(', ')}`
      : comparadas ? `Los códigos de ${comparadas} de ${registro.manos.length} manos son los mismos que vio este teléfono.` : 'Este teléfono no guardó códigos de esa noche.'),
    reveladas.length === 0 ? el('p', {}, 'Nadie pidió revisar una mano esa noche, así que no hay cartas que mostrar.') : reveladas.map(m => manoRevisada(registro.mesa, m, problemasDe(m))),
    el('div', { class: 'grupo' }, el('h2', {}, 'Comprobarlo por fuera'),
      el('p', {}, 'Para quien no quiera fiarse de esta página: con estos archivos se comprueba en cualquier computadora.'),
      el('a', { class: 'enlace', href: `/api/noche/${registro.mesa}`, download: 'registro-poker.json' }, 'Descargar el registro'),
      el('a', { class: 'enlace', href: '/verificar.py', download: 'verificar.py' }, 'Descargar el verificador (Python)'),
      el('a', { class: 'enlace', href: '/formula.txt', target: '_blank', rel: 'noopener' }, 'Ver la fórmula')),
  ];
}
