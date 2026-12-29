// Vigila la baraja desde el teléfono: aporta azar y comprueba cada carta que se puede ver. No confía en lo que dice la app.
import { ordenDeReparto } from './reparto.js';
import { codigoCorto, codigoDe, posicionComun, posicionPropia, sellarAporte, sellarCarta } from './sello.js';

const azar = () => [...crypto.getRandomValues(new Uint8Array(32))].map(b => b.toString(16).padStart(2, '0')).join('');

/**
 * Estados: pendiente, verificada, alerta. `motivo` explica la alerta; `aporte` dice si mi azar entró en esta mano.
 * @param {{ordenar: Function, pedirSello: Function, guardar: Function, alCambiar: Function}} opciones
 */
export function crearVerificador({ ordenar, pedirSello, guardar, alCambiar }) {
  let mio = null;     // mi azar para la próxima mano: { mano, selloSecreto, aporte, sello, sellos, revelado }
  let actual = null;  // la mano en juego: { mano, codigo, sello }
  let vistas = new Set();
  let cola = Promise.resolve();
  const v = { estado: 'pendiente', motivo: '', aporte: false, codigo: '', mano: null, comprobadas: 0, recibir };

  function poner(estado, motivo = '') {
    if (v.estado === 'alerta' && v.mano === actual?.mano) return; // una alerta no se borra en la misma mano
    if (v.estado === estado && v.motivo === motivo) return;
    Object.assign(v, { estado, motivo });
    alCambiar();
  }

  function recibir(vista) {
    cola = cola.then(() => procesar(vista)).catch(error => console.error('Verificador:', error));
    return cola;
  }
  async function procesar(vista) {
    if (vista.sorteo) await participar(vista.sorteo, vista);
    if (vista.mano?.codigo) await comprobar(vista);
  }

  async function participar(s, { id: mesa, miId }) {
    if (s.fase === 'sellando') {
      if (mio?.mano === s.mano && mio.selloSecreto === s.selloSecreto) return;
      if (mio?.mano === s.mano && mio.revelado) poner('alerta', 'Se repitió el sorteo de esta mano después de que tu teléfono reveló su azar');
      const aporte = azar();
      mio = { mano: s.mano, selloSecreto: s.selloSecreto, aporte, sello: sellarAporte(mesa, s.mano, miId, aporte), sellos: null, revelado: false };
      try { await ordenar('sellar', { mano: s.mano, sello: mio.sello }); } catch { mio = null; } // se intenta otra vez con el próximo aviso
      return;
    }
    // Solo revelo si la lista cerrada trae mi sello y el secreto sigue siendo el que vi antes de sellar.
    if (mio?.mano !== s.mano || mio.revelado || mio.selloSecreto !== s.selloSecreto || s.sellos[miId] !== mio.sello) return;
    Object.assign(mio, { sellos: s.sellos, revelado: true });
    await ordenar('aportar', { mano: s.mano, aporte: mio.aporte }).catch(() => {}); // si llega tarde, la mano lo dirá
  }

  async function comprobar(vista) {
    const { numero, codigo } = vista.mano;
    if (actual?.mano !== numero) {
      actual = { mano: numero, codigo, sello: null };
      vistas = new Set();
      Object.assign(v, { estado: 'pendiente', motivo: '', aporte: false, codigo: codigoCorto(codigo), mano: numero, comprobadas: 0 });
      alCambiar();
    }
    if (codigo !== actual.codigo) { poner('alerta', 'La baraja sellada cambió a mitad de la mano'); return; }
    if (!actual.sello) {
      let sello;
      try { sello = await pedirSello(); } catch { return; } // sin red no se acusa a nadie: se reintenta con el próximo aviso
      if (sello.mano !== numero) return;
      const problema = problemaDelSello(sello, vista);
      if (problema) { poner('alerta', problema); return; }
      actual.sello = sello;
      v.aporte = Boolean(sello.aportes.find(a => a.id === vista.miId)?.aporte);
      guardar(numero, codigo);
    }
    if (!comprobarCartas(vista)) { poner('alerta', 'Una carta no coincide con la baraja sellada antes de repartir'); return; }
    v.comprobadas = vistas.size;
    poner('verificada');
  }

  function problemaDelSello(s, vista) {
    const mesa = vista.id;
    if (s.cartas.length !== 52 || s.codigo !== vista.mano.codigo || codigoDe({ mesa, ...s }) !== s.codigo) return 'El código de la mano no corresponde a su baraja sellada';
    if (s.aportes.some(a => a.aporte && sellarAporte(mesa, s.mano, a.id, a.aporte) !== a.sello)) return 'El azar de un jugador no coincide con su sello';
    const presentes = ordenDeReparto(vista.jugadores);
    const segunSello = s.orden.map(o => o.id).filter(id => presentes.includes(id));
    if (segunSello.join() !== presentes.join()) return 'El orden de reparto no es el de la mesa';
    if (mio?.mano !== s.mano) return null; // entré con la mano empezada
    if (s.selloSecreto !== mio.selloSecreto) return 'La app cambió su número secreto después de sellarlo';
    const lista = Object.fromEntries(s.aportes.map(a => [a.id, a.sello]));
    const completa = !mio.sellos || (Object.keys(mio.sellos).length === s.aportes.length && Object.entries(mio.sellos).every(([id, x]) => lista[id] === x));
    const propio = s.aportes.find(a => a.id === vista.miId)?.aporte;
    if (!completa || (propio && propio !== mio.aporte)) return 'No se usó el azar que sellaron los teléfonos';
    return null;
  }

  function comprobarCartas({ mano, jugadores }) {
    const { orden, cartas } = actual.sello;
    const n = orden.length;
    const aLaVista = mano.comunes.map((c, i) => [posicionComun(i, n), c]);
    for (const j of jugadores) {
      if (!j.cartas) continue;
      const puesto = orden.findIndex(o => o.id === j.id);
      if (puesto < 0) return false;
      j.cartas.forEach((c, vuelta) => aLaVista.push([posicionPropia(puesto, vuelta, n), c]));
    }
    for (const [p, carta] of aLaVista) {
      if (!mano.pruebas[p] || sellarCarta(p, carta, mano.pruebas[p]) !== cartas[p]) return false;
      vistas.add(p);
    }
    return true;
  }

  return v;
}
