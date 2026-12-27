// Página del poker. Todo texto de usuarios entra como texto, nunca como HTML.
import { crearVozCliente } from './voz.js';

const PALOS = { s: '♠︎', h: '♥︎', d: '♦︎', c: '♣︎' };
const REACCIONES = ['👍', '😂', '😮', '😡', '🔥', '👏', '💸', '🃏'];
const CONFIG_INICIAL = { fichas: 1000, chica: 5, grande: 10, recompras: true };
const CONFIRMAR_MS = 4000;
const DOBLE_TOQUE_MS = 600;
const DOBLE_TOQUE_PX = 60;
const SILENCIO_MS = 25_000; // el servidor late cada 10 s
// Lugares alrededor de la mesa (% x, % y), en el sentido del reloj desde mi izquierda.
const LUGARES = [[12, 83], [12, 57], [12, 31], [32, 9], [68, 9], [88, 31], [88, 57], [88, 83]];
const ARRIBA = [50, 9];
const REPARTO = { 1: [ARRIBA], 2: [2, 5], 3: [2, ARRIBA, 5], 4: [1, 3, 4, 6], 5: [1, 2, ARRIBA, 5, 6], 6: [1, 2, 3, 4, 5, 6],
  7: [0, 1, 2, ARRIBA, 5, 6, 7], 8: [0, 1, 2, 3, 4, 5, 6, 7] };

const pantalla = document.getElementById('pantalla');
const aviso = document.getElementById('aviso');
const numero = n => n.toLocaleString('es-US');

/** Crea un elemento: el('p', { class: 'x', onclick }, 'texto', hijo…) */
function el(etiqueta, props = {}, ...hijos) {
  const nodo = document.createElement(etiqueta);
  for (const [k, v] of Object.entries(props)) {
    if (v === false || v === null || v === undefined) continue;
    if (k.startsWith('on')) nodo.addEventListener(k.slice(2), v);
    else nodo.setAttribute(k, v === true ? '' : v);
  }
  nodo.append(...hijos.flat().filter(h => h !== null && h !== undefined && h !== false));
  return nodo;
}

// Doble toque: el botón puede cambiar bajo el dedo, así que el segundo toque en el mismo punto no cuenta.
let ultimoToque = { x: -1e4, y: -1e4, cuando: -1e4 };
addEventListener('click', e => {
  if (!e.target.closest?.('button')) return;
  const cerca = Math.hypot(e.clientX - ultimoToque.x, e.clientY - ultimoToque.y) < DOBLE_TOQUE_PX;
  if (cerca && e.timeStamp - ultimoToque.cuando < DOBLE_TOQUE_MS) {
    e.preventDefault();
    e.stopImmediatePropagation();
    return;
  }
  ultimoToque = { x: e.clientX, y: e.clientY, cuando: e.timeStamp };
}, true);

let relojAviso;
function avisar(texto) {
  aviso.textContent = texto;
  aviso.hidden = false;
  clearTimeout(relojAviso);
  relojAviso = setTimeout(() => { aviso.hidden = true; }, 3500);
}

async function pedir(ruta, cuerpo) {
  let r;
  try {
    r = await fetch(ruta, cuerpo && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) });
  } catch { throw Object.assign(new Error('Sin conexión. Intenta otra vez'), { estado: 0 }); }
  const datos = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(datos.error ?? 'Algo falló'), { estado: r.status });
  return datos;
}
/** Ejecuta algo que puede fallar y muestra el motivo. */
async function intentar(fn) {
  try { return await fn(); } catch (error) { avisar(error.message); return null; }
}
/** Botón que pide un segundo toque antes de actuar. */
function botonSeguro(texto, alConfirmar, props = {}) {
  let listo = false;
  const b = el('button', { type: 'button', ...props, onclick: () => {
    if (listo) { alConfirmar(); return; }
    listo = true;
    b.textContent = `¿Seguro? ${texto}`;
    setTimeout(() => { listo = false; b.textContent = texto; }, CONFIRMAR_MS);
  } }, texto);
  return b;
}

