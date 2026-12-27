// La mesa: asientos, botón, reloj, pausa, recompras y lo que puede ver cada quien.
import { randomUUID } from 'node:crypto';
import { crearMazo, barajar } from './cartas.js';
import { iniciarMano, actuar, accionesLegales, abandonar, desdeIzquierda } from './mano.js';
import { ErrorJuego } from './errores.js';

const TURNO_MS = 30_000;
const ENTRE_MANOS_MS = 5_000;
const REACCION_MS = 4_000;
const MAX_ASIENTOS = 9;
const MAX_SOLICITUDES = 20;
const MAX_FICHAS = 1_000_000;
const CENTAVOS = 50; // lo que vale cada unidad; las noches viejas, sin este dato, eran fichas sueltas
const FALLOS_PARA_AUSENTE = 2;
export const REACCIONES = ['👍', '😂', '😮', '😡', '🔥', '👏', '💸', '🃏'];

/** Montos en unidades de $0.50. Hace falta una entrada por mano (ante) o ciegas. */
function validarConfig({ fichas, ante = 0, chica, grande, recompras } = {}) {
  const enteros = [fichas, ante, chica, grande].every(Number.isInteger);
  const porMano = ante + grande;
  if (!enteros || ante < 0 || chica < 0 || grande < chica || porMano < 1 || fichas < porMano * 2 || fichas > MAX_FICHAS || typeof recompras !== 'boolean') {
    throw new ErrorJuego('Revisa la entrada y las ciegas');
  }
  return { fichas, ante, chica, grande, recompras };
}

export class Mesa {
  #temporizador = null;
  #limite = 0;        // cuándo vence el turno (o empieza la próxima mano)
  #restante = 0;      // milisegundos que quedaban al pausar
  #esperandoMano = false;
  #reacciones = [];

  constructor({ id, anfitrion, config, alCambiar = () => {}, alGuardar = () => {}, mazoNuevo = () => barajar(crearMazo()) }) {
    Object.assign(this, { id, anfitrion, alCambiar, alGuardar, mazoNuevo });
    this.config = validarConfig(config);
    this.jugadores = new Map();
    this.solicitudes = new Map();
    this.mano = null;
    this.turnoId = null;
    this.boton = -1;
    this.numero = 0;
    this.iniciada = this.pausada = this.cerrada = false;
    this.tabla = null;
    this.#sentar(anfitrion.id, anfitrion.nombre);
  }

  static restaurar(datos, opciones = {}) {
    const mesa = new Mesa({ ...opciones, id: datos.id, anfitrion: datos.anfitrion, config: datos.config });
    mesa.jugadores = new Map(datos.jugadores.map(j => [j.id, { ...j, fallos: 0 }]));
    mesa.solicitudes = new Map(datos.solicitudes);
    mesa.boton = datos.boton;
    mesa.numero = datos.numero;
    mesa.iniciada = datos.iniciada;
    mesa.pausada = datos.iniciada; // el anfitrión reanuda cuando todos estén de vuelta
    return mesa;
  }

  datos() {
    return {
      id: this.id, anfitrion: this.anfitrion, config: this.config, boton: this.boton,
      numero: this.numero, iniciada: this.iniciada, solicitudes: [...this.solicitudes],
      // j.fichas solo cambia al terminar la mano: durante ella son las del inicio.
      jugadores: [...this.jugadores.values()].map(({ fallos, ...j }) =>
        (j.estado === 'fuera' ? { ...j, asiento: null } : j)),
    };
  }

  // ---------- asientos ----------
  pedirAsiento(id, nombre) {
    this.#exigirAbierta();
    const j = this.jugadores.get(id);
    if (j && j.estado !== 'fuera') throw new ErrorJuego('Ya estás en la mesa');
    if (id === this.anfitrion.id) this.#sentar(id, nombre);
    else {
      if (!this.solicitudes.has(id) && this.solicitudes.size >= MAX_SOLICITUDES) throw new ErrorJuego('Hay demasiadas solicitudes');
      this.solicitudes.set(id, nombre);
    }
    this.#cambio();
  }

  aprobar(por, id) {
    this.#exigirAnfitrion(por);
    if (!this.solicitudes.has(id)) throw new ErrorJuego('Esa solicitud ya no está');
    this.#sentar(id, this.solicitudes.get(id));
    this.solicitudes.delete(id);
    this.#programarMano();
    this.#cambio();
  }

  rechazar(por, id) {
    this.#exigirAnfitrion(por);
    this.solicitudes.delete(id);
    this.#cambio();
  }

