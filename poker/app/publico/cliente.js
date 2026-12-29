// Página del poker. Todo texto de usuarios entra como texto, nunca como HTML.
import { AVATARES, avatarDe, dibujarAvatar, dibujarDealer } from './dibujos.js';
import { FICHAS, agregar, apuestaDelBote, aDolares, aUnidades, ajustar, darCambio, dinero, quitar, repartir, sacar, valor } from './fichas.js';
import { carta, el } from './dom.js';
import { avisar, avisoFijo, intentar, pedir, quitarAviso } from './red.js';
import './toque.js';
import { contenidoInstalar, yaInstalada } from './instalar.js';
import { contenidoRegistro, guardarCodigo, panelSello, resumenSello } from './registro.js';
import { planear } from './reparto.js';
import { crearVerificador } from './verificador.js';
import { crearVozCliente } from './voz.js';

const REACCIONES = ['👍', '😂', '😮', '😡', '🔥', '👏', '💸', '🃏'];
const CONFIG_INICIAL = { fichas: 60, ante: 1, chica: 0, grande: 0, recompras: true, pausa: 10 }; // $30 y $0.50 por mano
const CONFIRMAR_MS = 4000;
const RECONECTANDO = 'Reconectando…';
const SILENCIO_MS = 25_000; // el servidor late cada 10 s
// Lugares alrededor de la mesa (% x, % y), en el sentido del reloj desde mi izquierda.
// Arriba al centro está el dealer: ahí no se sienta nadie.
const LUGARES = [[12, 84.5], [12, 59.5], [12, 34.5], [27.5, 8], [72.5, 8], [88, 34.5], [88, 59.5], [88, 84.5]];
const LUGARES_HORIZONTAL = [[30, 87.5], [10, 61.5], [10, 34.5], [29, 9], [71, 9], [90, 34.5], [90, 61.5], [70, 87.5]];
// Con pocos jugadores hay sitio para verlos más grandes.
const AMPLIOS = { 1: [[23, 15]], 2: [[23, 15], [77, 15]], 3: [[16, 76], [23, 15], [77, 15]] };
const AMPLIOS_HORIZONTAL = { 1: [[23, 18]], 2: [[23, 18], [77, 18]], 3: [[14, 68], [27, 18], [73, 18]] };
const REPARTO = { 4: [1, 3, 4, 6], 5: [1, 2, 3, 4, 6], 6: [1, 2, 3, 4, 5, 6],
  7: [0, 1, 2, 3, 4, 5, 6], 8: [0, 1, 2, 3, 4, 5, 6, 7] };
const HORIZONTAL = matchMedia('(orientation: landscape) and (max-height: 520px)');
const VUELO_CARTA_MS = 330;
const RECOMPRAS = [60, 80, 100, 120]; // $30, $40, $50 y $60

const pantalla = document.getElementById('pantalla');
const numero = n => n.toLocaleString('es-US');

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
      invitacion() && el('p', { class: 'invitado' }, 'Te invitaron a ser anfitrión: podrás armar tus propias mesas.'),
      el('p', {}, '¿Primera vez? Elige un nombre y un PIN: con ellos vuelves a tu asiento desde cualquier teléfono.')), formulario));
}

function tablaResultado(filas) {
  const monto = (f, n) => (f.centavos ? dinero(n) : numero(n)); // las primeras noches fueron en fichas sueltas
  return el('table', {}, el('thead', {}, el('tr', {}, ...['Jugador', 'Recibió', 'Terminó', 'Neto'].map(t => el('th', { scope: 'col' }, t)))),
    el('tbody', {}, filas.map(f => el('tr', {}, el('td', {}, f.nombre), el('td', {}, monto(f, f.comprado)), el('td', {}, monto(f, f.final)),
      el('td', { class: f.neto > 0 ? 'gana' : f.neto < 0 ? 'pierde' : '' }, (f.neto > 0 ? '+' : '') + monto(f, f.neto))))));
}

function formularioConfig(config, textoBoton, alEnviar) {
  const campo = (nombre, texto, min) => el('label', {}, texto,
    el('input', { name: nombre, type: 'number', inputmode: 'decimal', min, step: 0.5, required: true, value: aDolares(config[nombre] ?? 0) }));
  const formulario = el('form', { onsubmit: e => {
    e.preventDefault();
    const d = new FormData(formulario);
    const montos = ['fichas', 'ante', 'chica', 'grande'].map(k => [k, aUnidades(d.get(k))]);
    alEnviar({ ...Object.fromEntries(montos), recompras: d.has('recompras'), pausa: Number(d.get('pausa')) });
  } },
  el('div', { class: 'pareja' }, campo('fichas', 'Entrada de cada uno ($)', 1), campo('ante', 'Para recibir cartas ($)', 0)),
  el('div', { class: 'pareja' }, campo('chica', 'Ciega chica ($, 0 = no)', 0), campo('grande', 'Ciega grande ($, 0 = no)', 0)),
  el('label', {}, 'Segundos para ver quién ganó', el('input', { name: 'pausa', type: 'number', inputmode: 'numeric', min: 3, max: 60, step: 1, required: true, value: config.pausa })),
  el('label', { class: 'casilla' }, el('input', { name: 'recompras', type: 'checkbox', checked: config.recompras }), 'Permitir recompras'),
  el('button', { class: 'principal' }, textoBoton));
  return formulario;
}

