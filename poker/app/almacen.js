// Cuentas, sesiones, mesa en curso e historial de noches (SQLite).
import { DatabaseSync } from 'node:sqlite';
import { randomBytes, randomUUID, scryptSync, timingSafeEqual, createHash } from 'node:crypto';
import { ErrorJuego } from './errores.js';

const MAX_FALLOS = 5;
const BLOQUEO_MS = 15 * 60_000;
export const SESION_MS = 30 * 86_400_000;
const MAX_NOCHES = 100;
const AVATARES = 12;
const INVITACION_MS = 7 * 86_400_000;

const ESQUEMA = `
  PRAGMA journal_mode = WAL; PRAGMA busy_timeout = 3000;
  CREATE TABLE IF NOT EXISTS cuentas (id TEXT PRIMARY KEY, clave TEXT UNIQUE NOT NULL, nombre TEXT NOT NULL,
    sal BLOB NOT NULL, pin BLOB NOT NULL, anfitrion INTEGER NOT NULL DEFAULT 0,
    fallos INTEGER NOT NULL DEFAULT 0, bloqueo INTEGER NOT NULL DEFAULT 0);
  CREATE TABLE IF NOT EXISTS sesiones (token TEXT PRIMARY KEY, cuenta TEXT NOT NULL, vence INTEGER NOT NULL);
  CREATE TABLE IF NOT EXISTS mesas (id TEXT PRIMARY KEY, datos TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS noches (mesa TEXT PRIMARY KEY, fecha INTEGER NOT NULL, tabla TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS manos (mesa TEXT NOT NULL, mano INTEGER NOT NULL, datos TEXT NOT NULL,
    revisar INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (mesa, mano));
  CREATE TABLE IF NOT EXISTS invitaciones (token TEXT PRIMARY KEY, vence INTEGER NOT NULL);
  CREATE TABLE IF NOT EXISTS noche_jugador (mesa TEXT NOT NULL, cuenta TEXT NOT NULL, PRIMARY KEY (cuenta, mesa));
`;

const resumen = token => createHash('sha256').update(token).digest('hex');
const cifrar = (pin, sal) => scryptSync(pin, sal, 32);

function validarNombre(nombre) {
  const limpio = typeof nombre === 'string' ? nombre.normalize('NFKC').trim().replace(/ +/g, ' ') : '';
  if (limpio.length < 2 || limpio.length > 20 || /\p{C}/u.test(limpio)) throw new ErrorJuego('El nombre debe tener de 2 a 20 letras');
  return limpio;
}
function validarPin(pin) {
  if (typeof pin !== 'string' || !/^\d{6}$/.test(pin)) throw new ErrorJuego('El PIN debe tener 6 números');
  return pin;
}

const papel = c => ({ esAnfitrion: Boolean(c.anfitrion), esDueno: Boolean(c.dueno) });

