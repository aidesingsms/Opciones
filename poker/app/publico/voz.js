// La llamada de la mesa. Nunca lanza errores hacia el juego: solo cambia de estado.
const LIBRERIA = '/livekit-client-2.26.3.js';
const REINTENTOS_MS = [2000, 5000, 15000, 30000];
const RECONEXION_MS = 15_000; // lo que insiste la librería antes de empezar de cero con un pase nuevo
const CADA_MS = 1000;

let libreria;
function cargarLibreria() {
  libreria ??= import(LIBRERIA).then(() => globalThis.LivekitClient)
    .catch(error => { libreria = null; throw error; });
  return libreria;
}

/**
 * Estados: fuera, conectando, abierta, silenciada, solo-escucha, sin-sonido, otra-pestana, fallo.
 * @param {{pedirPase: () => Promise<{url: string, pase: string}>, alCambiar: () => void}} opciones
 */
export function crearVozCliente({ pedirPase, alCambiar }) {
  let deseada = false;     // la mesa dice que debo estar en la llamada
  let silencio = false;    // lo elegí yo: se respeta al reconectar
  let sinMicrofono = false;
  let sala = null;
  let vuelta = 0;          // cada intento invalida a los anteriores
  let fallos = 0;
  let relojReintento;
  const voz = { estado: 'fuera', hablando: new Set(), prepararMicrofono, actualizar, alternarMicrofono, reintentar, volver };

  function poner(estado) {
    if (voz.estado === estado) return;
    voz.estado = estado;
    alCambiar();
  }
  function ponerSegunSala() {
    if (!sala.canPlaybackAudio) poner('sin-sonido');
    else if (silencio) poner('silenciada');
    else poner(sinMicrofono ? 'solo-escucha' : 'abierta');
  }

  /** Pide el permiso con un toque del jugador; la llamada usará el micrófono después. */
  async function prepararMicrofono() {
    try {
      const flujo = await navigator.mediaDevices.getUserMedia({ audio: true });
      for (const pista of flujo.getTracks()) pista.stop();
    } catch { /* sin permiso igual se juega y se escucha */ }
  }

  function actualizar(debeEstar) {
    if (debeEstar === deseada) return;
    deseada = debeEstar;
    if (deseada) { fallos = 0; conectar(); } else salir('fuera');
  }

  function salir(estado) {
    vuelta += 1;
    clearTimeout(relojReintento);
    const anterior = sala;
    sala = null;
    voz.hablando = new Set();
    anterior?.disconnect().catch(() => {});
    poner(estado);
    alCambiar();
  }

  function falló() {
    salir('fallo');
    const espera = REINTENTOS_MS[Math.min(fallos, REINTENTOS_MS.length - 1)];
    fallos += 1;
    relojReintento = setTimeout(() => { if (deseada && !document.hidden) conectar('fallo'); }, espera);
  }

  /** Los reintentos automáticos conservan a la vista el botón para unirse. */
  async function conectar(mientras = 'conectando') {
    salir(mientras);
    const mia = vuelta;
    let nueva;
    try {
      const [LK, { url, pase }] = await Promise.all([cargarLibreria(), pedirPase()]);
      if (mia !== vuelta) return;
      nueva = new LK.Room({
        reconnectPolicy: { nextRetryDelayInMs: ({ elapsedMs }) => (elapsedMs > RECONEXION_MS ? null : CADA_MS) },
        audioCaptureDefaults: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        publishDefaults: { audioPreset: LK.AudioPresets.speech, dtx: true, red: true },
      });
      escuchar(LK, nueva, () => mia === vuelta);
      await nueva.connect(url, pase);
    } catch {
      nueva?.disconnect().catch(() => {});
      if (mia === vuelta) falló();
      return;
    }
    if (mia !== vuelta) { nueva.disconnect().catch(() => {}); return; }
    sala = nueva;
    fallos = 0;
    if (!silencio) await abrirMicrofono();
    if (mia === vuelta) ponerSegunSala();
  }

  function escuchar(LK, nueva, vigente) {
    const { RoomEvent, DisconnectReason, Track } = LK;
    nueva.on(RoomEvent.TrackSubscribed, pista => {
      if (pista.kind === Track.Kind.Audio) document.body.append(pista.attach());
    });
    nueva.on(RoomEvent.TrackUnsubscribed, pista => { for (const nodo of pista.detach()) nodo.remove(); });
    nueva.on(RoomEvent.ActiveSpeakersChanged, quienes => {
      if (!vigente()) return;
      voz.hablando = new Set(quienes.map(p => p.identity));
      alCambiar();
    });
    nueva.on(RoomEvent.AudioPlaybackStatusChanged, () => { if (vigente() && sala) ponerSegunSala(); });
    nueva.on(RoomEvent.Reconnecting, () => { if (vigente() && sala) poner('conectando'); });
    nueva.on(RoomEvent.Reconnected, () => { if (vigente() && sala) ponerSegunSala(); });
    nueva.on(RoomEvent.Disconnected, motivo => {
      if (!vigente() || !sala) return;
      if (motivo === DisconnectReason.DUPLICATE_IDENTITY) salir('otra-pestana');
      else falló();
    });
  }

  async function abrirMicrofono() {
    try {
      await sala.localParticipant.setMicrophoneEnabled(true);
      sinMicrofono = false;
    } catch { sinMicrofono = true; }
  }

  /** @returns {Promise<boolean>} false si el navegador no dio el micrófono. */
  async function alternarMicrofono() {
    if (!sala) return true;
    const actual = sala;
    if (silencio || sinMicrofono) {
      silencio = false;
      await abrirMicrofono();
    } else {
      silencio = true;
      await actual.localParticipant.setMicrophoneEnabled(false).catch(() => {});
    }
    if (sala === actual) ponerSegunSala();
    return !sinMicrofono;
  }

  /** Toque del jugador: activa el sonido bloqueado o vuelve a entrar. */
  async function reintentar() {
    if (voz.estado === 'sin-sonido' && sala) {
      await sala.startAudio().catch(() => {});
      if (sala) ponerSegunSala();
    } else if (deseada) { fallos = 0; conectar(); }
  }

  /** La página volvió a primer plano. */
  async function volver() {
    if (!deseada) return;
    if (voz.estado === 'fallo') { conectar(); return; }
    const pista = sala?.localParticipant.getTrackPublication('microphone')?.track;
    if (pista && !silencio && pista.mediaStreamTrack.readyState === 'ended') await pista.restartTrack().catch(() => falló());
  }

  return voz;
}