// ---------- pantallas sencillas ----------
function pantallaEntrar() {
  const formulario = el('form', { onsubmit: async e => {
    e.preventDefault();
    const d = new FormData(formulario);
    if (await intentar(() => pedir('/api/entrar', { nombre: d.get('nombre'), pin: d.get('pin') }))) iniciar();
  } },
  el('label', {}, 'Nombre', el('input', { name: 'nombre', required: true, minlength: 2, maxlength: 20, autocomplete: 'username' })),
  el('label', {}, 'PIN de 6 números', el('input', { name: 'pin', type: 'password', inputmode: 'numeric', pattern: '[0-9]{6}',
    title: '6 números', maxlength: 6, required: true, autocomplete: 'current-password' })),
  el('button', { class: 'principal' }, 'Entrar'));
  pantalla.replaceChildren(el('div', { class: 'hoja' },
    el('div', { class: 'grupo' }, el('h1', {}, 'Poker entre amigos'),
      el('p', {}, '¿Primera vez? Elige un nombre y un PIN: con ellos vuelves a tu asiento desde cualquier teléfono.')), formulario));
}

function tablaResultado(filas) {
  return el('table', {}, el('thead', {}, el('tr', {}, ...['Jugador', 'Recibió', 'Terminó', 'Neto'].map(t => el('th', { scope: 'col' }, t)))),
    el('tbody', {}, filas.map(f => el('tr', {}, el('td', {}, f.nombre), el('td', {}, numero(f.comprado)), el('td', {}, numero(f.final)),
      el('td', { class: f.neto > 0 ? 'gana' : f.neto < 0 ? 'pierde' : '' }, (f.neto > 0 ? '+' : '') + numero(f.neto))))));
}

function formularioConfig(config, textoBoton, alEnviar) {
  const campo = (nombre, texto, min) => el('label', {}, texto,
    el('input', { name: nombre, type: 'number', inputmode: 'numeric', min, step: 1, required: true, value: config[nombre] }));
  const formulario = el('form', { onsubmit: e => {
    e.preventDefault();
    const d = new FormData(formulario);
    alEnviar({ fichas: Number(d.get('fichas')), chica: Number(d.get('chica')), grande: Number(d.get('grande')), recompras: d.has('recompras') });
  } },
  campo('fichas', 'Fichas para cada uno', 2),
  el('div', { class: 'pareja' }, campo('chica', 'Ciega chica', 1), campo('grande', 'Ciega grande', 1)),
  el('label', { class: 'casilla' }, el('input', { name: 'recompras', type: 'checkbox', checked: config.recompras }), 'Permitir recompras'),
  el('button', { class: 'principal' }, textoBoton));
  return formulario;
}

async function pantallaInicio(yo) {
  const noches = await intentar(() => pedir('/api/noches')) ?? [];
  const fecha = f => new Date(f).toLocaleDateString('es-US', { weekday: 'long', day: 'numeric', month: 'long' });
  let principal = el('p', {}, 'Para jugar, abre el enlace que te mande el anfitrión.');
  if (yo.mesa) principal = el('button', { class: 'principal', onclick: () => ir(`/m/${yo.mesa}`) }, 'Volver a la mesa');
  else if (yo.esAnfitrion) {
    principal = el('div', { class: 'grupo' }, el('h2', {}, 'Mesa nueva'), formularioConfig(CONFIG_INICIAL, 'Crear mesa', async config => {
      if (yo.voz) voz.prepararMicrofono();
      const mesa = await intentar(() => pedir('/api/mesa', config));
      if (mesa) ir(`/m/${mesa.id}`);
    }));
  }
  pantalla.replaceChildren(el('div', { class: 'hoja' }, el('h1', {}, `Hola, ${yo.nombre}`), principal,
    noches.length > 0 && el('div', { class: 'grupo' }, el('h2', {}, 'Noches anteriores'),
      noches.map(n => el('div', { class: 'noche' }, el('p', {}, fecha(n.fecha)), tablaResultado(n.tabla))))));
}