async function pantallaInicio(yo) {
  const noches = await intentar(() => pedir('/api/noches')) ?? [];
  const fecha = f => new Date(f).toLocaleDateString('es-US', { weekday: 'long', day: 'numeric', month: 'long' });
  const volver = yo.mesas.map(m => el('button', { class: 'principal', onclick: () => ir(`/m/${m.id}`) }, m.mia ? 'Volver a mi mesa' : `Volver a la mesa de ${m.anfitrion}`));
  const puedeCrear = yo.esAnfitrion && !yo.mesas.some(m => m.mia);
  const crear = puedeCrear && el('div', { class: 'grupo' }, el('h2', {}, 'Mesa nueva'), formularioConfig(CONFIG_INICIAL, 'Crear mesa', async config => {
    if (yo.voz) voz.prepararMicrofono();
    const mesa = await intentar(() => pedir('/api/mesa', config));
    if (mesa) ir(`/m/${mesa.id}`);
  }));
  pantalla.replaceChildren(el('div', { class: 'hoja' }, el('h1', {}, `Hola, ${yo.nombre}`), ...volver, crear,
    !volver.length && formularioEnlace(),
    !yaInstalada() && el('button', { type: 'button', onclick: () => ir('/instalar') }, 'Instalar la app en este teléfono'),
    yo.esDueno && seccionAnfitriones(),
    noches.length > 0 && el('div', { class: 'grupo' }, el('h2', {}, 'Noches anteriores'),
      noches.map(n => el('div', { class: 'noche' }, el('p', {}, fecha(n.fecha)), tablaResultado(n.tabla),
        n.manos > 0 && el('button', { type: 'button', class: 'comprobar', onclick: () => pantallaRegistro(n, fecha(n.fecha)) },
          n.revisadas ? `Ver ${n.revisadas === 1 ? 'la mano revisada' : `las ${n.revisadas} manos revisadas`}` : 'Comprobar la baraja'))))));
}

/** En la app instalada los enlaces de WhatsApp pueden abrirse en el navegador: aquí se pegan. */
function formularioEnlace() {
  const formulario = el('form', { onsubmit: e => {
    e.preventDefault();
    const ruta = /\/([mi])\/([\w-]{12,})/.exec(new FormData(formulario).get('enlace'));
    if (ruta) ir(`/${ruta[1]}/${ruta[2]}`); else avisar('Ese enlace no es de una mesa');
  } },
  el('h2', {}, 'Entrar a una mesa'), el('p', {}, 'Abre el enlace que te mande el anfitrión, o pégalo aquí.'),
  el('input', { name: 'enlace', required: true, autocomplete: 'off', placeholder: 'https://…', 'aria-label': 'Enlace de la mesa' }),
  el('button', {}, 'Entrar a la mesa'));
  return formulario;
}

async function pantallaRegistro(noche, cuando) {
  const registro = await intentar(() => pedir(`/api/noche/${noche.mesa}`));
  if (!registro) return;
  pantalla.replaceChildren(el('div', { class: 'hoja' }, el('h1', {}, `Baraja del ${cuando}`), ...contenidoRegistro(registro).flat(),
    el('button', { type: 'button', onclick: iniciar }, 'Volver')));
  scrollTo(0, 0);
}

/** Solo para el dueño: quién puede armar mesas. No muestra ni abre las mesas ajenas. */
function seccionAnfitriones() {
  const enlace = el('div', { class: 'grupo' });
  const lista = el('div', { class: 'grupo' });
  const dibujarLista = async () => {
    const cuentas = await intentar(() => pedir('/api/anfitriones')) ?? [];
    lista.replaceChildren(...cuentas.filter(c => !c.esDueno).map(c => el('div', { class: 'permiso' },
      el('span', {}, c.nombre, c.esAnfitrion && el('small', {}, 'Anfitrión')),
      el('button', { type: 'button', 'aria-label': `${c.esAnfitrion ? 'Quitar permiso a' : 'Hacer anfitrión a'} ${c.nombre}`,
        onclick: async () => { if (await intentar(() => pedir('/api/anfitriones', { id: c.id, puede: !c.esAnfitrion }))) dibujarLista(); } },
      c.esAnfitrion ? 'Quitar' : 'Hacer anfitrión'))));
  };
  const invitar = async () => {
    const r = await intentar(() => pedir('/api/invitacion', {}));
    if (!r) return;
    const url = `${location.origin}/i/${r.token}`;
    enlace.replaceChildren(el('label', {}, 'Mándale este enlace. Sirve una vez y vence en 7 días.', el('input', { readonly: true, value: url, 'aria-label': 'Enlace de anfitrión', onfocus: e => e.target.select() })),
      el('button', { type: 'button', class: 'principal', onclick: () => compartir('Te invito a armar tu propia mesa de poker:', url) }, 'Compartir enlace'));
  };
  const cuentas = el('details', { ontoggle: e => { if (e.target.open) dibujarLista(); } }, el('summary', {}, 'Amigos que ya tienen cuenta'), lista);
  return el('div', { class: 'grupo' }, el('h2', {}, 'Anfitriones'),
    el('p', {}, 'Un anfitrión arma sus propias mesas y manda en ellas. Tú solo entras si te invita.'),
    el('button', { type: 'button', onclick: invitar }, 'Invitar a un anfitrión'), enlace, cuentas);
}

async function compartir(text, url) {
  if (navigator.share) { await navigator.share({ title: 'Poker entre amigos', text, url }).catch(() => {}); return; }
  try { await navigator.clipboard.writeText(url); avisar('Enlace copiado'); } catch { avisar(url); }
}

function pantallaAviso(titulo, texto, ...botones) {
  pantalla.replaceChildren(el('div', { class: 'hoja' }, el('h1', {}, titulo), texto && el('p', {}, texto), ...botones));
}

// ---------- la mesa ----------
let vista = null;          // último estado recibido
let vence = 0;             // cuándo se acaba el turno, en el reloj de este teléfono
let claveAcciones = '';    // evita redibujar los botones (y perder lo escrito) si no cambió mi turno
let monton = null;         // mis fichas, por valor
let plan = { llegadas: new Map(), resultado: 0 }; // cuándo llega cada carta y se anuncia el resultado
let proxima = 0;           // cuándo empieza la próxima mano
const lanzadas = new Set(); // cartas que el dealer ya lanzó en esta mano
const pagadas = new Set();  // manos cuyo premio ya se animó
let nodos = null;
let eventos = null;
let ultimoDato = 0;        // para notar una conexión muerta que no avisa

