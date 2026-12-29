// La mesa: asientos, botón, reloj, pausa, recompras y lo que puede ver cada quien.
import { randomUUID } from 'node:crypto';
import { evaluar } from './evaluador.js';
import { iniciarMano, actuar, accionesLegales, abandonar, desdeIzquierda } from './mano.js';
import { ErrorJuego } from './errores.js';
import { posicionComun, posicionPropia, salDe } from './publico/sello.js';
import { Sorteo } from './sorteo.js';

const TURNO_MS = 30_000;
const REVELAR_MS = 2_000;        // lo que se espera a los teléfonos que sellaron su azar
const REANUDAR_MS = 5_000;       // al volver de una pausa o de una espera
const PAUSA_SEGUNDOS = 10;       // para ver quién ganó, si la mesa no dice otra cosa
const PAUSA_MIN = 3, PAUSA_MAX = 60;
const REACCION_MS = 4_000;
const MAX_ASIENTOS = 9;
const MAX_SOLICITUDES = 20;
const MAX_FICHAS = 1_000_000;
const CENTAVOS = 50; // lo que vale cada unidad; las noches viejas, sin este dato, eran fichas sueltas
const FALLOS_PARA_AUSENTE = 2;
export const REACCIONES = ['👍', '😂', '😮', '😡', '🔥', '👏', '💸', '🃏'];

/** Montos en unidades de $0.50. Hace falta una entrada por mano (ante) o ciegas. */
function validarConfig({ fichas, ante = 0, chica, grande, recompras, pausa = PAUSA_SEGUNDOS } = {}) {
  const enteros = [fichas, ante, chica, grande, pausa].every(Number.isInteger);
  const porMano = ante + grande;
  if (!enteros || ante < 0 || chica < 0 || grande < chica || porMano < 1 || fichas < porMano * 2 || fichas > MAX_FICHAS || typeof recompras !== 'boolean') {
    throw new ErrorJuego('Revisa la entrada y las ciegas');
  }
  if (pausa < PAUSA_MIN || pausa > PAUSA_MAX) throw new ErrorJuego(`La pausa va de ${PAUSA_MIN} a ${PAUSA_MAX} segundos`);
  return { fichas, ante, chica, grande, recompras, pausa };
}

export class Mesa {
  #temporizador = null;
  #limite = 0;        // cuándo vence el turno (o empieza la próxima mano)
  #restante = 0;      // milisegundos que quedaban al pausar
  #esperandoMano = false;
  #reacciones = [];
  #sorteo = null;     // el de la próxima mano
  #registro = null;   // la baraja sellada de la mano en curso; incluye el secreto

  constructor({ id, anfitrion, config, alCambiar = () => {}, alGuardar = () => {}, alRegistrar = () => {}, mazoNuevo = null }) {
    // mazoNuevo: baraja fija para pruebas; sin ella, cada mano sale de un sorteo verificable.
    Object.assign(this, { id, anfitrion, alCambiar, alGuardar, alRegistrar, mazoNuevo });
    this.config = validarConfig(config);
    this.jugadores = new Map();
    this.solicitudes = new Map();
    this.mano = null;
    this.turnoId = null;
    this.boton = -1;
    this.numero = 0;
    this.iniciada = this.pausada = this.cerrada = false;
    this.tabla = null;
    this.revisiones = [];
    this.#abrirSorteo();
    this.#sentar(anfitrion.id, anfitrion.nombre, anfitrion.avatar);
  }

  static restaurar(datos, opciones = {}) {
    const mesa = new Mesa({ ...opciones, id: datos.id, anfitrion: datos.anfitrion, config: datos.config });
    mesa.jugadores = new Map(datos.jugadores.map(j => [j.id, { ...j, fallos: 0 }]));
    mesa.solicitudes = new Map(datos.solicitudes);
    mesa.boton = datos.boton;
    mesa.numero = datos.numero;
    mesa.revisiones = datos.revisiones ?? [];
    mesa.#abrirSorteo();
    mesa.iniciada = datos.iniciada;
    mesa.pausada = datos.iniciada; // el anfitrión reanuda cuando todos estén de vuelta
    return mesa;
  }