function pantallaAviso(titulo, texto, ...botones) {
  pantalla.replaceChildren(el('div', { class: 'hoja' }, el('h1', {}, titulo), texto && el('p', {}, texto), ...botones));
}

// ---------- la mesa ----------
let vista = null;          // último estado recibido
let vence = 0;             // cuándo se acaba el turno, en el reloj de este teléfono
let claveAcciones = '';    // evita redibujar los botones (y perder lo escrito) si no cambió mi turno
let nodos = null;
let eventos = null;
let ultimoDato = 0;        // para notar una conexión muerta que no avisa

// Recuerda en qué mesa me silencié; si el navegador no deja guardar, solo se pierde al recargar.
const memoriaVoz = {
  leer() { try { return localStorage.getItem('silencio') === mesaId(); } catch { return false; } },
  guardar(silencio) { try { localStorage.setItem('silencio', silencio ? mesaId() : ''); } catch { /* modo privado */ } },
};
const voz = crearVozCliente({ pedirPase: () => orden('voz'), alCambiar: () => dibujarVoz(), memoria: memoriaVoz });
const BOTON_VOZ = {
  conectando: ['🎙️ …', 'Conectando la voz'], abierta: ['🎙️', 'Silenciar mi micrófono'], silenciada: ['🔇', 'Activar mi micrófono'],
  'solo-escucha': ['🔇', 'Usar mi micrófono'], 'sin-sonido': ['Tocar para oír', 'Tocar para oír'],
  'otra-pestana': ['Unirme a la voz', 'Unirme a la voz'], fallo: ['Unirme a la voz', 'Unirme a la voz'],
};

const mesaId = () => /^\/m\/([\w-]+)$/.exec(location.pathname)?.[1];
const orden = (nombre, cuerpo = {}) => pedir(`/api/mesa/${mesaId()}/${nombre}`, cuerpo);
const mandar = (nombre, cuerpo) => intentar(() => orden(nombre, cuerpo));
const apodo = id => vista.jugadores.find(j => j.id === id)?.nombre ?? 'Alguien que se fue';

function carta(c) {
  const rango = c[0] === 'T' ? '10' : c[0];
  return el('span', { class: `carta ${c[1]}${c[0] === 'T' ? ' diez' : ''}`, 'data-carta': c }, rango + PALOS[c[1]]);
}
const cartaTapada = () => el('span', { class: 'carta tapada', 'aria-label': 'Carta tapada' });
const burbuja = id => vista.reacciones.filter(r => r.id === id).map(r => el('span', { class: 'reaccion', 'data-vence': performance.now() + 4000 }, r.emoji));
const fichaBoton = j => j.esBoton && vista.iniciada && el('span', { class: 'boton', title: 'Botón' }, 'D');

function detalle(j) {
  if (j.estado === 'fuera') return 'Se fue';
  if (j.estado === 'ausente') return 'Ausente';
  if (j.enMano && j.retirado) return 'Se retiró';
  if (j.todoDentro) return j.apostado ? `Todo: ${numero(j.apostado)}` : 'Todo dentro';
  if (j.apostado) return `Apostó ${numero(j.apostado)}`;
  return '';
}

/** Botón de la llamada y brillo de quien habla, sin redibujar la mesa. */
function dibujarVoz() {
  if (!nodos) return;
  const [texto, etiqueta] = BOTON_VOZ[voz.estado] ?? ['', ''];
  nodos.voz.hidden = voz.estado === 'fuera';
  nodos.voz.dataset.estado = voz.estado;
  nodos.voz.textContent = voz.estado === 'sin-sonido' ? `${texto} ${voz.microfonoAbierto() ? '🎙️' : '🔇'}` : texto;
  nodos.voz.classList.toggle('ancho', texto.length > 5);
  nodos.voz.setAttribute('aria-label', etiqueta);
  nodos.voz.disabled = voz.estado === 'conectando';
  for (const n of nodos.pano.querySelectorAll('.asiento')) n.classList.toggle('hablando', voz.hablando.has(n.dataset.id));
  nodos.yo.classList.toggle('hablando', Boolean(vista) && voz.hablando.has(vista.miId));
}
async function tocarVoz() {
  if (!['abierta', 'silenciada', 'solo-escucha'].includes(voz.estado)) { voz.reintentar(); return; }
  if (!await voz.alternarMicrofono()) avisar('Permite el micrófono para esta página en los ajustes del navegador');
}