  /** Quita de la mesa a quienes ya se fueron. */
  #liberarAsientos() {
    for (const j of this.jugadores.values()) if (j.estado === 'fuera') j.asiento = null;
  }

  #sentar(id, nombre) {
    if (!this.#manoActiva()) this.#liberarAsientos();
    const previo = this.jugadores.get(id);
    let asiento = previo?.asiento ?? null;
    if (asiento === null) {
      const ocupados = new Set([...this.jugadores.values()].map(j => j.asiento));
      asiento = Array.from({ length: MAX_ASIENTOS }, (_, i) => i).find(i => !ocupados.has(i)) ?? null;
      if (asiento === null) throw new ErrorJuego('La mesa está llena');
    }
    const { fichas } = this.config;
    this.jugadores.set(id, { fichas, comprado: fichas, ...previo, id, nombre, asiento, estado: 'jugando', fallos: 0 });
  }

  irse(id) {
    const j = this.#sentado(id);
    Object.assign(j, { estado: 'fuera', recompra: null });
    if (this.#enManoActiva(id)) this.#aplicarAbandono(id);
    else j.asiento = null;
    this.#programarMano(); // si la mesa esperaba su recompra, sigue
    this.#cambio();
  }

  ausentar(id) {
    this.#sentado(id).estado = 'ausente';
    if (this.#manoActiva() && this.mano.turno === id) this.#abrirTurno();
    this.#cambio();
  }

  volver(id) {
    Object.assign(this.#sentado(id), { estado: 'jugando', fallos: 0 });
    this.#programarMano();
    this.#cambio();
  }

  // Recompra de un jugador (`recompra`): 'decidir' = quedó sin fichas y la mesa espera;
  // 'pedida' = la pidió sin frenar el juego; 'aprobada' = se aplica al terminar su mano.
  pedirRecompra(id) {
    const j = this.#sentado(id);
    if (!this.config.recompras) throw new ErrorJuego('Las recompras están desactivadas');
    if (j.recompra) throw new ErrorJuego('Ya la pediste: falta que el anfitrión la autorice');
    if (j.fichas >= this.config.fichas) throw new ErrorJuego('Ya tienes tus fichas completas');
    j.recompra = 'pedida';
    this.#cambio();
  }

  /** El jugador decide no recomprar. */
  rechazarRecompra(id) {
    this.#sentado(id).recompra = null;
    this.#programarMano();
    this.#cambio();
  }

  autorizarRecompra(por, id) {
    const j = this.#conRecompra(por, id);
    j.recompra = 'aprobada';
    if (!this.#enManoActiva(id)) this.#aplicarRecompra(j);
    this.#programarMano();
    this.#cambio();
  }

  negarRecompra(por, id) {
    this.#conRecompra(por, id).recompra = null;
    this.#programarMano();
    this.#cambio();
  }

  #conRecompra(por, id) {
    this.#exigirAnfitrion(por);
    const j = this.jugadores.get(id);
    if (!['decidir', 'pedida'].includes(j?.recompra)) throw new ErrorJuego('Esa recompra ya no está pendiente');
    return j;
  }

  #aplicarRecompra(j) {
    const falta = Math.max(0, this.config.fichas - j.fichas);
    Object.assign(j, { fichas: j.fichas + falta, comprado: j.comprado + falta, recompra: null });
  }

  // ---------- anfitrión ----------
  empezar(por) {
    this.#exigirAnfitrion(por);
    if (this.iniciada) throw new ErrorJuego('La partida ya empezó');
    if (this.#disponibles().length < 2) throw new ErrorJuego('Hacen falta al menos dos jugadores');
    this.iniciada = true;
    this.#nuevaMano();
    this.#cambio();
  }

  pausar(por) {
    this.#exigirAnfitrion(por);
    if (!this.iniciada || this.pausada) throw new ErrorJuego('No hay nada que pausar');
    this.pausada = true;
    this.#restante = Math.max(0, this.#limite - Date.now());
    this.#pararReloj();
    this.#cambio();
  }

  reanudar(por) {
    this.#exigirAnfitrion(por);
    if (!this.pausada) throw new ErrorJuego('La mesa no está en pausa');
    this.pausada = false;
    if (this.#manoActiva()) this.#ponerReloj(this.#restante, () => this.#vencioTurno());
    else this.#programarMano();
    this.#cambio();
  }

  configurar(por, config) {
    this.#exigirAnfitrion(por);
    this.config = validarConfig(config);
    if (!this.iniciada) { // aún no se juega: todos empiezan igual
      const { fichas } = this.config;
      for (const j of this.jugadores.values()) Object.assign(j, { fichas, comprado: fichas });
    }
    if (!this.config.recompras) for (const j of this.jugadores.values()) j.recompra = null;
    this.#programarMano();
    this.#cambio();
  }

  cerrar(por) {
    this.#exigirAnfitrion(por);
    this.detener();
    this.mano = null;
    this.cerrada = true;
    this.tabla = [...this.jugadores.values()]
      .map(j => ({ id: j.id, nombre: j.nombre, comprado: j.comprado, final: j.fichas, neto: j.fichas - j.comprado, centavos: CENTAVOS }))
      .sort((a, b) => b.neto - a.neto);
    this.alCambiar();
    return this.tabla;
  }

  /** Para los relojes (al cerrar la mesa o apagar el servicio). */
  detener() { this.#pararReloj(); }

  // ---------- juego ----------
  actuar(id, turnoId, accion) {
    this.#exigirAbierta();
    if (this.pausada) throw new ErrorJuego('La mesa está en pausa');
    if (!this.#manoActiva() || turnoId !== this.turnoId) throw new ErrorJuego('Ese turno ya pasó', 409);
    this.mano = actuar(this.mano, id, accion);
    this.jugadores.get(id).fallos = 0;
    this.#abrirTurno();
    this.#cambio();
  }

  reaccionar(id, emoji) {
    this.#sentado(id);
    if (!REACCIONES.includes(emoji)) throw new ErrorJuego('Esa reacción no existe');
    this.#reacciones = [...this.#reaccionesVivas().filter(r => r.id !== id), { id, emoji, hasta: Date.now() + REACCION_MS }];
    this.alCambiar();
  }

  #nuevaMano() {
    const jugadores = this.#disponibles();
    this.#esperandoMano = false;
    if (jugadores.length < 2) return;
    this.#liberarAsientos();
    this.boton = desdeIzquierda(jugadores, this.boton)[0].asiento;
    this.numero += 1;
    const { chica, grande, ante } = this.config;
    this.mano = iniciarMano({ jugadores, boton: this.boton, ciegas: { chica, grande }, ante, mazo: this.mazoNuevo() });
    this.#abrirTurno();
  }

  /** Abre el turno de quien toca; los ausentes actúan solos y sin esperar. */
  #abrirTurno() {
    this.#pararReloj();
    while (this.#manoActiva() && this.jugadores.get(this.mano.turno).estado !== 'jugando') this.#actuarSolo();
    if (!this.#manoActiva()) { this.#terminarMano(); return; }
    this.turnoId = randomUUID();
    this.#restante = TURNO_MS;
    this.#ponerReloj(TURNO_MS, () => this.#vencioTurno());
  }

  #actuarSolo() {
    const { turno } = this.mano;
    const { pasar } = accionesLegales(this.mano, turno);
    this.mano = actuar(this.mano, turno, { tipo: pasar ? 'pasar' : 'retirarse' });
  }

  #vencioTurno() {
    const j = this.jugadores.get(this.mano.turno);
    j.fallos += 1;
    if (j.fallos >= FALLOS_PARA_AUSENTE) j.estado = 'ausente';
    this.#actuarSolo();
    this.#abrirTurno();
    this.#cambio();
  }

  #aplicarAbandono(id) {
    const { turno, fase } = this.mano;
    this.mano = abandonar(this.mano, id);
    if (this.mano.turno !== turno || this.mano.fase !== fase) this.#abrirTurno();
  }

  #terminarMano() {
    this.turnoId = null;
    for (const { id, fichas } of this.mano.jugadores) this.jugadores.get(id).fichas = fichas;
    for (const j of this.jugadores.values()) {
      if (j.recompra === 'aprobada') this.#aplicarRecompra(j);
      if (j.fichas === 0 && j.estado !== 'fuera' && j.asiento !== null && this.config.recompras && this.#enUltimaMano(j.id)) j.recompra = 'decidir';
    }
    // Quien se fue todo dentro sigue a la vista hasta la mano siguiente: sus cartas deciden el bote.
    const { mostradas } = this.mano.resultado;
    for (const j of this.jugadores.values()) if (j.estado === 'fuera' && !mostradas.includes(j.id)) j.asiento = null;
    this.#programarMano();
  }

  #programarMano() {
    const listo = this.iniciada && !this.pausada && !this.#manoActiva()
      && this.#esperandoRecompra().length === 0 && this.#disponibles().length >= 2;
    if (!listo || (this.#esperandoMano && this.#temporizador)) return;
    this.#esperandoMano = true;
    this.#ponerReloj(ENTRE_MANOS_MS, () => { this.#nuevaMano(); this.#cambio(); });
  }

  // ---------- lo que ve cada quien ----------
  vista(id) {
    const j = this.jugadores.get(id);
    const soyAnfitrion = id === this.anfitrion.id;
    const pendiente = this.solicitudes.has(id);
    const dentro = Boolean(j) && j.estado !== 'fuera';
    const base = {
      id: this.id, miId: id, anfitrion: this.anfitrion.nombre, soyAnfitrion, cerrada: this.cerrada,
      yo: dentro ? j.estado : pendiente ? 'pendiente' : 'sin asiento',
      ...(this.cerrada && j ? { tabla: this.tabla } : {}),
      ...(soyAnfitrion ? { solicitudes: [...this.solicitudes].map(([sid, nombre]) => ({ id: sid, nombre })), recompras: this.#recompras() } : {}),
    };
    if (this.cerrada || (!dentro && !soyAnfitrion)) return base;
    const activa = this.#manoActiva();
    return {
      ...base, config: this.config, iniciada: this.iniciada, pausada: this.pausada,
      jugadores: [...this.jugadores.values()].filter(x => x.asiento !== null)
        .sort((a, b) => a.asiento - b.asiento).map(x => this.#vistaJugador(x, id)),
      mano: this.mano && {
        numero: this.numero, fase: this.mano.fase, comunes: this.mano.comunes, turno: this.mano.turno,
        bote: this.mano.jugadores.reduce((s, x) => s + x.total, 0), resultado: this.mano.resultado,
      },
      turnoId: activa ? this.turnoId : null,
      segundosRestantes: activa ? Math.ceil((this.pausada ? this.#restante : Math.max(0, this.#limite - Date.now())) / 1000) : null,
      legales: activa && !this.pausada ? accionesLegales(this.mano, id) : null,
      esperandoRecompra: this.#esperandoRecompra().map(x => x.nombre),
      reacciones: this.#reaccionesVivas().map(r => ({ id: r.id, emoji: r.emoji, n: r.hasta })),
    };
  }

  #recompras() {
    return [...this.jugadores.values()].filter(j => ['decidir', 'pedida'].includes(j.recompra))
      .map(j => ({ id: j.id, nombre: j.nombre, monto: this.config.fichas - j.fichas, espera: j.recompra === 'decidir' }));
  }

  #vistaJugador(x, paraId) {
    const m = this.mano?.jugadores.find(k => k.id === x.id);
    const visibles = m && (x.id === paraId || this.mano.resultado?.mostradas.includes(x.id));
    return {
      id: x.id, nombre: x.nombre, asiento: x.asiento, estado: x.estado, recompra: x.recompra ?? null,
      fichas: m && this.#manoActiva() ? m.fichas : x.fichas,
      enMano: Boolean(m), apostado: m?.apostado ?? 0, retirado: m?.retirado ?? false,
      todoDentro: Boolean(m?.todoDentro && !m.retirado),
      cartas: visibles ? m.cartas : null, esBoton: x.asiento === this.boton,
    };
  }

  // ---------- ayudas ----------
  #manoActiva() { return this.mano !== null && this.mano.fase !== 'fin'; }
  #enUltimaMano(id) { return this.mano.jugadores.some(j => j.id === id); }
  #esperandoRecompra() { return [...this.jugadores.values()].filter(j => j.recompra === 'decidir'); }
  #enManoActiva(id) { return this.#manoActiva() && this.mano.jugadores.some(j => j.id === id); }
  #disponibles() {
    return [...this.jugadores.values()].filter(j => j.asiento !== null && j.estado === 'jugando' && j.fichas > 0);
  }
  #reaccionesVivas() { return this.#reacciones.filter(r => r.hasta > Date.now()); }

  #exigirAbierta() { if (this.cerrada) throw new ErrorJuego('La mesa está cerrada'); }
  #exigirAnfitrion(id) {
    this.#exigirAbierta();
    if (id !== this.anfitrion.id) throw new ErrorJuego('Eso solo lo puede hacer el anfitrión', 403);
  }
  #sentado(id) {
    this.#exigirAbierta();
    const j = this.jugadores.get(id);
    if (!j || j.estado === 'fuera') throw new ErrorJuego('No estás sentado en la mesa');
    return j;
  }

  #ponerReloj(ms, alVencer) {
    this.#pararReloj();
    if (this.pausada) return;
    this.#limite = Date.now() + ms;
    this.#temporizador = setTimeout(() => { this.#temporizador = null; alVencer(); }, ms);
  }
  #pararReloj() {
    clearTimeout(this.#temporizador);
    this.#temporizador = null;
  }

  #cambio() {
    this.alGuardar(this.datos());
    this.alCambiar();
  }
}
