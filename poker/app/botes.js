// Botes principal y laterales, y su reparto.
import { evaluar, comparar } from './evaluador.js';

/** Devuelve al que más puso la parte que nadie igualó. */
function parteSinIgualar(jugadores) {
  const [mayor, segundo] = [...jugadores].sort((a, b) => b.total - a.total);
  if (mayor.retirado || mayor.total === segundo.total) return null;
  return { id: mayor.id, monto: mayor.total - segundo.total };
}

export function calcularBotes(jugadores) {
  const devolver = parteSinIgualar(jugadores);
  const totales = jugadores.map(j => ({ ...j, total: j.total - (devolver?.id === j.id ? devolver.monto : 0) }));
  const niveles = [...new Set(totales.filter(j => !j.retirado).map(j => j.total))].sort((a, b) => a - b);
  const botes = niveles.map((nivel, i) => {
    const previo = niveles[i - 1] ?? 0;
    // El último nivel absorbe lo que dejó de más quien se retiró.
    const tope = i === niveles.length - 1 ? Infinity : nivel;
    return {
      monto: totales.reduce((s, j) => s + Math.max(0, Math.min(j.total, tope) - previo), 0),
      aspirantes: totales.filter(j => !j.retirado && j.total >= nivel).map(j => j.id),
    };
  }).filter(b => b.monto > 0);
  return { botes, devolver };
}

/**
 * Reparte los botes. `orden` son los jugadores desde la izquierda del botón.
 * @returns {{premios: Map<string, number>, resultado: object}}
 */
export function repartir(orden, comunes) {
  const { botes, devolver } = calcularBotes(orden);
  const premios = new Map(orden.map(j => [j.id, 0]));
  if (devolver) premios.set(devolver.id, devolver.monto);
  const finalistas = orden.filter(j => !j.retirado);
  const seMuestran = finalistas.length > 1;
  const manos = new Map(seMuestran ? finalistas.map(j => [j.id, evaluar([...j.cartas, ...comunes])]) : []);

  const repartidos = botes.map(({ monto, aspirantes }) => {
    let ganadores = aspirantes;
    if (seMuestran) {
      const mejor = aspirantes.map(id => manos.get(id)).reduce((a, b) => (comparar(b, a) > 0 ? b : a));
      ganadores = aspirantes.filter(id => comparar(manos.get(id), mejor) === 0);
    }
    const parte = Math.floor(monto / ganadores.length);
    const sobrantes = monto % ganadores.length;
    ganadores.forEach((id, i) => premios.set(id, premios.get(id) + parte + (i < sobrantes ? 1 : 0)));
    return { monto, ganadores, nombre: manos.get(ganadores[0])?.nombre ?? null, detalle: manos.get(ganadores[0])?.detalle ?? null };
  });
  const ganadores = seMuestran ? [...new Set(repartidos.flatMap(b => b.ganadores))] : [];
  const mejores = Object.fromEntries(ganadores.map(id => [id, manos.get(id).cartas]));
  return { premios, resultado: { botes: repartidos, mostradas: seMuestran ? finalistas.map(j => j.id) : [], mejores } };
}