function asiento(j, [x, y]) {
  const apagado = j.estado === 'ausente' || (j.enMano && j.retirado);
  const cartas = j.enMano && !j.retirado ? j.cartas?.map(carta) ?? [cartaTapada(), cartaTapada()] : [];
  const nodo = el('div', { 'data-id': j.id, class: `asiento${vista.mano?.turno === j.id ? ' turno' : ''}${apagado ? ' apagado' : ''}` },
    fichaBoton(j), el('div', { class: 'cartas' }, cartas), el('div', { class: 'nombre' }, j.nombre),
    el('div', { class: 'fichas' }, numero(j.fichas)), el('div', { class: 'detalle' }, detalle(j)), burbuja(j.id));
  nodo.style.left = `${x}%`;
  nodo.style.top = `${y}%`;
  return nodo;
}

function dibujarPano() {
  const yo = vista.jugadores.find(j => j.id === vista.miId);
  const miAsiento = yo?.asiento ?? -1;
  const otros = vista.jugadores.filter(j => j !== yo);
  const enOrden = [...otros.filter(j => j.asiento > miAsiento), ...otros.filter(j => j.asiento < miAsiento)].slice(0, 8);
  const lugares = (REPARTO[enOrden.length] ?? []).map(l => (Array.isArray(l) ? l : LUGARES[l]));
  const comunes = vista.mano?.comunes ?? [];
  nodos.pano.replaceChildren(...enOrden.map((j, i) => asiento(j, lugares[i])),
    el('div', { class: 'centro' },
      el('div', { id: 'comunes' }, comunes.map(carta), Array.from({ length: 5 - comunes.length }, () => el('span', { class: 'carta vacia' }))),
      el('div', { class: 'bote' }, vista.mano ? `Bote ${numero(vista.mano.bote)}` : '')));
  return yo;
}

function dibujarYo(yo) {
  nodos.yo.hidden = !yo;
  if (!yo) return;
  nodos.yo.replaceChildren(
    el('div', { id: 'mis-cartas', class: yo.retirado ? 'apagado' : '' }, yo.cartas?.map(carta) ?? []),
    el('div', { class: 'datos' }, el('div', { class: 'nombre' }, yo.nombre, fichaBoton(yo)),
      el('div', { class: 'fichas' }, numero(yo.fichas)), el('p', {}, detalle(yo))),
    nodos.reloj, ...burbuja(yo.id));
}

function textoResultado({ botes }) {
  return botes.map(({ monto, ganadores, nombre }) => {
    const quienes = ganadores.map(id => (id === vista.miId ? 'Tú' : apodo(id)));
    const verbo = ganadores.length > 1 ? 'se reparten' : ganadores[0] === vista.miId ? 'ganas' : 'gana';
    return `${quienes.join(' y ')} ${verbo} ${numero(monto)}${nombre ? ` con ${nombre}` : ''}`;
  }).join(' · ');
}

function dibujarMensaje() {
  const { mano } = vista;
  const termino = mano?.fase === 'fin';
  nodos.mensaje.classList.toggle('resultado', Boolean(termino) && !vista.pausada);
  let texto;
  if (vista.pausada) texto = vista.soyAnfitrion ? 'Mesa en pausa. Reanuda desde el menú' : 'Mesa en pausa';
  else if (termino) texto = textoResultado(mano.resultado);
  else if (mano) texto = mano.turno === vista.miId ? 'Es tu turno' : `Turno de ${apodo(mano.turno)}`;
  else if (vista.iniciada) texto = 'Esperando la próxima mano';
  else texto = vista.soyAnfitrion ? 'Invita a tus amigos y empieza cuando estén' : 'Esperando a que el anfitrión empiece';
  nodos.mensaje.textContent = texto;
}

