// Poker entre amigos: páginas, órdenes por POST y estado en vivo por SSE. Sin librerías externas.
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { abrirAlmacen, SESION_MS } from './almacen.js';
import { crearConexiones } from './conexiones.js';
import { ErrorJuego } from './errores.js';
import { Salon } from './salon.js';
import { crearVoz } from './voz.js';

const MAX_CUERPO = 4096;
const MAX_ENTRADAS_POR_MINUTO = 20;
const MAX_PESTANAS = 5;
const MAX_PENDIENTE = 256 * 1024;   // bytes sin leer antes de cortar una pestaña atascada
const MAX_ORDENES = 40;             // por jugador, cada VENTANA_ORDENES_MS
const VENTANA_ORDENES_MS = 10_000;
const LATIDO_MS = 10_000;
const REVISAR_MESAS_MS = 10 * 60_000;
const PUBLICO = new URL('./publico/', import.meta.url);
const ARCHIVOS = new Map([
  ['/', ['index.html', 'text/html']], ['/estilo.css', ['estilo.css', 'text/css']],
  ['/cliente.js', ['cliente.js', 'text/javascript']], ['/voz.js', ['voz.js', 'text/javascript']], ['/fichas.js', ['fichas.js', 'text/javascript']],
  ['/sello.js', ['sello.js', 'text/javascript']], ['/verificador.js', ['verificador.js', 'text/javascript']],
  ['/dom.js', ['dom.js', 'text/javascript']], ['/red.js', ['red.js', 'text/javascript']], ['/toque.js', ['toque.js', 'text/javascript']], ['/registro.js', ['registro.js', 'text/javascript']],
  ['/instalar', ['index.html', 'text/html']], ['/instalar.js', ['instalar.js', 'text/javascript']],
  ['/manifest.webmanifest', ['manifest.webmanifest', 'application/manifest+json']],
  ...['icono-180', 'icono-192', 'icono-512', 'icono-mascara-512'].map(n => [`/${n}.png`, [`${n}.png`, 'image/png']]),
  ['/formula.txt', ['formula.txt', 'text/plain']], ['/verificar.py', ['verificar.py', 'text/plain']],
  ['/dibujos.js', ['dibujos.js', 'text/javascript']], ['/reparto.js', ['reparto.js', 'text/javascript']], ['/icono.svg', ['icono.svg', 'image/svg+xml']],
]);
const VERSIONADOS = new Map([['/livekit-client-2.26.3.js', ['livekit-client-2.26.3.js', 'text/javascript']]]); // no cambian: se guardan en el teléfono
const CSP = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'";
const CABECERAS = {
  'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'same-origin', 'Cache-Control': 'no-store',
};

/** Órdenes que un jugador puede mandar a la mesa: (mesa, usuario, cuerpo). */
const ORDENES = new Map(Object.entries({
  pedirAsiento: (m, u) => m.pedirAsiento(u.id, u.nombre, u.avatar),
  aprobar: (m, u, c) => m.aprobar(u.id, c.id),
  rechazar: (m, u, c) => m.rechazar(u.id, c.id),
  empezar: (m, u) => m.empezar(u.id),
  pausar: (m, u) => m.pausar(u.id),
  reanudar: (m, u) => m.reanudar(u.id),
  configurar: (m, u, c) => m.configurar(u.id, c),
  pedirRecompra: (m, u) => m.pedirRecompra(u.id),
  rechazarRecompra: (m, u) => m.rechazarRecompra(u.id),
  autorizarRecompra: (m, u, c) => m.autorizarRecompra(u.id, c.id, c.monto),
  negarRecompra: (m, u, c) => m.negarRecompra(u.id, c.id),
  ausentar: (m, u) => m.ausentar(u.id),
  volver: (m, u) => m.volver(u.id),
  irse: (m, u) => m.irse(u.id),
  sellar: (m, u, c) => m.sellar(u.id, c.mano, c.sello),
  aportar: (m, u, c) => m.aportar(u.id, c.mano, c.aporte),
  mostrar: (m, u, c) => m.mostrar(u.id, c.mostrar),
  reaccionar: (m, u, c) => m.reaccionar(u.id, c.emoji),
  actuar: (m, u, c) => m.actuar(u.id, c.turnoId, c.accion),
}));

function responder(res, estado, datos, extra = {}) {
  res.writeHead(estado, { ...CABECERAS, 'Content-Type': 'application/json; charset=utf-8', ...extra });
  res.end(JSON.stringify(datos));
}

async function leerCuerpo(req) {
  const partes = [];
  let largo = 0;
  for await (const parte of req) {
    largo += parte.length;
    if (largo > MAX_CUERPO) throw new ErrorJuego('Mensaje demasiado grande', 413);
    partes.push(parte);
  }
  let datos = null;
  try { datos = JSON.parse(Buffer.concat(partes).toString('utf8')); } catch { /* se rechaza abajo */ }
  if (datos === null || typeof datos !== 'object' || Array.isArray(datos)) throw new ErrorJuego('Mensaje no válido');
  return datos;
}

