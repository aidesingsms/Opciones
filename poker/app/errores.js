/** Error causado por lo que pidió el jugador: su texto se le puede mostrar. */
export class ErrorJuego extends Error {
  constructor(mensaje, estado = 400) {
    super(mensaje);
    this.estado = estado;
  }
}