function dibujarAcciones(yo) {
  const enMano = vista.mano && vista.mano.fase !== 'fin';
  const puedeRecomprar = yo && vista.config.recompras && yo.fichas < vista.config.fichas && !(enMano && yo.enMano);
  const clave = JSON.stringify([vista.legales && vista.turnoId, vista.legales, vista.yo, vista.iniciada, vista.jugadores.length, puedeRecomprar, yo?.fichas]);
  if (clave === claveAcciones) return;
  claveAcciones = clave;
  const boton = (texto, alTocar, clase = '') => el('button', { type: 'button', class: clase, onclick: alTocar }, texto);
  if (vista.legales) { dibujarJugada(vista.legales, yo, vista.turnoId); return; }
  const botones = [];
  if (vista.yo === 'sin asiento') botones.push(boton('Sentarme', () => mandar('pedirAsiento'), 'principal'));
  if (vista.yo === 'ausente') botones.push(boton('Ya volví', () => mandar('volver'), 'principal'));
  if (vista.soyAnfitrion && !vista.iniciada) {
    botones.push(boton('Invitar', invitar));
    const b = boton('Empezar', () => mandar('empezar'), 'principal');
    b.disabled = vista.jugadores.length < 2;
    botones.push(b);
  }
  if (puedeRecomprar) {
    botones.push(boton(`Recomprar hasta ${numero(vista.config.fichas)}`, () => mandar('recomprar'), yo.fichas === 0 ? 'principal' : ''));
  }
  nodos.acciones.replaceChildren(el('div', { class: 'botones' }, botones));
}

function dibujarJugada(legales, yo, turnoId) {
  const jugar = async accion => {
    for (const b of nodos.acciones.querySelectorAll('button, input')) b.disabled = true;
    try { await orden('actuar', { turnoId, accion }); } catch (error) {
      avisar(error.message);
      claveAcciones = '';
      if (vista?.turnoId === turnoId) dibujarAcciones(yo); // sigue siendo mi turno: puedo reintentar
    }
  };
  const boton = (tipo, texto, alTocar, clase = '') => el('button', { type: 'button', 'data-tipo': tipo, class: clase, onclick: alTocar }, texto);
  const panel = legales.subirMin === null ? null : panelSubir(legales, yo, jugar);
  const fila = el('div', { class: 'botones' },
    boton('retirarse', 'Retirarme', () => jugar({ tipo: 'retirarse' }), 'peligro'),
    legales.pasar ? boton('pasar', 'Pasar', () => jugar({ tipo: 'pasar' }))
      : boton('igualar', `Igualar ${numero(legales.igualar)}`, () => jugar({ tipo: 'igualar' })),
    panel && boton('abrir-subir', legales.pasar ? 'Apostar' : 'Subir', e => { panel.hidden = false; e.currentTarget.replaceWith(panel.confirmar); }, 'principal'));
  nodos.acciones.replaceChildren(...[panel, fila].filter(Boolean));
}

