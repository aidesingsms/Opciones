// Cuándo llega cada carta a la mesa y cuándo se anuncia el resultado. Solo tiempos: no toca la página.
const ENTRE_CARTAS_MS = 140;
const ENTRE_COMUNES_MS = 220;
const ENTRE_CALLES_MS = 1100;    // suspenso cuando todos van con todo
const SALIDA_MS = 400;           // deja ver primero la última apuesta
const ANTES_DEL_RESULTADO_MS = 700;

/** Orden en que se reparte: desde la izquierda del botón. */
export function ordenDeReparto(jugadores) {
  const enMano = jugadores.filter(j => j.enMano).sort((a, b) => a.asiento - b.asiento);
  const boton = jugadores.find(j => j.esBoton)?.asiento ?? -1;
  return [...enMano.filter(j => j.asiento > boton), ...enMano.filter(j => j.asiento <= boton)].map(j => j.id);
}

/**
 * Compara la vista anterior con la nueva.
 * @returns {{ llegadas: Map<string, number>, resultado: number }} instantes en ms, contando desde `ahora`.
 */
export function planear(antes, vista, previo, ahora) {
  const mano = vista.mano;
  // Al entrar o recargar todo aparece puesto: no hay nada que repartir otra vez.
  if (!antes?.jugadores || !mano) return { llegadas: new Map(), resultado: 0 };
  const esNueva = antes.mano?.numero !== mano.numero;
  const llegadas = new Map(esNueva ? [] : previo.llegadas);
  let cuando = Math.max(ahora + SALIDA_MS, ...llegadas.values());
  if (esNueva) {
    const orden = ordenDeReparto(vista.jugadores);
    for (const vuelta of [0, 1]) for (const id of orden) { llegadas.set(`${id}-${vuelta}`, cuando); cuando += ENTRE_CARTAS_MS; }
  }
  const yaEstaban = esNueva ? 0 : antes.mano.comunes.length;
  for (let i = yaEstaban; i < mano.comunes.length; i++) {
    if (i >= 3 && i > yaEstaban) cuando += ENTRE_CALLES_MS;
    llegadas.set(`c${i}`, cuando);
    cuando += ENTRE_COMUNES_MS;
  }
  if (!mano.resultado) return { llegadas, resultado: 0 };
  if (!esNueva && antes.mano.resultado) return { llegadas, resultado: previo.resultado };
  const hayNuevas = mano.comunes.length > yaEstaban;
  return { llegadas, resultado: hayNuevas ? cuando + ANTES_DEL_RESULTADO_MS : ahora };
}
