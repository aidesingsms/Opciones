// Voz de la mesa: pases para entrar a la sala de LiveKit y control de quién sigue en ella.
import { createHmac } from 'node:crypto';

const PASE_SEGUNDOS = 120;
const LIMITE_MS = 3000;
const MIN_SECRETO = 32;
const codificar = datos => Buffer.from(JSON.stringify(datos)).toString('base64url');

/** Devuelve null si no hay clave configurada: el poker funciona igual, sin voz. */
export function crearVoz({ clave, secreto, url, api, buscar = fetch, ahora = Date.now }) {
  if (!secreto || secreto.length < MIN_SECRETO) return null;

  function firmar(permisos, quien = {}) {
    const t = Math.floor(ahora() / 1000);
    const cuerpo = `${codificar({ alg: 'HS256', typ: 'JWT' })}.${codificar({ iss: clave, ...quien, nbf: t, exp: t + PASE_SEGUNDOS, video: permisos })}`;
    return `${cuerpo}.${createHmac('sha256', secreto).update(cuerpo).digest('base64url')}`;
  }

  /** Nunca rechaza: una falla de voz no debe afectar el juego. */
  async function llamar(metodo, datos, permisos) {
    try {
      const r = await buscar(`${api}/twirp/livekit.RoomService/${metodo}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${firmar(permisos)}` },
        body: JSON.stringify(datos), signal: AbortSignal.timeout(LIMITE_MS),
      });
      if (!r.ok && r.status !== 404) throw new Error(`respondió ${r.status}`); // 404: ya no estaba
    } catch (error) {
      console.error(`Voz: ${metodo} falló:`, error.message);
    }
  }

  return {
    url,
    pase: (sala, { id, nombre }) => firmar({
      room: sala, roomJoin: true, canPublish: true, canPublishSources: ['microphone'], canPublishData: false, canSubscribe: true,
    }, { sub: id, name: nombre }),
    sacar: (sala, id) => llamar('RemoveParticipant', { room: sala, identity: id }, { roomAdmin: true, room: sala }),
    cerrar: sala => llamar('DeleteRoom', { room: sala }, { roomCreate: true }),
  };
}