function panelSubir({ subirMin, subirMax, igualar, pasar }, yo, jugar) {
  const falta = igualar ?? 0;
  const apuesta = yo.apostado + falta;
  const bote = vista.mano.bote + falta;
  const limitar = n => Math.min(subirMax, Math.max(subirMin, Math.round(n)));
  const verbo = pasar && apuesta === 0 ? 'Apostar' : 'Subir a';
  const barra = el('input', { type: 'range', min: subirMin, max: subirMax, step: 1, value: subirMin, 'aria-label': 'Monto' });
  const monto = el('input', { type: 'number', inputmode: 'numeric', min: subirMin, max: subirMax, step: 1, value: subirMin, 'aria-label': 'Subir a' });
  let seguro = false;
  const hasta = () => Number(monto.value);
  const valido = () => Number.isInteger(hasta()) && hasta() >= subirMin && hasta() <= subirMax;
  const refrescar = () => {
    seguro = false;
    confirmar.textContent = hasta() === subirMax ? 'Todo dentro' : `${verbo} ${valido() ? numero(hasta()) : '…'}`;
    confirmar.disabled = !valido();
  };
  const confirmar = el('button', { type: 'button', class: 'principal', 'data-tipo': 'subir', onclick: () => {
    if (hasta() === subirMax && !seguro) { seguro = true; confirmar.textContent = '¿Seguro? Todo'; return; }
    jugar({ tipo: 'subir', hasta: hasta() });
  } });
  const poner = n => { monto.value = barra.value = limitar(n); refrescar(); };
  barra.addEventListener('input', () => { monto.value = barra.value; refrescar(); });
  monto.addEventListener('input', () => { if (valido()) barra.value = monto.value; refrescar(); });
  const atajo = (texto, n) => el('button', { type: 'button', onclick: () => poner(n) }, texto);
  const panel = el('div', { class: 'subida', hidden: true },
    el('div', { class: 'botones' }, atajo('Mínimo', subirMin), atajo('½ bote', apuesta + bote / 2), atajo('Bote', apuesta + bote), atajo('Todo', subirMax)),
    el('div', { class: 'linea' }, barra, monto));
  panel.confirmar = confirmar;
  refrescar();
  return panel;
}

// ---------- menú y reacciones ----------
async function invitar() {
  const datos = { title: 'Poker entre amigos', text: 'Entra a la mesa de poker:', url: location.href };
  if (navigator.share) { await navigator.share(datos).catch(() => {}); return; }
  try { await navigator.clipboard.writeText(location.href); avisar('Enlace copiado'); } catch { avisar(location.href); }
}

const cabeza = texto => el('div', { class: 'titulo' }, el('h2', {}, texto),
  el('button', { type: 'button', onclick: () => nodos.dialogo.close() }, 'Cerrar'));

function abrirDialogo(tipo) {
  nodos.dialogo.dataset.tipo = tipo;
  if (tipo === 'menu') { nodos.dialogo.dataset.clave = ''; dibujarMenu(); }
  else {
    nodos.dialogo.replaceChildren(el('div', {}, cabeza('Reaccionar'), el('div', { class: 'emojis' },
      REACCIONES.map(e => el('button', { type: 'button', onclick: () => { nodos.dialogo.close(); mandar('reaccionar', { emoji: e }); } }, e)))));
  }
  if (!nodos.dialogo.open) nodos.dialogo.showModal();
}

function dibujarMenu() {
  // Solo se redibuja si cambia algo del menú, para no borrar lo que el anfitrión esté escribiendo.
  const clave = JSON.stringify([vista.solicitudes, vista.pausada, vista.iniciada, vista.yo, vista.config]);
  if (nodos.dialogo.dataset.clave === clave) return;
  nodos.dialogo.dataset.clave = clave;
  const boton = (texto, alTocar, clase = '') => el('button', { type: 'button', class: clase, onclick: alTocar }, texto);
  const cerrarY = nombre => () => { nodos.dialogo.close(); mandar(nombre); };
  const partes = [cabeza('Menú')];
  if (vista.solicitudes?.length) {
    partes.push(el('div', { class: 'grupo' }, el('h2', {}, 'Quieren sentarse'), filasSolicitudes()));
  }
  const propios = [boton('Invitar amigos', invitar)];
  if (vista.yo === 'jugando') propios.push(boton('Ausentarme un rato', cerrarY('ausentar')));
  if (vista.yo === 'ausente') propios.push(boton('Ya volví', cerrarY('volver')));
  if (vista.yo === 'jugando' || vista.yo === 'ausente') propios.push(botonSeguro('Levantarme de la mesa', cerrarY('irse'), { class: 'peligro' }));
  partes.push(el('div', { class: 'grupo' }, propios));
  if (vista.soyAnfitrion) {
    partes.push(el('div', { class: 'grupo' }, el('h2', {}, 'Anfitrión'),
      vista.iniciada && boton(vista.pausada ? 'Reanudar' : 'Pausar', () => mandar(vista.pausada ? 'reanudar' : 'pausar'), 'principal'),
      formularioConfig(vista.config, 'Guardar para la próxima mano', async c => { if (await mandar('configurar', c)) avisar('Guardado'); }),
      botonSeguro('Terminar la noche', cerrarY('cerrar'), { class: 'peligro' })));
  }
  nodos.dialogo.replaceChildren(el('div', {}, partes));
}