// Recuerda en qué mesa me silencié; si el navegador no deja guardar, solo se pierde al recargar.
const memoriaVoz = {
  leer() { try { return localStorage.getItem('silencio') === mesaId(); } catch { return false; } },
  guardar(silencio) { try { localStorage.setItem('silencio', silencio ? mesaId() : ''); } catch { /* modo privado */ } },
};
const voz = crearVozCliente({ pedirPase: () => orden('voz'), alCambiar: () => dibujarVoz(), memoria: memoriaVoz });
let verificador = null; // uno por mesa abierta
function nuevoVerificador() {
  const mesa = mesaId();
  return crearVerificador({
    ordenar: (nombre, cuerpo) => orden(nombre, cuerpo), pedirSello: () => pedir(`/api/mesa/${mesa}/sello`),
    guardar: (mano, codigo) => guardarCodigo(mesa, mano, codigo), alCambiar: dibujarSello,
  });
}
function dibujarSello() {
  if (!nodos || !verificador) return;
  nodos.codigo.textContent = resumenSello(verificador);
  nodos.sello.classList.toggle('alerta', verificador.estado === 'alerta');
  if (verificador.estado === 'alerta' && verificador.avisada !== verificador.mano) {
    verificador.avisada = verificador.mano;
    avisar('⚠️ La baraja de esta mano no cuadra. Toca el código para ver por qué');
  }
  if (nodos.dialogo.open && nodos.dialogo.dataset.tipo === 'sello') abrirDialogo('sello');
}
const pedirRevision = async mano => { if (await mandar('pedirRevision', { mano })) avisar(`Se revisará la mano ${mano} al terminar la noche`); };
const BOTON_VOZ = {
  conectando: ['🎙️ …', 'Conectando la voz'], abierta: ['🎙️', 'Silenciar mi micrófono'], silenciada: ['🔇', 'Activar mi micrófono'],
  'solo-escucha': ['🔇', 'Usar mi micrófono'], 'sin-sonido': ['Tocar para oír', 'Tocar para oír'],
  'otra-pestana': ['Unirme a la voz', 'Unirme a la voz'], fallo: ['Unirme a la voz', 'Unirme a la voz'],
};

const mesaId = () => /^\/m\/([\w-]+)$/.exec(location.pathname)?.[1];
const orden = (nombre, cuerpo = {}) => pedir(`/api/mesa/${mesaId()}/${nombre}`, cuerpo);
const mandar = (nombre, cuerpo) => intentar(() => orden(nombre, cuerpo));
const apodo = id => vista.jugadores.find(j => j.id === id)?.nombre ?? 'Alguien que se fue';

const cartaTapada = () => el('span', { class: 'carta tapada', 'aria-label': 'Carta tapada' });
const burbuja = id => vista.reacciones.filter(r => r.id === id).map(r => el('span', { class: 'reaccion', 'data-vence': performance.now() + 4000 }, r.emoji));
const fichaBoton = j => j.esBoton && vista.iniciada && el('span', { class: 'boton', title: 'Botón' }, 'D');

