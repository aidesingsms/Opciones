// Las mesas abiertas: cuántas caben, de quién es cada una y quién está sentado dónde.
import { randomBytes } from 'node:crypto';
import { ErrorJuego } from './errores.js';
import { Mesa } from './mesa.js';

const MAX_MESAS = 3;
const ABANDONO_MS = 12 * 3_600_000;
const VER_RESULTADO_MS = 3_600_000; // una mesa cerrada se conserva un rato para que todos vean la tabla

export class Salon {
  #mesas = new Map(); // id → { mesa, actividad }

  constructor({ almacen, voz, difundir }) {
    Object.assign(this, { almacen, voz, difundir });
    for (const datos of almacen.mesasAbiertas()) this.#agregar(Mesa.restaurar(datos, this.#opciones(datos.id)));
  }

  #opciones(id) {
    return {
      alCambiar: () => {
        const m = this.#mesas.get(id);
        if (!m) return;
        m.actividad = Date.now();
        this.difundir(m.mesa);
      },
      alRegistrar: registro => {
        try { this.almacen.registrarMano(id, registro); } catch (error) { console.error('No se pudo guardar el registro de la mano:', error.message); }
      },
      alGuardar: datos => {
        try { this.almacen.guardarMesa(datos); } catch (error) { console.error('No se pudo guardar la mesa:', error.message); }
      },
    };
  }
  #agregar(mesa) { this.#mesas.set(mesa.id, { mesa, actividad: Date.now() }); }
  #abiertas() { return [...this.#mesas.values()].map(m => m.mesa).filter(m => !m.cerrada); }

  obtener(id) {
    const m = this.#mesas.get(id);
    if (!m) throw new ErrorJuego('Esa mesa no existe o ya terminó', 404);
    return m.mesa;
  }

  /** Mesas propias o en las que participa; nunca las ajenas, ni para el dueño. */
  mesasDe(usuarioId) {
    return this.#abiertas().map(m => ({ m, v: m.vista(usuarioId) })).filter(({ v }) => v.soyAnfitrion || v.yo !== 'sin asiento')
      .map(({ m, v }) => ({ id: m.id, anfitrion: v.anfitrion, mia: v.soyAnfitrion }));
  }

  /** Cada persona juega en una sola mesa: así nadie frena a los demás ni mezcla llamadas. */
  exigirLibre(usuarioId, menosEsta, mensaje) {
    const otra = this.#abiertas().find(m => m.id !== menosEsta && m.estaSentado(usuarioId));
    if (otra) throw new ErrorJuego(mensaje, 409);
  }

  crear(usuario, config) {
    if (!usuario.esAnfitrion) throw new ErrorJuego('Solo un anfitrión puede crear mesas', 403);
    const abiertas = this.#abiertas();
    if (abiertas.some(m => m.anfitrion.id === usuario.id)) throw new ErrorJuego('Ya tienes una mesa abierta', 409);
    this.exigirLibre(usuario.id, null, 'Primero levántate de la mesa en la que estás');
    if (abiertas.length >= MAX_MESAS) throw new ErrorJuego(`Ya hay ${MAX_MESAS} mesas abiertas. Espera a que termine una`, 409);
    const id = randomBytes(9).toString('base64url');
    const mesa = new Mesa({ ...this.#opciones(id), id, anfitrion: { id: usuario.id, nombre: usuario.nombre, avatar: usuario.avatar }, config });
    this.#agregar(mesa);
    this.almacen.guardarMesa(mesa.datos());
    return id;
  }

  cerrar(mesa, por) {
    const tabla = mesa.cerrar(por);
    this.voz?.cerrar(mesa.id);
    this.almacen.cerrarNoche(mesa.id, mesa.numero > 0 ? tabla : []); // sin manos jugadas no hay noche que recordar
  }

  pedirRevision(mesa, usuarioId, mano) {
    if (mesa.cerrada) throw new ErrorJuego('La noche ya terminó: la revisión se pide mientras se juega', 409);
    this.almacen.pedirRevision(mesa.id, mano, usuarioId);
    mesa.anotarRevision(usuarioId, mano);
  }

  cambiarAvatar(usuarioId, avatar) { for (const m of this.#abiertas()) m.cambiarAvatar(usuarioId, avatar); }

  /** Cierra las mesas olvidadas y suelta las que ya terminaron. */
  cerrarAbandonadas(ahora = Date.now()) {
    for (const [id, { mesa, actividad }] of this.#mesas) {
      if (mesa.cerrada) { if (ahora - actividad > VER_RESULTADO_MS) this.#mesas.delete(id); }
      else if (ahora - actividad > ABANDONO_MS) {
        try { this.cerrar(mesa, mesa.anfitrion.id); } catch (error) { console.error('No se pudo cerrar una mesa olvidada:', error.message); }
      }
    }
  }

  detener() { for (const { mesa } of this.#mesas.values()) mesa.detener(); }
}