const filasSolicitudes = () => vista.solicitudes.map(s => el('div', { class: 'solicitud' }, el('span', {}, s.nombre),
  el('button', { type: 'button', 'aria-label': `Rechazar a ${s.nombre}`, onclick: () => mandar('rechazar', { id: s.id }) }, 'No'),
  el('button', { type: 'button', class: 'principal', 'aria-label': `Aceptar a ${s.nombre}`, onclick: () => mandar('aprobar', { id: s.id }) }, 'Aceptar')));

function armarMesa() {
  const cuenta = el('span', { class: 'cuenta', hidden: true });
  nodos = {
    ciegas: el('span'), cuenta, voz: el('button', { type: 'button', id: 'voz', hidden: true, onclick: tocarVoz }), pano: el('div', { class: 'pano' }), mensaje: el('div', { id: 'mensaje', 'aria-live': 'polite' }),
    yo: el('div', { class: 'yo' }), reloj: el('div', { id: 'reloj', 'aria-label': 'Segundos restantes' }),
    acciones: el('div', { id: 'acciones' }), dialogo: el('dialog', { onclick: e => { if (e.target === nodos.dialogo) nodos.dialogo.close(); } }),
  };
  claveAcciones = '';
  pantalla.replaceChildren(el('div', { class: 'partida' },
    el('div', { class: 'barra' }, nodos.ciegas, nodos.voz,
      el('button', { type: 'button', 'aria-label': 'Reacciones', onclick: () => abrirDialogo('reacciones') }, '🙂'),
      el('button', { type: 'button', 'aria-label': 'Menú', onclick: () => abrirDialogo('menu') }, '☰', cuenta)),
    nodos.pano, nodos.mensaje, nodos.yo, nodos.acciones, nodos.dialogo));
}

function dibujar() {
  voz.actualizar(Boolean(vista.voz && vista.iniciada && !vista.cerrada && ['jugando', 'ausente'].includes(vista.yo)));
  const alInicio = () => el('button', { onclick: () => ir('/') }, 'Ir al inicio');
  if (vista.cerrada) {
    nodos = null;
    if (vista.tabla) pantalla.replaceChildren(el('div', { class: 'hoja' }, el('h1', {}, 'Resultado de la noche'), tablaResultado(vista.tabla), alInicio()));
    else pantallaAviso('La mesa ya terminó', null, alInicio());
    return;
  }
  if (!vista.jugadores) {
    nodos = null;
    if (vista.yo === 'pendiente') pantallaAviso('Esperando tu asiento', `Le avisamos a ${vista.anfitrion}. Entras en cuanto te acepte.`);
    else {
      pantallaAviso(`Mesa de ${vista.anfitrion}`, 'Pide un asiento para jugar.',
        el('button', { class: 'principal', onclick: () => { if (vista.voz) voz.prepararMicrofono(); mandar('pedirAsiento'); } }, 'Pedir asiento'));
    }
    return;
  }
  if (!nodos) armarMesa();
  nodos.ciegas.textContent = `Ciegas ${numero(vista.config.chica)}/${numero(vista.config.grande)}`;
  const pendientes = vista.solicitudes?.length ?? 0;
  nodos.cuenta.hidden = pendientes === 0;
  nodos.cuenta.textContent = pendientes;
  const yo = dibujarPano();
  dibujarYo(yo);
  dibujarVoz();
  dibujarMensaje();
  dibujarAcciones(yo);
  if (nodos.dialogo.open && nodos.dialogo.dataset.tipo === 'menu') dibujarMenu();
  // Antes de empezar, el anfitrión ve las solicitudes sin tener que buscarlas.
  if (vista.soyAnfitrion && pendientes > 0 && !vista.iniciada && !nodos.dialogo.open) nodos.mensaje.replaceChildren(...filasSolicitudes());
  marcarReloj();
}