  datos() {
    return {
      id: this.id, anfitrion: this.anfitrion, config: this.config, boton: this.boton,
      numero: this.numero, iniciada: this.iniciada, solicitudes: [...this.solicitudes], revisiones: this.revisiones,
      // j.fichas solo cambia al terminar la mano: durante ella son las del inicio.
      jugadores: [...this.jugadores.values()].map(({ fallos, ...j }) =>
        (j.estado === 'fuera' ? { ...j, asiento: null } : j)),
    };
  }

  // ---------- asientos ----------
  pedirAsiento(id, nombre, avatar = null) {
    this.#exigirAbierta();
    const j = this.jugadores.get(id);
    if (j && j.estado !== 'fuera') throw new ErrorJuego('Ya estás en la mesa');
    if (id === this.anfitrion.id) this.#sentar(id, nombre, avatar);
    else {
      if (!this.solicitudes.has(id) && this.solicitudes.size >= MAX_SOLICITUDES) throw new ErrorJuego('Hay demasiadas solicitudes');
      this.solicitudes.set(id, { nombre, avatar });
    }
    this.#cambio();
  }

  aprobar(por, id) {
    this.#exigirAnfitrion(por);
    if (!this.solicitudes.has(id)) throw new ErrorJuego('Esa solicitud ya no está');
    const { nombre, avatar } = this.solicitudes.get(id);
    this.#sentar(id, nombre, avatar);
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

  #sentar(id, nombre, avatar = null) {
    if (!this.#manoActiva()) this.#liberarAsientos();
    const previo = this.jugadores.get(id);
    let asiento = previo?.asiento ?? null;
    if (asiento === null) {
      const ocupados = new Set([...this.jugadores.values()].map(j => j.asiento));
      asiento = Array.from({ length: MAX_ASIENTOS }, (_, i) => i).find(i => !ocupados.has(i)) ?? null;
      if (asiento === null) throw new ErrorJuego('La mesa está llena');
    }
    const { fichas } = this.config;
    this.jugadores.set(id, { fichas, comprado: fichas, ...previo, id, nombre, avatar, asiento, estado: 'jugando', fallos: 0 });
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

  estaSentado(id) { return ['jugando', 'ausente'].includes(this.jugadores.get(id)?.estado); }

  cambiarAvatar(id, avatar) {
    const j = this.jugadores.get(id);
    const solicitud = this.solicitudes.get(id);
    if (j) j.avatar = avatar;
    if (solicitud) solicitud.avatar = avatar;
    if ((j || solicitud) && !this.cerrada) this.#cambio();
  }

  // Recompra de un jugador (`recompra`): 'decidir' = quedó sin fichas y la mesa espera;
  // 'pedida' = la pidió sin frenar el juego; 'aprobada' = se aplica al terminar su mano.
  pedirRecompra(id) {
    const j = this.#sentado(id);
    if (!this.config.recompras) throw new ErrorJuego('Las recompras están desactivadas');
    if (j.recompra) throw new ErrorJuego('Ya la pediste: falta que el anfitrión la autorice');
    j.recompra = 'pedida';
    this.#cambio();
  }

  /** El jugador decide no recomprar. */
  rechazarRecompra(id) {
    this.#sentado(id).recompra = null;
    this.#programarMano();
    this.#cambio();
  }

  /** El anfitrión decide cuánto: se suma a lo que el jugador tenga. */
  autorizarRecompra(por, id, monto = this.config.fichas) {
    const j = this.#conRecompra(por, id);
    if (!Number.isInteger(monto) || monto < 1 || monto > MAX_FICHAS) throw new ErrorJuego('Esa cantidad no es válida');
    Object.assign(j, { recompra: 'aprobada', montoRecompra: monto });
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
    const monto = j.montoRecompra;
    Object.assign(j, { fichas: j.fichas + monto, comprado: j.comprado + monto, recompra: null, montoRecompra: 0 });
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

  /** Todos se retiraron: el ganador decide si enseña sus cartas. */
  mostrar(id, mostrar) {
    this.#sentado(id);
    if (typeof mostrar !== 'boolean') throw new ErrorJuego('Elige mostrar o no mostrar');
    if (!this.#puedeMostrar(id)) throw new ErrorJuego('Ahora no hay cartas que mostrar');
    const { resultado, comunes, jugadores } = this.mano;
    const { cartas } = jugadores.find(j => j.id === id);
    const mano = mostrar && comunes.length >= 3 ? evaluar([...cartas, ...comunes]) : null;
    this.mano = { ...this.mano, resultado: {
      ...resultado, decidido: true, mostradas: mostrar ? [id] : [], mejores: mano ? { [id]: mano.cartas } : {},
      botes: resultado.botes.map(b => ({ ...b, nombre: mano?.nombre ?? null, detalle: mano?.detalle ?? null })),
    } };
    this.#cambio();
  }
  #puedeMostrar(id) {
    const r = this.mano?.resultado;
    return Boolean(r) && !r.decidido && r.mostradas.length === 0 && r.botes.some(b => b.ganadores.includes(id));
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
    if (this.#sorteo) {
      this.#sorteo.cerrarLista();
      if (this.#sorteo.faltan() > 0) {
        this.#esperandoMano = true;
        this.#ponerReloj(REVELAR_MS, () => { this.#repartir(); this.#cambio(); });
        return;
      }
    }
    this.#repartir();
  }

  #repartir() {
    const jugadores = this.#disponibles();
    this.#esperandoMano = false;
    if (jugadores.length < 2) return;
    this.#pararReloj();
    this.#liberarAsientos();
    this.boton = desdeIzquierda(jugadores, this.boton)[0].asiento;
    this.numero += 1;
    const { chica, grande, ante } = this.config;
    this.mano = iniciarMano({ jugadores, boton: this.boton, ciegas: { chica, grande }, ante, mazo: this.#barajaNueva(jugadores) });
    this.#abrirTurno();
  }

  #abrirSorteo() { this.#sorteo = this.mazoNuevo ? null : new Sorteo(this.id, this.numero + 1); }

  #barajaNueva(jugadores) {
    if (!this.#sorteo) return this.mazoNuevo();
    const orden = desdeIzquierda(jugadores, this.boton).map(({ id, nombre }) => ({ id, nombre }));
    const { mazo, ...registro } = this.#sorteo.barajar(orden);
    this.#sorteo = null;
    this.#registro = registro;
    const { cartas, ...guardar } = this.#registro; // los sellos de las cartas se rehacen con el secreto
    this.alRegistrar(guardar);
    return mazo;
  }

  sellar(id, mano, sello) {
    this.#sentado(id);
    this.#exigirSorteo().sellar(id, mano, sello);
  }
  aportar(id, mano, aporte) {
    this.#sentado(id);
    this.#exigirSorteo().aportar(id, mano, aporte);
    if (this.#sorteo.faltan() > 0 || this.pausada) return;
    this.#repartir();
    this.#cambio();
  }
  #exigirSorteo() {
    if (!this.#sorteo) throw new ErrorJuego('Ese sorteo ya terminó', 409);
    return this.#sorteo;
  }

  /** Lo público de la baraja en juego, para que cada teléfono compruebe sus cartas. */
  sello(id) {
    if (!this.#registro || !this.vista(id).mano) throw new ErrorJuego('No hay una mano que comprobar', 404);
    const { secreto, ...publico } = this.#registro;
    return publico;
  }
  /** La sal de cada carta que esta persona ya puede ver, por su posición en la baraja. */
  #pruebas(id) {
    if (!this.#registro) return {};
    const { orden, secreto } = this.#registro;
    const n = orden.length;
    const visibles = orden.flatMap((o, puesto) => (o.id === id || this.mano.resultado?.mostradas.includes(o.id)
      ? [0, 1].map(v => posicionPropia(puesto, v, n)) : []));
    const comunes = this.mano.comunes.map((_, i) => posicionComun(i, n));
    return Object.fromEntries([...visibles, ...comunes].map(p => [p, salDe(secreto, p)]));
  }
  anotarRevision(id, mano) {
    if (!this.revisiones.some(r => r.mano === mano)) this.revisiones = [...this.revisiones, { mano, pidio: this.#sentado(id).nombre }];
    this.#cambio();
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
    this.#abrirSorteo();
    for (const { id, fichas } of this.mano.jugadores) this.jugadores.get(id).fichas = fichas;
    for (const j of this.jugadores.values()) {
      if (j.recompra === 'aprobada') this.#aplicarRecompra(j);
      if (j.fichas === 0 && j.estado !== 'fuera' && j.asiento !== null && this.config.recompras && this.#enUltimaMano(j.id)) j.recompra = 'decidir';
    }
    // Quien se fue todo dentro sigue a la vista hasta la mano siguiente: sus cartas deciden el bote.
    const { mostradas } = this.mano.resultado;
    for (const j of this.jugadores.values()) if (j.estado === 'fuera' && !mostradas.includes(j.id)) j.asiento = null;
    this.#programarMano(this.config.pausa * 1000);
  }

  #programarMano(espera = REANUDAR_MS) {
    const listo = this.iniciada && !this.pausada && !this.#manoActiva()
      && this.#esperandoRecompra().length === 0 && this.#disponibles().length >= 2;
    if (!listo || (this.#esperandoMano && this.#temporizador)) return;
    this.#esperandoMano = true;
    this.#ponerReloj(espera, () => { this.#nuevaMano(); this.#cambio(); });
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
      ...(soyAnfitrion ? { solicitudes: [...this.solicitudes].map(([sid, s]) => ({ id: sid, nombre: s.nombre })), recompras: this.#recompras() } : {}),
    };
    if (this.cerrada || (!dentro && !soyAnfitrion)) return base;
    const activa = this.#manoActiva();
    return {
      ...base, config: this.config, iniciada: this.iniciada, pausada: this.pausada,
      jugadores: [...this.jugadores.values()].filter(x => x.asiento !== null)
        .sort((a, b) => a.asiento - b.asiento).map(x => this.#vistaJugador(x, id)),
      mano: this.mano && {
        numero: this.numero, fase: this.mano.fase, comunes: this.mano.comunes, turno: this.mano.turno,
        bote: this.mano.resultado ? this.mano.resultado.botes.reduce((s, b) => s + b.monto, 0) : this.mano.jugadores.reduce((s, x) => s + x.total, 0), resultado: this.mano.resultado,
        codigo: this.#registro?.codigo ?? null, pruebas: this.#pruebas(id),
      },
      sorteo: dentro && !activa ? this.#sorteo?.vista() ?? null : null,
      revisiones: this.revisiones,
      turnoId: activa ? this.turnoId : null,
      segundosRestantes: activa ? Math.ceil((this.pausada ? this.#restante : Math.max(0, this.#limite - Date.now())) / 1000) : null,
      legales: activa && !this.pausada ? accionesLegales(this.mano, id) : null,
      proximaEn: !activa && this.#esperandoMano && this.#temporizador ? Math.ceil((this.#limite - Date.now()) / 1000) : null,
      puedeMostrar: this.#puedeMostrar(id),
      esperandoRecompra: this.#esperandoRecompra().map(x => x.nombre),
      reacciones: this.#reaccionesVivas().map(r => ({ id: r.id, emoji: r.emoji, n: r.hasta })),
    };
  }

  #recompras() {
    return [...this.jugadores.values()].filter(j => ['decidir', 'pedida'].includes(j.recompra))
      .map(j => ({ id: j.id, nombre: j.nombre, monto: this.config.fichas, espera: j.recompra === 'decidir' }));
  }

  #vistaJugador(x, paraId) {
    const m = this.mano?.jugadores.find(k => k.id === x.id);
    const visibles = m && (x.id === paraId || this.mano.resultado?.mostradas.includes(x.id));
    return {
      id: x.id, nombre: x.nombre, avatar: x.avatar ?? null, asiento: x.asiento, estado: x.estado, recompra: x.recompra ?? null,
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