function limitador(maximo, ventanaMs) {
  let cuentas = new Map();
  let inicio = Date.now();
  return clave => {
    if (Date.now() - inicio >= ventanaMs) { cuentas = new Map(); inicio = Date.now(); }
    const n = (cuentas.get(clave) ?? 0) + 1;
    cuentas.set(clave, n);
    return n <= maximo;
  };
}

// Caddy agrega al final la IP real; lo anterior lo puede inventar el cliente.
const ipDe = req => String(req.headers['x-forwarded-for'] ?? req.socket.remoteAddress).split(',').at(-1).trim();
const tokenDe = req => /(?:^|;\s*)poker=([\w-]+)/.exec(req.headers.cookie ?? '')?.[1];

export function crearServidor({ almacen, origen, voz = null }) {
  const csp = voz ? `${CSP}; connect-src 'self' ${voz.url};` : CSP;
  const conexiones = crearConexiones({ maxPorUsuario: MAX_PESTANAS, maxPendiente: MAX_PENDIENTE });
  const puedeEntrar = limitador(MAX_ENTRADAS_POR_MINUTO, 60_000);
  const puedeOrdenar = limitador(MAX_ORDENES, VENTANA_ORDENES_MS);

  const vistaPara = (mesa, id) => ({ ...mesa.vista(id), voz: Boolean(voz) });
  const salon = new Salon({ almacen, voz, difundir: mesa => conexiones.difundir(mesa.id, id => vistaPara(mesa, id)) });

  function usuarioDe(req) {
    const usuario = almacen.sesion(tokenDe(req));
    if (!usuario) throw new ErrorJuego('Entra con tu nombre y tu PIN', 401);
    return usuario;
  }
  function exigirDueno(usuario) {
    if (!usuario.esDueno) throw new ErrorJuego('Eso solo lo puede hacer el dueño de la app', 403);
  }

  function entrar(req, res, { nombre, pin }) {
    if (!puedeEntrar(ipDe(req))) throw new ErrorJuego('Demasiados intentos. Espera un minuto', 429);
    const { token, ...usuario } = almacen.entrar(nombre, pin);
    const cookie = `poker=${token}; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=${SESION_MS / 1000}`;
    responder(res, 200, usuario, { 'Set-Cookie': cookie });
  }

  function darVoz(m, usuario) {
    if (!voz) throw new ErrorJuego('Esta mesa no tiene voz', 404);
    if (m.cerrada) throw new ErrorJuego('La mesa está cerrada', 409);
    if (!['jugando', 'ausente'].includes(m.vista(usuario.id).yo)) throw new ErrorJuego('La voz es para quienes están en la mesa', 403);
    if (!m.iniciada) throw new ErrorJuego('La voz se abre al empezar a jugar', 409);
    return { url: voz.url, pase: voz.pase(m.id, usuario) };
  }

  function ordenar(res, usuario, mesaId, orden, cuerpo) {
    if (!puedeOrdenar(usuario.id)) throw new ErrorJuego('Vas muy rápido. Espera unos segundos', 429);
    const m = salon.obtener(mesaId);
    if (orden === 'voz') { responder(res, 200, darVoz(m, usuario)); return; }
    if (orden === 'pedirAsiento') salon.exigirLibre(usuario.id, m.id, 'Primero levántate de la mesa en la que estás');
    if (orden === 'aprobar' && m.anfitrion.id === usuario.id) salon.exigirLibre(cuerpo.id, m.id, 'Esa persona ya está sentada en otra mesa');
    if (orden === 'cerrar') salon.cerrar(m, usuario.id);
    else if (orden === 'pedirRevision') salon.pedirRevision(m, usuario.id, cuerpo.mano);
    else if (ORDENES.has(orden)) {
      ORDENES.get(orden)(m, usuario, cuerpo);
      if (orden === 'irse') voz?.sacar(m.id, usuario.id);
    } else throw new ErrorJuego('No existe', 404);
    responder(res, 200, { ok: true });
  }

  function abrirEventos(res, usuario, mesaId) {
    const mesa = salon.obtener(mesaId);
    res.writeHead(200, { ...CABECERAS, 'Content-Type': 'text/event-stream; charset=utf-8' });
    conexiones.mandar(conexiones.agregar(res, usuario.id, mesaId), vistaPara(mesa, usuario.id));
  }

  async function servirArchivo(res, ruta) {
    const fijo = VERSIONADOS.get(ruta);
    const archivo = fijo ?? ARCHIVOS.get(/^\/[mi]\/[\w-]+$/.test(ruta) ? '/' : ruta);
    if (!archivo) throw new ErrorJuego('No existe', 404);
    const contenido = await readFile(new URL(archivo[0], PUBLICO));
    res.writeHead(200, { ...CABECERAS, 'Cache-Control': fijo ? 'public, max-age=31536000, immutable' : 'no-cache', 'Content-Type': `${archivo[1]}; charset=utf-8` });
    res.end(contenido);
  }

  async function atender(req, res) {
    const ruta = req.url.split('?')[0];
    const enMesa = /^\/api\/mesa\/([\w-]+)\/(\w+)$/.exec(ruta);
    if (req.method === 'POST') {
      if (req.headers.origin !== origen) throw new ErrorJuego('Origen no permitido', 403);
      const cuerpo = await leerCuerpo(req);
      if (ruta === '/api/entrar') return entrar(req, res, cuerpo);
      const usuario = usuarioDe(req);
      if (ruta === '/api/avatar') {
        almacen.elegirAvatar(usuario.id, cuerpo.avatar);
        salon.cambiarAvatar(usuario.id, cuerpo.avatar);
        return responder(res, 200, { ok: true });
      }
      if (ruta === '/api/mesa') return responder(res, 200, { id: salon.crear(usuario, cuerpo) });
      if (ruta === '/api/invitacion') {
        exigirDueno(usuario);
        return responder(res, 200, { token: almacen.invitarAnfitrion() });
      }
      if (ruta === '/api/usar-invitacion') {
        if (!puedeOrdenar(usuario.id)) throw new ErrorJuego('Vas muy rápido. Espera unos segundos', 429);
        almacen.usarInvitacion(cuerpo.token, usuario.id);
        return responder(res, 200, { ok: true });
      }
      if (ruta === '/api/anfitriones') {
        exigirDueno(usuario);
        if (typeof cuerpo.puede !== 'boolean') throw new ErrorJuego('Mensaje no válido');
        almacen.permitirAnfitrion(cuerpo.id, cuerpo.puede);
        return responder(res, 200, { ok: true });
      }
      if (enMesa) return ordenar(res, usuario, enMesa[1], enMesa[2], cuerpo);
      throw new ErrorJuego('No existe', 404);
    }
    if (req.method !== 'GET') throw new ErrorJuego('No permitido', 405);
    if (ruta === '/salud') return responder(res, 200, { ok: true });
    if (ruta === '/api/noches') return responder(res, 200, almacen.noches(usuarioDe(req).id));
    if (ruta === '/api/yo') {
      const usuario = usuarioDe(req);
      return responder(res, 200, { ...usuario, mesas: salon.mesasDe(usuario.id), voz: Boolean(voz) });
    }
    if (ruta === '/api/anfitriones') {
      exigirDueno(usuarioDe(req));
      return responder(res, 200, almacen.cuentas());
    }
    const noche = /^\/api\/noche\/([\w-]+)$/.exec(ruta);
    if (noche) {
      const registro = almacen.registro(noche[1], usuarioDe(req).id);
      return responder(res, 200, registro, { 'Content-Disposition': 'attachment; filename="registro-poker.json"' });
    }
    if (enMesa?.[2] === 'sello') return responder(res, 200, salon.obtener(enMesa[1]).sello(usuarioDe(req).id));
    if (enMesa?.[2] === 'eventos') return abrirEventos(res, usuarioDe(req), enMesa[1]);
    return servirArchivo(res, ruta);
  }

  const servidor = createServer((req, res) => {
    res.setHeader('Content-Security-Policy', csp);
    atender(req, res).catch(error => {
      const esperado = error instanceof ErrorJuego;
      if (!esperado) console.error('Error inesperado:', error.stack);
      if (res.headersSent) { res.destroy(); return; }
      const cerrar = error.estado === 413 ? { Connection: 'close' } : {};
      responder(res, esperado ? error.estado : 500, { error: esperado ? error.message : 'Algo falló. Intenta otra vez' }, cerrar);
    });
  });
  const latido = setInterval(() => conexiones.latir(), LATIDO_MS);

  const revision = setInterval(() => salon.cerrarAbandonadas(), REVISAR_MESAS_MS);
  servidor.salon = salon;

  servidor.apagar = () => new Promise(listo => {
    clearInterval(latido);
    clearInterval(revision);
    salon.detener();
    conexiones.cerrarTodas();
    servidor.close(listo);
    servidor.closeAllConnections();
  });
  return servidor;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const almacen = abrirAlmacen(process.env.POKER_DB ?? '/datos/poker.db');
  const voz = crearVoz({
    clave: 'poker', secreto: process.env.POKER_VOZ_CLAVE,
    url: process.env.VOZ_URL ?? 'wss://poker.aidesing.com', api: process.env.VOZ_API ?? 'http://poker-voz:7880',
  });
  if (!voz) console.log('Sin clave de voz: la mesa funciona sin llamada');
  const servidor = crearServidor({ almacen, origen: process.env.ORIGEN ?? 'https://poker.aidesing.com', voz });
  const puerto = Number(process.env.PUERTO ?? 8900);
  servidor.listen(puerto, () => console.log(`Poker escuchando en ${puerto}`));
  for (const senal of ['SIGTERM', 'SIGINT']) {
    process.once(senal, async () => { await servidor.apagar(); almacen.cerrar(); process.exit(0); });
  }
}