function marcarReloj() {
  if (!nodos || !vista) return;
  if (vista.segundosRestantes === null) { nodos.reloj.textContent = ''; return; }
  const s = vista.pausada ? vista.segundosRestantes : Math.max(0, Math.ceil((vence - performance.now()) / 1000));
  nodos.reloj.textContent = s;
  nodos.reloj.classList.toggle('poco', s <= 10);
}
setInterval(() => {
  marcarReloj();
  for (const r of document.querySelectorAll('.reaccion')) if (performance.now() > r.dataset.vence) r.remove();
  if (eventos && !document.hidden && performance.now() - ultimoDato > SILENCIO_MS) conectar();
}, 250);

// ---------- conexión ----------
function conectar() {
  eventos?.close();
  const fuente = eventos = new EventSource(`/api/mesa/${mesaId()}/eventos`);
  ultimoDato = performance.now();
  fuente.addEventListener('latido', () => { ultimoDato = performance.now(); });
  fuente.addEventListener('reemplazada', () => {
    fuente.close();
    eventos = null;
    nodos = null;
    voz.actualizar(false);
    pantallaAviso('Abriste la mesa en otra pestaña', null, el('button', { class: 'principal', onclick: iniciar }, 'Seguir aquí'));
  });
  fuente.onmessage = e => {
    ultimoDato = performance.now();
    if (aviso.textContent === 'Reconectando…') aviso.hidden = true;
    const nueva = JSON.parse(e.data);
    const tocaAhora = nueva.legales && nueva.turnoId !== vista?.turnoId;
    vista = nueva;
    vence = performance.now() + (vista.segundosRestantes ?? 0) * 1000;
    if (tocaAhora && navigator.userActivation?.hasBeenActive) navigator.vibrate?.(80);
    dibujar();
  };
  fuente.onerror = async () => {
    if (fuente !== eventos) return;
    clearTimeout(relojAviso);
    aviso.textContent = 'Reconectando…';
    aviso.hidden = false;
    if (fuente.readyState !== EventSource.CLOSED) return; // el navegador reintenta solo
    try {
      const yo = await pedir('/api/yo');
      if (fuente !== eventos) return;
      if (yo.mesa === mesaId()) { setTimeout(() => { if (fuente === eventos) conectar(); }, 2000); return; }
      aviso.hidden = true;
      nodos = null;
      voz.actualizar(false);
      pantallaAviso('Esta mesa no existe o ya terminó', null, el('button', { onclick: () => ir('/') }, 'Ir al inicio'));
    } catch (error) {
      if (fuente !== eventos) return;
      if (error.estado === 401) {
        aviso.hidden = true;
        nodos = null;
        voz.actualizar(false);
        pantallaEntrar();
      } else setTimeout(() => { if (fuente === eventos) conectar(); }, 2000);
    }
  };
}
document.addEventListener('visibilitychange', () => {
  if (document.hidden || !eventos || !mesaId()) return;
  conectar();
  voz.volver();
});
addEventListener('popstate', () => iniciar());

function ir(ruta) { history.pushState(null, '', ruta); iniciar(); }

async function iniciar() {
  eventos?.close();
  eventos = null;
  voz.actualizar(false);
  vista = null;
  nodos = null;
  try {
    const yo = await pedir('/api/yo');
    if (mesaId()) conectar(); else await pantallaInicio(yo);
  } catch (error) {
    if (error.estado === 401) pantallaEntrar();
    else pantallaAviso('No hay conexión', error.message, el('button', { class: 'principal', onclick: iniciar }, 'Reintentar'));
  }
}
iniciar();