export function abrirAlmacen(ruta) {
  const db = new DatabaseSync(ruta);
  db.exec(ESQUEMA);
  const columnas = db.prepare('PRAGMA table_info(cuentas)').all().map(c => c.name);
  if (!columnas.includes('avatar')) db.exec('ALTER TABLE cuentas ADD COLUMN avatar INTEGER');
  if (!columnas.includes('dueno')) db.exec('ALTER TABLE cuentas ADD COLUMN dueno INTEGER NOT NULL DEFAULT 0');
  // El dueño es el primer anfitrión: el único que decide quién más puede armar mesas.
  const fijarDueno = db.prepare(`UPDATE cuentas SET dueno = 1 WHERE NOT EXISTS (SELECT 1 FROM cuentas WHERE dueno = 1)
    AND rowid = (SELECT MIN(rowid) FROM cuentas WHERE anfitrion = 1)`);
  fijarDueno.run();
  const q = {
    cuenta: db.prepare('SELECT * FROM cuentas WHERE clave = ?'),
    crear: db.prepare('INSERT INTO cuentas (id, clave, nombre, sal, pin, anfitrion) VALUES (?, ?, ?, ?, ?, ?)'),
    fallos: db.prepare('UPDATE cuentas SET fallos = ?, bloqueo = ? WHERE id = ?'),
    ascender: db.prepare('UPDATE cuentas SET sal = ?, pin = ?, anfitrion = 1, fallos = 0, bloqueo = 0 WHERE id = ?'),
    abrirSesion: db.prepare('INSERT INTO sesiones (token, cuenta, vence) VALUES (?, ?, ?)'),
    limpiarSesiones: db.prepare('DELETE FROM sesiones WHERE vence <= ?'),
    borrarSesiones: db.prepare('DELETE FROM sesiones WHERE cuenta = ?'),
    sesion: db.prepare(`SELECT c.id, c.nombre, c.anfitrion, c.dueno, c.avatar FROM sesiones s JOIN cuentas c ON c.id = s.cuenta
      WHERE s.token = ? AND s.vence > ?`),
    avatar: db.prepare('UPDATE cuentas SET avatar = ? WHERE id = ?'),
    cuentas: db.prepare('SELECT id, nombre, anfitrion, dueno FROM cuentas ORDER BY dueno DESC, anfitrion DESC, clave'),
    porId: db.prepare('SELECT id, anfitrion, dueno FROM cuentas WHERE id = ?'),
    permitir: db.prepare('UPDATE cuentas SET anfitrion = ? WHERE id = ?'),
    invitar: db.prepare('INSERT INTO invitaciones (token, vence) VALUES (?, ?)'),
    gastar: db.prepare('DELETE FROM invitaciones WHERE token = ? AND vence > ?'),
    limpiarInvitaciones: db.prepare('DELETE FROM invitaciones WHERE vence <= ?'),
    guardarMesa: db.prepare('INSERT INTO mesas (id, datos) VALUES (?, ?) ON CONFLICT (id) DO UPDATE SET datos = excluded.datos'),
    mesa: db.prepare('SELECT datos FROM mesas ORDER BY rowid'),
    borrarMesa: db.prepare('DELETE FROM mesas WHERE id = ?'),
    noche: db.prepare('INSERT INTO noches (mesa, fecha, tabla) VALUES (?, ?, ?)'),
    nocheJugador: db.prepare('INSERT INTO noche_jugador (mesa, cuenta) VALUES (?, ?)'),
    registrarMano: db.prepare('INSERT OR REPLACE INTO manos (mesa, mano, datos) VALUES (?, ?, ?)'),
    unaMano: db.prepare('SELECT datos FROM manos WHERE mesa = ? AND mano = ?'),
    revisar: db.prepare('UPDATE manos SET revisar = 1 WHERE mesa = ? AND mano = ?'),
    manos: db.prepare('SELECT mano, datos, revisar FROM manos WHERE mesa = ? ORDER BY mano'),
    cambiarMano: db.prepare('UPDATE manos SET datos = ? WHERE mesa = ? AND mano = ?'),
    borrarManos: db.prepare('DELETE FROM manos WHERE mesa = ?'),
    nocheDe: db.prepare('SELECT n.fecha FROM noches n JOIN noche_jugador j ON j.mesa = n.mesa WHERE n.mesa = ? AND j.cuenta = ?'),
    noches: db.prepare(`SELECT n.mesa, n.fecha, n.tabla, (SELECT COUNT(*) FROM manos m WHERE m.mesa = n.mesa) AS manos,
      (SELECT COUNT(*) FROM manos m WHERE m.mesa = n.mesa AND m.revisar = 1) AS revisadas FROM noches n JOIN noche_jugador j ON j.mesa = n.mesa
      WHERE j.cuenta = ? ORDER BY n.fecha DESC LIMIT ${MAX_NOCHES}`),
  };

  function crearCuenta(nombre, pin, anfitrion) {
    const sal = randomBytes(16);
    q.crear.run(randomUUID(), nombre.toLowerCase(), nombre, sal, cifrar(pin, sal), anfitrion ? 1 : 0);
    return q.cuenta.get(nombre.toLowerCase());
  }

  function comprobarPin(c, pin, ahora) {
    if (c.bloqueo > ahora) throw new ErrorJuego('Demasiados intentos. Prueba en 15 minutos', 429);
    if (!timingSafeEqual(cifrar(pin, c.sal), c.pin)) {
      const fallos = c.fallos + 1;
      const bloquear = fallos >= MAX_FALLOS;
      q.fallos.run(bloquear ? 0 : fallos, bloquear ? ahora + BLOQUEO_MS : 0, c.id);
      throw new ErrorJuego('PIN incorrecto', 401);
    }
    if (c.fallos) q.fallos.run(0, 0, c.id);
  }

  return {
    entrar(nombre, pin, ahora = Date.now()) {
      const limpio = validarNombre(nombre);
      validarPin(pin);
      let c = q.cuenta.get(limpio.toLowerCase());
      if (c) comprobarPin(c, pin, ahora);
      else c = crearCuenta(limpio, pin, false);
      const token = randomBytes(32).toString('base64url');
      q.limpiarSesiones.run(ahora);
      q.abrirSesion.run(resumen(token), c.id, ahora + SESION_MS);
      return { id: c.id, nombre: c.nombre, ...papel(c), avatar: c.avatar, token };
    },
    sesion(token, ahora = Date.now()) {
      const c = token ? q.sesion.get(resumen(token), ahora) : null;
      return c ? { id: c.id, nombre: c.nombre, ...papel(c), avatar: c.avatar } : null;
    },
    /** Crea la cuenta del anfitrión; si el nombre ya existe, le cambia el PIN y cierra sus sesiones. */
    crearAnfitrion(nombre, pin) {
      const limpio = validarNombre(nombre);
      validarPin(pin);
      const c = q.cuenta.get(limpio.toLowerCase());
      if (!c) { crearCuenta(limpio, pin, true); fijarDueno.run(); return; }
      const sal = randomBytes(16);
      q.ascender.run(sal, cifrar(pin, sal), c.id);
      q.borrarSesiones.run(c.id);
      fijarDueno.run();
    },
    cuentas() { return q.cuentas.all().map(c => ({ id: c.id, nombre: c.nombre, ...papel(c) })); },
    permitirAnfitrion(id, puede) {
      const c = q.porId.get(String(id));
      if (!c) throw new ErrorJuego('Esa cuenta no existe');
      if (c.dueno) throw new ErrorJuego('El dueño siempre es anfitrión');
      q.permitir.run(puede ? 1 : 0, c.id);
    },
    /** Enlace de un solo uso para que un amigo quede como anfitrión. */
    invitarAnfitrion(ahora = Date.now()) {
      const token = randomBytes(24).toString('base64url');
      q.limpiarInvitaciones.run(ahora);
      q.invitar.run(resumen(token), ahora + INVITACION_MS);
      return token;
    },
    usarInvitacion(token, cuentaId, ahora = Date.now()) {
      if (q.porId.get(cuentaId)?.anfitrion) return; // ya lo es: no se gasta
      if (typeof token !== 'string' || q.gastar.run(resumen(token), ahora).changes === 0) {
        throw new ErrorJuego('Esa invitación no sirve: ya se usó o venció. Pide otra');
      }
      q.permitir.run(1, cuentaId);
    },
    elegirAvatar(cuenta, avatar) {
      if (!Number.isInteger(avatar) || avatar < 0 || avatar >= AVATARES) throw new ErrorJuego('Ese avatar no existe');
      q.avatar.run(avatar, cuenta);
    },
    guardarMesa(datos) { q.guardarMesa.run(datos.id, JSON.stringify(datos)); },
    mesasAbiertas() { return q.mesa.all().map(f => JSON.parse(f.datos)); },
    cerrarNoche(mesaId, tabla, fecha = Date.now()) {
      db.exec('BEGIN');
      try {
        q.noche.run(mesaId, fecha, JSON.stringify(tabla));
        for (const { id } of tabla) q.nocheJugador.run(mesaId, id);
        if (tabla.length === 0) q.borrarManos.run(mesaId);
        for (const m of q.manos.all(mesaId)) {
          if (m.revisar) continue;
          const { secreto, ...publico } = JSON.parse(m.datos); // sin secreto nadie puede rehacer las cartas que no se mostraron
          q.cambiarMano.run(JSON.stringify(publico), mesaId, m.mano);
        }
        q.borrarMesa.run(mesaId);
        db.exec('COMMIT');
      } catch (error) {
        db.exec('ROLLBACK');
        throw error;
      }
    },
    noches(cuenta) {
      return q.noches.all(cuenta).map(n => ({ mesa: n.mesa, fecha: n.fecha, tabla: JSON.parse(n.tabla), manos: n.manos, revisadas: n.revisadas }));
    },
    registrarMano(mesaId, registro) { q.registrarMano.run(mesaId, registro.mano, JSON.stringify(registro)); },
    /** Solo quien jugó esa mano puede pedir que se revele al terminar la noche. */
    pedirRevision(mesaId, mano, cuenta) {
      const fila = Number.isInteger(mano) ? q.unaMano.get(mesaId, mano) : null;
      if (!fila) throw new ErrorJuego('Esa mano no existe');
      if (!JSON.parse(fila.datos).orden.some(o => o.id === cuenta)) throw new ErrorJuego('Solo puede pedirlo quien jugó esa mano', 403);
      q.revisar.run(mesaId, mano);
    },
    /** El registro de una noche ya cerrada, para quienes jugaron en ella. */
    registro(mesaId, cuenta) {
      const noche = q.nocheDe.get(mesaId, cuenta);
      if (!noche) throw new ErrorJuego('Esa noche no existe', 404);
      return { version: 1, mesa: mesaId, fecha: noche.fecha, manos: q.manos.all(mesaId).map(m => JSON.parse(m.datos)) };
    },
    cerrar() { db.close(); },
  };
}
