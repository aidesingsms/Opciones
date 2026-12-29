// El sorteo de una mano: la app sella su secreto, los teléfonos sellan y luego revelan su azar.
import { randomBytes } from 'node:crypto';
import { ErrorJuego } from './errores.js';
import { esHex, sellarAporte, sellarBaraja, sellarSecreto } from './publico/sello.js';

export class Sorteo {
  #secreto = randomBytes(32).toString('hex');
  #sellos = new Map();
  #aportes = new Map();
  #cerrada = false;

  constructor(mesa, mano) {
    Object.assign(this, { mesa, mano });
    this.selloSecreto = sellarSecreto(mesa, mano, this.#secreto);
  }

  #exigirMano(mano) { if (mano !== this.mano) throw new ErrorJuego('Ese sorteo es de otra mano', 409); }

  sellar(id, mano, sello) {
    this.#exigirMano(mano);
    if (this.#cerrada) throw new ErrorJuego('El sorteo ya se cerró', 409);
    if (!esHex(sello)) throw new ErrorJuego('Ese sello no es válido');
    this.#sellos.set(id, sello);
  }
  /** Desde aquí nadie más entra: ya se pueden ver los sellos y revelar. */
  cerrarLista() { this.#cerrada = true; }
  faltan() { return this.#sellos.size - this.#aportes.size; }

  aportar(id, mano, aporte) {
    this.#exigirMano(mano);
    if (!this.#cerrada || !this.#sellos.has(id) || this.#aportes.has(id)) throw new ErrorJuego('Ahora no toca revelar', 409);
    if (!esHex(aporte) || sellarAporte(this.mesa, mano, id, aporte) !== this.#sellos.get(id)) throw new ErrorJuego('Eso no coincide con tu sello');
    this.#aportes.set(id, aporte);
  }

  vista() {
    const { mano, selloSecreto } = this;
    return this.#cerrada ? { mano, selloSecreto, fase: 'revelando', sellos: Object.fromEntries(this.#sellos) } : { mano, selloSecreto, fase: 'sellando' };
  }

  /** Baraja con todo lo revelado. `secreto` no debe salir del servidor hasta terminar la noche. */
  barajar(orden) {
    const { mesa, mano } = this;
    const aportes = [...this.#sellos].map(([id, sello]) => ({ id, sello, aporte: this.#aportes.get(id) ?? null }));
    return { mano, secreto: this.#secreto, aportes, orden, ...sellarBaraja({ mesa, mano, secreto: this.#secreto, aportes, orden }) };
  }
}
