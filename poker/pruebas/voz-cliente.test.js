import { test, beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { setTimeout as esperar } from 'node:timers/promises';
import { crearVozCliente } from '../app/publico/voz.js';

// Sala de mentira con el comportamiento observado en livekit-client 2.26.3.
let salas, permiso;
class SalaFalsa extends EventEmitter {
  constructor() {
    super();
    salas.push(this);
    this.canPlaybackAudio = true;
    this.pista = null;
    const sala = this;
    this.localParticipant = {
      get isMicrophoneEnabled() { return Boolean(sala.pista && !sala.pista.isMuted); },
      async setMicrophoneEnabled(v) {
        if (!v) { if (sala.pista) sala.pista.isMuted = true; return; }
        await permiso();
        sala.pista = { isMuted: false, mediaStreamTrack: { readyState: 'live' }, async restartTrack() { this.mediaStreamTrack.readyState = 'live'; } };
      },
      getTrackPublication: () => (sala.pista ? { track: sala.pista } : undefined),
    };
  }
  async connect() {}
  async disconnect() { this.cerrada = true; }
}
const LK = {
  Room: SalaFalsa, AudioPresets: { speech: {} }, Track: { Kind: { Audio: 'audio' } }, DisconnectReason: { DUPLICATE_IDENTITY: 2 },
  RoomEvent: Object.fromEntries(['TrackSubscribed', 'TrackUnsubscribed', 'ActiveSpeakersChanged', 'AudioPlaybackStatusChanged',
    'Disconnected', 'Reconnecting', 'Reconnected', 'TrackMuted', 'TrackUnmuted'].map(n => [n, n])),
};
let guardado, abiertas;
function crear(extra = {}) {
  const voz = crearVozCliente({ pedirPase: async () => ({ url: 'ws://x', pase: 'p' }), alCambiar() {}, cargar: async () => LK,
    memoria: { leer: () => guardado, guardar: v => { guardado = v; } }, ...extra });
  abiertas.push(voz);
  return voz;
}
const micro = () => salas.at(-1).localParticipant.isMicrophoneEnabled;
beforeEach(() => { salas = []; abiertas = []; permiso = async () => {}; guardado = false; globalThis.document = { hidden: false }; });
afterEach(() => { for (const v of abiertas) v.actualizar(false); });

test('entra con el micrófono abierto', async () => {
  const voz = crear();
  voz.actualizar(true); await esperar(5);
  assert.deepEqual([voz.estado, micro()], ['abierta', true]);
});
test('silenciado y recarga: sigue silenciado', async () => {
  const voz = crear();
  voz.actualizar(true); await esperar(5);
  await voz.alternarMicrofono();
  assert.deepEqual([voz.estado, micro()], ['silenciada', false]);
  const otra = crear(); // página nueva, misma memoria
  otra.actualizar(true); await esperar(5);
  assert.deepEqual([otra.estado, micro()], ['silenciada', false]);
});
test('toques mientras se espera el permiso no se acumulan ni mienten', async () => {
  guardado = true;
  const voz = crear();
  voz.actualizar(true); await esperar(5);
  permiso = () => esperar(30);
  const primero = voz.alternarMicrofono();
  assert.equal(voz.estado, 'conectando');
  await voz.alternarMicrofono(); // segundo toque: se ignora
  await primero;
  assert.deepEqual([voz.estado, micro()], ['abierta', true]);
});
test('salir mientras se espera el permiso no deja el micrófono abierto', async () => {
  permiso = () => esperar(30);
  const voz = crear();
  voz.actualizar(true); await esperar(5);
  voz.actualizar(false); await esperar(50);
  assert.deepEqual([voz.estado, micro(), salas[0].cerrada], ['fuera', false, true]);
});
test('si la librería silencia sola (llamada entrante) se ve, y al volver se reabre', async () => {
  const voz = crear();
  voz.actualizar(true); await esperar(5);
  const [sala] = salas;
  sala.pista.isMuted = true; sala.pista.mediaStreamTrack.readyState = 'ended';
  sala.emit('TrackMuted');
  assert.equal(voz.estado, 'solo-escucha');
  await voz.volver();
  assert.deepEqual([voz.estado, micro()], ['abierta', true]);
});
test('volver a primer plano no abre el micrófono de quien se silenció', async () => {
  guardado = true;
  const voz = crear();
  voz.actualizar(true); await esperar(5);
  await voz.volver();
  assert.deepEqual([voz.estado, micro()], ['silenciada', false]);
});
test('sin permiso: escucha, y avisa que no se pudo', async () => {
  permiso = async () => { throw new Error('no'); };
  const voz = crear();
  voz.actualizar(true); await esperar(5);
  assert.equal(voz.estado, 'solo-escucha');
  assert.equal(await voz.alternarMicrofono(), false);
  assert.equal(voz.estado, 'solo-escucha');
});
test('si el pase no llega, no se queda conectando', async () => {
  const voz = crear({ pedirPase: () => new Promise(() => {}), limiteMs: 20 });
  voz.actualizar(true); await esperar(40);
  assert.equal(voz.estado, 'fallo');
});