function detalle(j) {
  if (j.estado === 'fuera') return 'Se fue';
  if (j.estado === 'ausente') return 'Ausente';
  if (j.enMano && j.retirado) return 'Se retiró';
  if (j.todoDentro && !j.apostado) return 'Todo dentro';
  if (j.apostado) return [...fichitas(j.apostado, 4), ` ${j.todoDentro ? 'Todo ' : ''}${dinero(j.apostado)}`];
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

/** Marca una carta que aún viene en camino; `ocultarPendientes` la esconde hasta que llega. */
function enCamino(nodo, clave) {
  if ((plan.llegadas.get(clave) ?? 0) > performance.now()) nodo.dataset.llegada = clave;
  return nodo;
}
const hayResultado = () => Boolean(vista.mano?.resultado) && performance.now() >= plan.resultado;

/** Mientras se destapan las cartas no se adelanta quién ganó: se resta el premio que ya trae el servidor. */
function fichasDe(j) {
  if (!vista.mano?.resultado || hayResultado()) return j.fichas;
  return j.fichas - vista.mano.resultado.botes.reduce((s, { monto, ganadores }) => {
    const i = ganadores.indexOf(j.id);
    return i < 0 ? s : s + Math.floor(monto / ganadores.length) + (i < monto % ganadores.length ? 1 : 0);
  }, 0);
}
/** Al anunciar el resultado, resalta las cinco cartas ganadoras y oscurece el resto. */
function resaltar(nodo, c, id = null) {
  const mejores = hayResultado() ? vista.mano.resultado.mejores : {};
  const quienes = Object.keys(mejores);
  if (quienes.length === 0) return nodo;
  const gana = (id === null ? quienes : quienes.filter(q => q === id)).some(q => mejores[q].includes(c));
  nodo.classList.add(gana ? 'gana' : 'opaca');
  return nodo;
}
const cartasDe = j => (j.cartas ?? [null, null]).map((c, i) => enCamino(c ? resaltar(carta(c), c, j.id) : cartaTapada(), `${j.id}-${i}`));
const ganaMano = id => hayResultado() && vista.mano.resultado.botes.some(b => b.ganadores.includes(id));

function asiento(j, [x, y]) {
  const apagado = j.estado === 'ausente' || (j.enMano && j.retirado);
  const conCartas = j.enMano && (!j.retirado || j.cartas);
  const clases = ['asiento', vista.mano?.turno === j.id && 'turno', apagado && 'apagado', ganaMano(j.id) && 'ganador'].filter(Boolean).join(' ');
  const nodo = el('div', { 'data-id': j.id, class: clases },
    el('div', { class: 'figura' }, dibujarAvatar(avatarDe(j)), conCartas && el('div', { class: 'cartas' }, cartasDe(j))),
    el('div', { class: 'placa' }, fichaBoton(j), el('div', { class: 'nombre' }, j.nombre), el('div', { class: 'fichas' }, dinero(fichasDe(j)))),
    el('div', { class: 'detalle' }, detalle(j)), burbuja(j.id));
  nodo.style.left = `${x}%`;
  nodo.style.top = `${y}%`;
  return nodo;
}

/** Quién ganó y con qué, con sus cartas grandes en el centro. */
function letrero() {
  if (!hayResultado()) return null;
  const { botes, mejores } = vista.mano.resultado;
  const ganadores = [...new Set(botes.flatMap(b => b.ganadores))].slice(0, 2);
  const conCartas = ganadores.map(id => vista.jugadores.find(j => j.id === id)).filter(j => j?.cartas && (mejores[j.id] || vista.mano.resultado.mostradas.includes(j.id)));
  return el('div', { class: 'letrero' },
    conCartas.length > 0 && el('div', { class: 'cartas-ganador' }, conCartas.map(j => el('div', {}, j.cartas.map(c => resaltar(carta(c), c, j.id))))),
    el('strong', {}, textoResultado(vista.mano.resultado)));
}

function dibujarPano() {
  const yo = vista.jugadores.find(j => j.id === vista.miId);
  const miAsiento = yo?.asiento ?? -1;
  const otros = vista.jugadores.filter(j => j !== yo);
  const enOrden = [...otros.filter(j => j.asiento > miAsiento), ...otros.filter(j => j.asiento < miAsiento)].slice(0, 8);
  const mapa = HORIZONTAL.matches ? LUGARES_HORIZONTAL : LUGARES;
  const amplios = (HORIZONTAL.matches ? AMPLIOS_HORIZONTAL : AMPLIOS)[enOrden.length];
  const lugares = amplios ?? (REPARTO[enOrden.length] ?? []).map(l => mapa[l]);
  nodos.pano.classList.toggle('amplio', enOrden.length < 4);
  const comunes = vista.mano?.comunes ?? [];
  nodos.dealer.classList.toggle('repartiendo', Math.max(0, ...plan.llegadas.values()) > performance.now());
  nodos.pano.replaceChildren(nodos.dealer, ...enOrden.map((j, i) => asiento(j, lugares[i])),
    el('div', { class: 'centro' },
      el('div', { id: 'comunes' }, comunes.map((c, i) => enCamino(resaltar(carta(c), c), `c${i}`)),
        Array.from({ length: 5 - comunes.length }, () => el('span', { class: 'carta vacia' }))),
      el('div', { class: 'bote' }, vista.mano ? [`Bote ${dinero(vista.mano.bote)} `, ...fichitas(vista.mano.bote, 5)] : ''), letrero()));
  return yo;
}

function dibujarYo(yo) {
  nodos.yo.hidden = !yo;
  monton = yo ? ajustar(monton ?? repartir(fichasDe(yo)), fichasDe(yo)) : null;
  if (!yo) { dibujarFichas(); return; }
  nodos.yo.replaceChildren(
    el('div', { id: 'mis-cartas', class: yo.retirado ? 'apagado' : '' }, yo.cartas ? cartasDe(yo) : []),
    el('button', { type: 'button', class: 'mi-avatar', 'aria-label': 'Cambiar mi avatar', onclick: () => abrirDialogo('avatar') }, dibujarAvatar(avatarDe(yo))),
    el('div', { class: 'datos' }, el('div', { class: 'nombre' }, yo.nombre, fichaBoton(yo)),
      el('div', { class: 'fichas' }, dinero(fichasDe(yo))), el('p', {}, detalle(yo))),
    nodos.reloj, ...burbuja(yo.id));
}

function textoResultado({ botes }) {
  return botes.map(({ monto, ganadores, detalle: con }) => {
    const quienes = ganadores.map(id => (id === vista.miId ? 'Tú' : apodo(id)));
    const verbo = ganadores.length > 1 ? 'se reparten' : ganadores[0] === vista.miId ? 'ganas' : 'gana';
    return `${quienes.join(' y ')} ${verbo} ${dinero(monto)}${con ? ` con ${con}` : ''}`;
  }).join(' · ');
}

function textoMiTurno() {
  const { igualar } = vista.legales ?? {};
  return igualar ? `Es tu turno: para igualar, ${dinero(igualar)}` : 'Es tu turno: pasa o apuesta';
}

/** Si alguien quedó sin fichas la mesa espera: el anfitrión decide aquí mismo, sin buscar en el menú. */
function dibujarEsperaRecompra() {
  if (!vista.esperandoRecompra.length || !hayResultado() && vista.mano) return;
  if (vista.soyAnfitrion) nodos.mensaje.append(...filasRecompras(vista.recompras.filter(r => r.espera)));
  else {
    const nombres = vista.esperandoRecompra.map(n => (n === apodo(vista.miId) ? 'tu recompra' : `la recompra de ${n}`)).join(' y ');
    nodos.mensaje.append(el('div', { class: 'pista' }, `Juego en pausa: ${vista.anfitrion} decide ${nombres}`));
  }
}

function dibujarMensaje() {
  const { mano } = vista;
  const termino = hayResultado();
  nodos.mensaje.classList.toggle('resultado', Boolean(termino) && !vista.pausada);
  let texto;
  if (vista.pausada) texto = vista.soyAnfitrion ? 'Mesa en pausa. Reanuda desde el menú' : 'Mesa en pausa';
  else if (termino) texto = '';
  else if (mano?.resultado) texto = 'Todos con todo: se destapan las cartas';
  else if (mano) texto = mano.turno === vista.miId ? textoMiTurno() : `Turno de ${apodo(mano.turno)}`;
  else if (vista.iniciada) texto = 'Esperando la próxima mano';
  else texto = vista.soyAnfitrion ? 'Invita a tus amigos y empieza cuando estén' : 'Esperando a que el anfitrión empiece';
  nodos.mensaje.replaceChildren(texto, nodos.cuentaAtras);
  dibujarEsperaRecompra();
}

function dibujarAcciones(yo) {
  const enMano = vista.mano && vista.mano.fase !== 'fin';
  const puedeRecomprar = yo && vista.config.recompras && !yo.recompra && yo.fichas < vista.config.fichas && !(enMano && yo.enMano);
  const puedeMostrar = vista.puedeMostrar && hayResultado();
  const esperaRecompra = ['decidir', 'pedida'].includes(yo?.recompra) && !(enMano && yo.enMano);
  const clave = JSON.stringify([vista.legales && vista.turnoId, vista.legales, vista.yo, vista.iniciada, vista.jugadores.length, puedeRecomprar, puedeMostrar, yo?.recompra, yo && fichasDe(yo)]);
  if (clave === claveAcciones) return;
  claveAcciones = clave;
  const boton = (texto, alTocar, clase = '') => el('button', { type: 'button', class: clase, onclick: alTocar }, texto);
  if (vista.legales) { dibujarJugada(vista.legales, yo, vista.turnoId); return; }
  jugada = null;
  dibujarFichas();
  const botones = [];
  if (puedeMostrar) {
    botones.push(boton('No mostrar', () => mandar('mostrar', { mostrar: false })), boton('Mostrar mis cartas', () => mandar('mostrar', { mostrar: true }), 'principal'));
    nodos.acciones.replaceChildren(el('div', { class: 'botones' }, botones));
    return;
  }
  if (vista.yo === 'sin asiento') botones.push(boton('Sentarme', () => mandar('pedirAsiento'), 'principal'));
  if (vista.yo === 'ausente') botones.push(boton('Ya volví', () => mandar('volver'), 'principal'));
  if (vista.soyAnfitrion && !vista.iniciada) {
    botones.push(boton('Invitar', invitar));
    const b = boton('Empezar', () => mandar('empezar'), 'principal');
    b.disabled = vista.jugadores.length < 2;
    botones.push(b);
  }
  if (puedeRecomprar) {
    botones.push(boton('Pedir recompra', () => mandar('pedirRecompra'), yo.fichas === 0 ? 'principal' : ''));
  }
  if (esperaRecompra) botones.push(boton(yo.fichas === 0 ? 'No recompro, solo miro' : 'Cancelar mi recompra', () => mandar('rechazarRecompra')));
  nodos.acciones.replaceChildren(el('div', { class: 'botones' }, botones));
}

/** Lo que voy a poner en este turno, ficha por ficha. Nada cuenta hasta confirmar. */
let jugada = null; // { legales, turnoId, apostado, resto, puestas: [fichas en orden], seguro }

function dibujarJugada(legales, yo, turnoId) {
  jugada = { legales, turnoId, apostado: yo.apostado, resto: { ...monton }, puestas: [], seguro: false };
  const boton = (tipo, texto, alTocar, clase = '') => el('button', { type: 'button', 'data-tipo': tipo, class: clase, onclick: alTocar }, texto);
  nodos.confirmar = boton('subir', '', confirmarFichas, 'principal');
  nodos.acciones.replaceChildren(el('div', { class: 'botones' },
    boton('retirarse', 'Retirarme', () => jugar({ tipo: 'retirarse' }), 'peligro'),
    legales.pasar ? boton('pasar', 'Pasar', () => jugar({ tipo: 'pasar' }))
      : boton('igualar', `Igualar ${dinero(legales.igualar)}`, () => pagar(legales.igualar, { tipo: 'igualar' })),
    nodos.confirmar));
  dibujarFichas();
}

const puesto = () => jugada.puestas.reduce((s, f) => s + f, 0);

/** Qué significa lo que llevo puesto: texto del botón y, si ya es válido, la acción. */
function leerJugada() {
  const { legales: { igualar, pasar, subirMin, subirMax }, apostado, seguro } = jugada;
  const n = puesto(), hasta = apostado + n, falta = igualar ?? 0;
  if (n === 0) return { texto: subirMin === null ? 'Solo igualar' : 'Toca tus fichas' };
  if (n < falta) return { texto: `Faltan ${dinero(falta - n)}` };
  if (n === falta) return { texto: `Igualar ${dinero(n)}`, accion: { tipo: 'igualar' } };
  if (subirMin === null) return { texto: 'Solo igualar' };
  if (hasta < subirMin) return { texto: `Mínimo ${dinero(subirMin - apostado)}` };
  const accion = { tipo: 'subir', hasta };
  if (hasta === subirMax) return { texto: seguro ? '¿Seguro? Todo' : 'Todo dentro', accion, confirmar: !seguro };
  return { texto: `${pasar && apostado === 0 ? 'Apostar' : 'Subir a'} ${dinero(hasta)}`, accion };
}
function confirmarFichas() {
  const { accion, confirmar } = leerJugada();
  if (confirmar) { jugada.seguro = true; dibujarFichas(); return; }
  if (accion) { monton = jugada.resto; jugar(accion); }
}
/** Atajo: pone las fichas justas y juega. */
function pagar(n, accion) {
  monton = quitar(monton, n).monton;
  jugar(accion);
}
async function jugar(accion) {
  const { turnoId } = jugada;
  jugada = null;
  for (const b of nodos.acciones.querySelectorAll('button')) b.disabled = true;
  dibujarFichas();
  try { await orden('actuar', { turnoId, accion }); } catch (error) {
    avisar(error.message);
    if (vista?.turnoId !== turnoId || !nodos) return;
    claveAcciones = ''; // sigue siendo mi turno: puedo reintentar
    dibujar();
  }
}

function ponerFicha(f) {
  const resto = jugada && sacar(jugada.resto, f);
  if (!resto) return;
  Object.assign(jugada, { resto, puestas: [...jugada.puestas, f], seguro: false });
  dibujarFichas();
}
function devolverFicha(posicion) {
  if (!jugada || !jugada.puestas.length) return;
  const f = jugada.puestas.at(posicion);
  Object.assign(jugada, { resto: { ...jugada.resto, [f]: jugada.resto[f] + 1 }, puestas: jugada.puestas.toSpliced(posicion, 1), seguro: false });
  dibujarFichas();
}
/** Pone de una vez fichas por `n` (0 las quita todas). Falta confirmar, como siempre. */
function ponerMonto(n) {
  if (!jugada) return;
  const { puestas, monton: resto } = quitar(monton, n);
  Object.assign(jugada, { resto, puestas: FICHAS.flatMap(f => Array(puestas[f]).fill(f)), seguro: false });
  dibujarFichas();
}
function botonesRapidos() {
  const { legales, apostado } = jugada;
  const rapido = (texto, n) => el('button', { type: 'button', class: 'rapido', disabled: legales.subirMin === null, onclick: () => ponerMonto(n) },
    texto, el('small', {}, dinero(n)));
  const parte = f => apuestaDelBote(f, vista.mano.bote, apostado, legales);
  return [rapido('½ bote', parte(0.5)), rapido('Bote', parte(1)), rapido('Todo', valor(monton))];
}

const NOMBRE_FICHA = { 10: '$5', 4: '$2', 2: '$1', 1: '50¢' };
/** Fichas pequeñas para mostrar un monto sin contarlas todas. */
function fichitas(n, maximo) {
  const puestas = agregar(repartir(0), n);
  return FICHAS.flatMap(f => Array(puestas[f]).fill(f)).slice(0, maximo).map(f => el('i', { class: `mini f${f}` }));
}

/** Mi montón (se tocan para poner) y lo que llevo puesto (se tocan para quitar). */
function dibujarFichas() {
  if (!nodos) return;
  const activo = jugada !== null;
  const m = jugada?.resto ?? monton;
  nodos.bandeja.hidden = !m;
  if (!m) return;
  const total = valor(m);
  const MAXIMO_A_LA_VISTA = HORIZONTAL.matches ? 5 : 9;
  const puestas = jugada?.puestas ?? [];
  const ocultas = Math.max(0, puestas.length - MAXIMO_A_LA_VISTA);
  nodos.bandeja.replaceChildren(
    el('div', { class: 'puestas' },
      puestas.length === 0 && activo && botonesRapidos(),
      ocultas > 0 && el('span', { class: 'pista' }, `+${ocultas}`),
      puestas.slice(ocultas).map((f, i) => el('button', { type: 'button', class: `ficha chica f${f}`, 'aria-label': `Quitar ${dinero(f)}`,
        onclick: () => devolverFicha(ocultas + i) }, NOMBRE_FICHA[f])),
      puestas.length > 0 && el('strong', {}, dinero(puesto()))),
    el('div', { class: 'montones' },
      FICHAS.toReversed().map(f => el('button', { type: 'button', class: `ficha f${f}${m[f] === 0 ? ' agotada' : ''}`, disabled: !activo || total < f,
        'aria-label': `Poner ${dinero(f)}, tienes ${m[f]}`, onclick: () => ponerFicha(f) }, NOMBRE_FICHA[f], el('small', {}, `×${m[f]}`))),
      el('button', { type: 'button', class: 'atajo', disabled: puestas.length === 0, 'aria-label': 'Quitar la última ficha', onclick: () => devolverFicha(-1) }, '↩'),
      el('button', { type: 'button', class: 'atajo', disabled: puestas.length === 0, 'aria-label': 'Quitar todas las fichas', onclick: () => ponerMonto(0) }, '✕')));
  if (activo) {
    const { texto, accion } = leerJugada();
    nodos.confirmar.textContent = texto;
    nodos.confirmar.disabled = !accion;
  }
}

// ---------- movimiento ----------
const sinMovimiento = matchMedia('(prefers-reduced-motion: reduce)');
const lugarDe = id => (id === vista.miId ? nodos.yo.querySelector('.fichas') : nodos.pano.querySelector(`.asiento[data-id="${CSS.escape(id)}"]`));

/** Las cartas que vienen en camino no se ven hasta que llegan, aunque la mesa se redibuje. */
function ocultarPendientes() {
  for (const n of document.querySelectorAll('[data-llegada]')) {
    const falta = plan.llegadas.get(n.dataset.llegada) - performance.now();
    if (falta > 0) n.animate([{ visibility: 'hidden' }, { visibility: 'hidden' }], { duration: falta });
  }
}
/** El dealer lanza cada carta nueva a su lugar. */
function lanzarCartas() {
  const desde = nodos.dealer.getBoundingClientRect();
  for (const n of document.querySelectorAll('[data-llegada]')) {
    if (lanzadas.has(n.dataset.llegada)) continue;
    lanzadas.add(n.dataset.llegada);
    const hasta = n.getBoundingClientRect();
    const espera = plan.llegadas.get(n.dataset.llegada) - performance.now() - VUELO_CARTA_MS;
    const vuela = cartaTapada();
    vuela.classList.add('carta-volando');
    document.body.append(vuela);
    const x0 = desde.left + desde.width / 2 - 12, y0 = desde.top + desde.height * 0.8;
    const x1 = hasta.left + hasta.width / 2 - 12, y1 = hasta.top + hasta.height / 2 - 16;
    vuela.animate([{ transform: `translate(${x0}px, ${y0}px) scale(.7)`, opacity: 1 }, { transform: `translate(${x1}px, ${y1}px) rotate(360deg) scale(${hasta.width / 24})`, opacity: 1 }],
      { duration: VUELO_CARTA_MS, delay: Math.max(0, espera), easing: 'ease-out', fill: 'forwards' }).finished.catch(() => {}).then(() => vuela.remove());
  }
}

/** Las fichas viajan de quien apuesta al bote. */
function animarApuestas(antes) {
  const bote = nodos.pano.querySelector('.bote');
  for (const j of vista.jugadores) {
    const puso = (antes.jugadores.find(x => x.id === j.id)?.fichas ?? 0) - fichasDe(j);
    if (j.enMano && puso > 0) volar(lugarDe(j.id), bote, puso);
  }
}
function pagarGanadores() {
  const bote = nodos.pano.querySelector('.bote');
  for (const b of vista.mano.resultado.botes) for (const id of b.ganadores) volar(bote, lugarDe(id), Math.floor(b.monto / b.ganadores.length), 350);
}

let relojMovimiento;
/** Mueve lo que cambió entre dos vistas y anuncia el resultado cuando la última carta ya está puesta. */
function mover(antes) {
  if (!nodos || !antes?.jugadores || !vista.mano) return;
  if (!sinMovimiento.matches) { lanzarCartas(); animarApuestas(antes); }
  const terminoAhora = vista.mano.resultado && (!antes.mano?.resultado || antes.mano.numero !== vista.mano.numero);
  const { numero } = vista.mano;
  const quieto = Math.max(plan.resultado, ...plan.llegadas.values()) - performance.now();
  clearTimeout(relojMovimiento);
  if (quieto <= 0 && !terminoAhora) return;
  relojMovimiento = setTimeout(() => {
    if (!nodos || vista?.mano?.numero !== numero) return;
    dibujar();
    if (vista.mano.resultado && !pagadas.has(numero) && !sinMovimiento.matches) { pagadas.add(numero); pagarGanadores(); }
  }, Math.max(0, quieto) + 20);
}
function volar(desde, hasta, n, espera = 0) {
  if (!desde || !hasta) return;
  const a = desde.getBoundingClientRect(), b = hasta.getBoundingClientRect();
  const centro = r => [r.left + r.width / 2, r.top + r.height / 2];
  const [x0, y0] = centro(a), [x1, y1] = centro(b);
  fichitas(n, 5).forEach((f, i) => {
    f.classList.add('volando');
    document.body.append(f);
    f.animate([{ transform: `translate(${x0}px, ${y0}px)` }, { transform: `translate(${x1}px, ${y1}px)` }],
      { duration: 450, delay: espera + i * 50, easing: 'ease-out', fill: 'both' }).finished.catch(() => {}).then(() => f.remove());
  });
}

// ---------- menú y reacciones ----------
const invitar = () => compartir('Entra a la mesa de poker:', location.href);

const cabeza = texto => el('div', { class: 'titulo' }, el('h2', {}, texto),
  el('button', { type: 'button', onclick: () => nodos.dialogo.close() }, 'Cerrar'));

function abrirDialogo(tipo) {
  nodos.dialogo.dataset.tipo = tipo;
  if (tipo === 'menu') { nodos.dialogo.dataset.clave = ''; dibujarMenu(); }
  else if (tipo === 'sello') nodos.dialogo.replaceChildren(el('div', {}, cabeza('Baraja verificable'), ...panelSello(verificador, vista.revisiones, pedirRevision)));
  else if (tipo === 'avatar') {
    const mio = avatarDe(vista.jugadores.find(j => j.id === vista.miId));
    nodos.dialogo.replaceChildren(el('div', {}, cabeza('Elige tu avatar'), el('div', { class: 'avatares' },
      Array.from({ length: AVATARES }, (_, n) => el('button', { type: 'button', 'aria-label': `Avatar ${n + 1}`, 'aria-pressed': String(n === mio),
        onclick: () => { nodos.dialogo.close(); intentar(() => pedir('/api/avatar', { avatar: n })); } }, dibujarAvatar(n))))));
  } else {
    nodos.dialogo.replaceChildren(el('div', {}, cabeza('Reaccionar'), el('div', { class: 'emojis' },
      REACCIONES.map(e => el('button', { type: 'button', onclick: () => { nodos.dialogo.close(); mandar('reaccionar', { emoji: e }); } }, e)))));
  }
  if (!nodos.dialogo.open) nodos.dialogo.showModal();
}

function dibujarMenu() {
  // Solo se redibuja si cambia algo del menú, para no borrar lo que el anfitrión esté escribiendo.
  const clave = JSON.stringify([vista.solicitudes, vista.recompras, vista.pausada, vista.iniciada, vista.yo, vista.config]);
  if (nodos.dialogo.dataset.clave === clave) return;
  nodos.dialogo.dataset.clave = clave;
  const boton = (texto, alTocar, clase = '') => el('button', { type: 'button', class: clase, onclick: alTocar }, texto);
  const cerrarY = nombre => () => { nodos.dialogo.close(); mandar(nombre); };
  const partes = [cabeza('Menú')];
  if (vista.solicitudes?.length) {
    partes.push(el('div', { class: 'grupo' }, el('h2', {}, 'Quieren sentarse'), filasSolicitudes()));
  }
  if (vista.recompras?.length) partes.push(el('div', { class: 'grupo' }, el('h2', {}, 'Recompras'), filasRecompras(vista.recompras)));
  const propios = [boton('Invitar amigos', invitar)];
  if (document.fullscreenEnabled) propios.push(boton(document.fullscreenElement ? 'Salir de pantalla completa' : 'Pantalla completa horizontal', pantallaCompleta));
  if (vista.yo === 'jugando' || vista.yo === 'ausente') {
    propios.push(boton('Cambiar mi avatar', () => abrirDialogo('avatar')));
    if (vista.config.recompras) propios.push(boton('Pedir recompra', cerrarY('pedirRecompra')));
  }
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

const filasRecompras = lista => lista.map(r => el('div', { class: 'solicitud' },
  el('span', {}, `${r.id === vista.miId ? 'Tú' : r.nombre}: ${r.espera ? 'sin fichas' : 'pide recompra'}`),
  el('button', { type: 'button', 'aria-label': `Negar recompra a ${r.nombre}`, onclick: () => mandar('negarRecompra', { id: r.id }) }, 'No'),
  el('button', { type: 'button', class: 'principal', 'aria-label': `Autorizar recompra a ${r.nombre}`,
    onclick: () => elegirRecompra(r) }, 'Autorizar…')));

/** El anfitrión elige cuánto: una cantidad rápida o la que escriba. */
function elegirRecompra(r) {
  const autorizar = async monto => { if (await mandar('autorizarRecompra', { id: r.id, monto })) nodos.dialogo.close(); };
  const formulario = el('form', { onsubmit: e => { e.preventDefault(); autorizar(aUnidades(new FormData(formulario).get('monto'))); } },
    el('label', {}, 'Otra cantidad ($)', el('input', { name: 'monto', type: 'number', inputmode: 'decimal', min: 0.5, step: 0.5, required: true })),
    el('button', { class: 'principal' }, 'Autorizar esta cantidad'));
  nodos.dialogo.dataset.tipo = 'recompra';
  nodos.dialogo.replaceChildren(el('div', {}, cabeza(r.id === vista.miId ? 'Tu recompra' : `Recompra de ${r.nombre}`),
    el('div', { class: 'cantidades' }, RECOMPRAS.map(n => el('button', { type: 'button', onclick: () => autorizar(n) }, dinero(n)))), formulario));
  if (!nodos.dialogo.open) nodos.dialogo.showModal();
}
/** Android gira solo; el iPhone no deja y basta con girar el teléfono. */
async function pantallaCompleta() {
  nodos.dialogo.close();
  if (document.fullscreenElement) { await document.exitFullscreen().catch(() => {}); return; }
  try {
    await document.documentElement.requestFullscreen();
    await screen.orientation.lock('landscape');
  } catch { avisar('Gira el teléfono para ver la mesa más grande'); }
}

const filasSolicitudes = () => vista.solicitudes.map(s => el('div', { class: 'solicitud' }, el('span', {}, s.nombre),
  el('button', { type: 'button', 'aria-label': `Rechazar a ${s.nombre}`, onclick: () => mandar('rechazar', { id: s.id }) }, 'No'),
  el('button', { type: 'button', class: 'principal', 'aria-label': `Aceptar a ${s.nombre}`, onclick: () => mandar('aprobar', { id: s.id }) }, 'Aceptar')));

function armarMesa() {
  const cuenta = el('span', { class: 'cuenta', hidden: true });
  nodos = {
    ciegas: el('span'), codigo: el('small'), cuenta, dealer: dibujarDealer(), cuentaAtras: el('span', { id: 'cuenta-atras' }), voz: el('button', { type: 'button', id: 'voz', hidden: true, onclick: tocarVoz }), pano: el('div', { class: 'pano' }), mensaje: el('div', { id: 'mensaje', 'aria-live': 'polite' }),
    yo: el('div', { class: 'yo' }), reloj: el('div', { id: 'reloj', 'aria-label': 'Segundos restantes' }),
    acciones: el('div', { id: 'acciones' }), bandeja: el('div', { id: 'bandeja' }), dialogo: el('dialog', { onclick: e => { if (e.target === nodos.dialogo) nodos.dialogo.close(); } }),
  };
  nodos.sello = el('button', { type: 'button', id: 'sello', 'aria-label': 'Baraja verificable', onclick: () => abrirDialogo('sello') }, nodos.ciegas, nodos.codigo);
  claveAcciones = '';
  pantalla.replaceChildren(el('div', { class: 'partida' },
    el('div', { class: 'barra' }, nodos.sello, nodos.voz,
      el('button', { type: 'button', 'aria-label': 'Reacciones', onclick: () => abrirDialogo('reacciones') }, '🙂'),
      el('button', { type: 'button', 'aria-label': 'Menú', onclick: () => abrirDialogo('menu') }, '☰', cuenta)),
    nodos.pano, nodos.mensaje, nodos.yo, nodos.bandeja, nodos.acciones, nodos.dialogo));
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
  const { ante, chica, grande } = vista.config;
  nodos.ciegas.textContent = [ante && `Por mano ${dinero(ante)}`, grande && `Ciegas ${dinero(chica)}/${dinero(grande)}`].filter(Boolean).join(' · ');
  const pendientes = vista.solicitudes?.length ?? 0;
  const avisos = pendientes + (vista.recompras?.length ?? 0);
  nodos.cuenta.hidden = avisos === 0;
  nodos.cuenta.textContent = avisos;
  const yo = dibujarPano();
  dibujarYo(yo);
  dibujarVoz();
  dibujarSello();
  dibujarMensaje();
  dibujarAcciones(yo);
  if (nodos.dialogo.open && nodos.dialogo.dataset.tipo === 'menu') dibujarMenu();
  // Antes de empezar, el anfitrión ve las solicitudes sin tener que buscarlas.
  ocultarPendientes();
  if (vista.soyAnfitrion && pendientes > 0 && !vista.iniciada && !nodos.dialogo.open) nodos.mensaje.replaceChildren(...filasSolicitudes());
  marcarReloj();
}

function marcarReloj() {
  if (!nodos || !vista) return;
  const faltan = proxima && !vista.pausada && hayResultado() ? Math.max(0, Math.ceil((proxima - performance.now()) / 1000)) : null;
  nodos.cuentaAtras.textContent = faltan === null ? '' : `Próxima mano en ${faltan} s`;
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
    quitarAviso(RECONECTANDO);
    const nueva = JSON.parse(e.data);
    const antes = vista;
    const debeDecidir = nueva.soyAnfitrion && nueva.esperandoRecompra?.length > (antes?.esperandoRecompra?.length ?? 0);
    const tocaAhora = nueva.legales && nueva.turnoId !== vista?.turnoId;
    vista = nueva;
    vence = performance.now() + (vista.segundosRestantes ?? 0) * 1000;
    if ((tocaAhora || debeDecidir) && navigator.userActivation?.hasBeenActive) navigator.vibrate?.(80);
    proxima = vista.proximaEn ? performance.now() + vista.proximaEn * 1000 : 0;
    if (antes?.mano?.numero !== vista.mano?.numero) {
      lanzadas.clear();
      if (monton) monton = darCambio(monton);
    }
    plan = sinMovimiento.matches ? { llegadas: new Map(), resultado: 0 } : planear(antes, vista, plan, performance.now());
    dibujar();
    verificador.recibir(vista);
    mover(antes);
  };
  fuente.onerror = async () => {
    if (fuente !== eventos) return;
    avisoFijo(RECONECTANDO);
    if (fuente.readyState !== EventSource.CLOSED) return; // el navegador reintenta solo
    try {
      const yo = await pedir('/api/yo');
      if (fuente !== eventos) return;
      if (yo.mesas.some(m => m.id === mesaId())) { setTimeout(() => { if (fuente === eventos) conectar(); }, 2000); return; }
      quitarAviso();
      nodos = null;
      voz.actualizar(false);
      pantallaAviso('Esta mesa no existe o ya terminó', null, el('button', { onclick: () => ir('/') }, 'Ir al inicio'));
    } catch (error) {
      if (fuente !== eventos) return;
      if (error.estado === 401) {
        quitarAviso();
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
HORIZONTAL.addEventListener('change', () => { if (nodos && vista) { dibujarFichas(); dibujar(); } });

function ir(ruta) { history.pushState(null, '', ruta); iniciar(); }

const invitacion = () => /^\/i\/([\w-]+)$/.exec(location.pathname)?.[1];
/** Enlace del dueño: quien lo abre con su cuenta queda como anfitrión. */
async function usarInvitacion() {
  try {
    await pedir('/api/usar-invitacion', { token: invitacion() });
    avisar('Ya eres anfitrión: arma tu mesa');
    history.replaceState(null, '', '/');
    await iniciar();
  } catch (error) { pantallaAviso('No se pudo usar la invitación', error.message, el('button', { onclick: () => ir('/') }, 'Ir al inicio')); }
}

async function iniciar() {
  eventos?.close();
  eventos = null;
  voz.actualizar(false);
  vista = null;
  nodos = null;
  monton = null;
  jugada = null;
  plan = { llegadas: new Map(), resultado: 0 };
  if (location.pathname === '/instalar') {
    pantalla.replaceChildren(el('div', { class: 'hoja' }, contenidoInstalar({ alAbrir: () => ir('/'),
      alCompartir: () => compartir('Instala nuestra app de poker:', `${location.origin}/instalar`) })));
    return;
  }
  try {
    const yo = await pedir('/api/yo');
    if (mesaId()) {
      verificador = nuevoVerificador();
      conectar();
    }
    else if (invitacion()) await usarInvitacion();
    else await pantallaInicio(yo);
  } catch (error) {
    if (error.estado === 401) pantallaEntrar();
    else pantallaAviso('No hay conexión', error.message, el('button', { class: 'principal', onclick: iniciar }, 'Reintentar'));
  }
}
iniciar();
