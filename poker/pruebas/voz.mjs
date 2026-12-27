// Prueba de la voz con un LiveKit temporal y micrófonos simulados. Uso: node poker/pruebas/voz.mjs [carpeta-capturas]
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { crearVoz } from '../app/voz.js';
import { preparar, PAUSA_DEDO } from './navegador.js';

const NOMBRE = 'poker-voz-prueba';
const docker = (...a) => execFileSync('docker', a, { encoding: 'utf8' }).trim();
const secreto = randomBytes(32).toString('hex');
const capturas = process.argv[2];
docker('run', '-d', '--rm', '--name', NOMBRE, '-e', `LIVEKIT_KEYS=poker: ${secreto}`, '-v', `${new URL('../voz.yaml', import.meta.url).pathname}:/voz.yaml:ro`,
  'livekit/livekit-server:v1.14.1', '--config', '/voz.yaml');
const ip = docker('inspect', '-f', '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}', NOMBRE);
const voz = crearVoz({ clave: 'poker', secreto, url: `ws://${ip}:7880`, api: `http://${ip}:7880` });

/** WAV con algo parecido a una voz: 1.5 s de sílabas y 1.5 s de silencio. */
function vozSimulada() {
  const hz = 48000, n = hz * 3, wav = Buffer.alloc(44 + n * 2);
  wav.write('RIFF', 0); wav.writeUInt32LE(36 + n * 2, 4); wav.write('WAVEfmt ', 8); wav.writeUInt32LE(16, 16);
  wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22); wav.writeUInt32LE(hz, 24); wav.writeUInt32LE(hz * 2, 28);
  wav.writeUInt16LE(2, 32); wav.writeUInt16LE(16, 34); wav.write('data', 36); wav.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < hz * 1.5; i++) {
    const t = i / hz, tono = 140 + 25 * Math.sin(2 * Math.PI * 1.3 * t);
    let v = 0;
    for (let k = 1; k <= 12; k++) v += Math.sin(2 * Math.PI * tono * k * t) / k;
    wav.writeInt16LE(Math.round(9000 * v * Math.sin(2 * Math.PI * 2 * t) ** 2), 44 + i * 2);
  }
  const ruta = join(mkdtempSync(join(tmpdir(), 'poker-voz-')), 'voz.wav');
  writeFileSync(ruta, wav);
  return ruta;
}
const { entrar, cerrar, errores } = await preparar({ puerto: 8932, voz,
  args: [`--use-file-for-fake-audio-capture=${vozSimulada()}`, '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] });

// Anota conexiones y micrófonos para medir el audio de verdad.
const espiar = () => {
  window.pcs = []; window.micros = [];
  const Original = RTCPeerConnection;
  window.RTCPeerConnection = class extends Original { constructor(...a) { super(...a); window.pcs.push(this); } };
  const pedir = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia = async c => { const s = await pedir(c); window.micros.push(...s.getTracks()); return s; };
};
const sinMicro = () => { navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('no', 'NotAllowedError'); }; };
const energia = p => p.evaluate(async () => {
  let total = 0;
  for (const pc of window.pcs) for (const r of (await pc.getStats()).values()) if (r.type === 'inbound-rtp') total += r.totalAudioEnergy ?? 0;
  return total;
});
async function seOye(p) {
  const antes = await energia(p);
  await p.waitForTimeout(3000);
  return await energia(p) - antes > 1e-4;
}
const estado = (p, valor, ms = 15000) => p.locator(`#voz[data-estado="${valor}"]`).waitFor({ timeout: ms });
/** Tras recargar, Chrome puede bloquear el sonido: se toca "Tocar para oír" y queda el estado que había. */
async function volverTrasRecargar(p, valor) {
  await p.reload();
  await p.locator(`#voz:is([data-estado="${valor}"], [data-estado="sin-sonido"])`).waitFor({ timeout: 15000 });
  await p.waitForTimeout(3000); // el bloqueo se nota al llegar el primer audio, un poco después de conectar
  if (await p.locator('#voz').getAttribute('data-estado') === 'sin-sonido') await p.locator('#voz').click();
  await estado(p, valor);
  await p.waitForTimeout(PAUSA_DEDO);
}
const foto = (p, n) => capturas && p.screenshot({ path: `${capturas}/voz-${n}.png` });
const menu = async (p, texto) => {
  await p.getByRole('button', { name: 'Menú' }).click();
  await p.getByRole('button', { name: texto }).click();
  await p.waitForTimeout(PAUSA_DEDO);
  await p.getByRole('button', { name: /Seguro/ }).click();
};

try {
  const ana = await entrar('Ana', { antes: espiar });
  await ana.getByRole('button', { name: 'Crear mesa' }).click();
  await ana.waitForURL(/\/m\//);
  const url = ana.url();
  const beto = await entrar('Beto', { url, antes: espiar }), caro = await entrar('Caro', { url, antes: sinMicro });
  for (const p of [beto, caro]) {
    await p.getByRole('button', { name: 'Pedir asiento' }).click();
    await ana.getByRole('button', { name: /^Aceptar a/ }).first().click();
    await ana.waitForTimeout(PAUSA_DEDO);
  }
  assert.ok(await beto.evaluate(() => window.micros.length) > 0, 'el permiso se pide al pedir asiento');
  assert.equal(await ana.locator('#voz').isVisible(), false, 'antes de empezar no hay llamada');

  await ana.getByRole('button', { name: 'Empezar' }).click();
  await Promise.all([estado(ana, 'abierta'), estado(beto, 'abierta'), estado(caro, 'solo-escucha')]);
  const marcas = await beto.evaluate(() => new Promise(listo => {
    let n = 0;
    const mirar = new MutationObserver(l => { n += l.filter(m => m.target.classList.contains('hablando') && m.target.textContent.includes('Ana')).length; });
    mirar.observe(document.querySelector('.pano'), { subtree: true, attributes: true, attributeFilter: ['class'] });
    setTimeout(() => listo(n), 15000);
  }));
  assert.ok(marcas >= 3, `el asiento de Ana debe iluminarse cada vez que habla (${marcas})`);
  assert.ok(await seOye(beto), 'Beto debe oír a Ana');
  await foto(beto, '1-abierta');

  // Silenciar a los dos: nadie oye nada, y sigue así después de una caída del servidor de voz.
  for (const p of [ana, beto]) { await p.locator('#voz').click(); await estado(p, 'silenciada'); }
  await beto.waitForTimeout(1500);
  assert.ok(!await seOye(beto), 'Ana está silenciada');
  docker('restart', '-t', '1', NOMBRE);
  await ana.waitForTimeout(3000);
  await estado(ana, 'silenciada', 60000); await estado(beto, 'silenciada', 60000);
  assert.ok(!await seOye(beto), 'tras reconectar, Ana sigue silenciada');
  await volverTrasRecargar(ana, 'silenciada');
  assert.ok(await ana.evaluate(() => window.micros.length === 0), 'recargar en silencio no abre el micrófono');
  await ana.locator('#voz').click();
  await estado(ana, 'abierta');
  await beto.waitForTimeout(1500);
  assert.ok(await seOye(beto), 'al activar el micrófono se vuelve a oír');

  // Recargar devuelve a la voz; abrir otra pestaña se la lleva sin pelearse.
  await volverTrasRecargar(ana, 'abierta');
  const otra = await ana.context().newPage();
  await otra.goto(url);
  await estado(ana, 'otra-pestana');
  await ana.waitForTimeout(4000);
  await estado(ana, 'otra-pestana');
  await foto(ana, '2-otra-pestana');
  await otra.close();
  await ana.locator('#voz').click();
  await estado(ana, 'abierta');

  // Levantarse corta el audio y el micrófono.
  await menu(beto, 'Levantarme de la mesa');
  await beto.getByRole('button', { name: 'Pedir asiento' }).waitFor();
  await beto.waitForTimeout(1000);
  assert.ok(!await seOye(beto), 'quien se levantó ya no oye');
  assert.ok(await beto.evaluate(() => window.micros.every(m => m.readyState === 'ended')), 'el micrófono queda apagado');

  // Con la voz caída, el juego sigue y se ofrece volver.
  docker('stop', '-t', '1', NOMBRE);
  await estado(ana, 'fallo', 60000);
  await ana.setViewportSize({ width: 360, height: 640 });
  assert.ok(await ana.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'la barra cabe a 360 px');
  await foto(ana, '3-fallo');
  const mesa = ana.locator('#acciones button[data-tipo=retirarse], #mensaje.resultado');
  await mesa.first().waitFor({ timeout: 40000 });
  await menu(ana, 'Terminar la noche');
  await ana.getByRole('heading', { name: 'Resultado de la noche' }).waitFor();
  await ana.waitForTimeout(500);
  assert.ok(await ana.evaluate(() => window.micros.every(m => m.readyState === 'ended')), 'al terminar no quedan micrófonos activos');
  // Los cortes provocados dejan avisos de red en la consola; cualquier otro error cuenta.
  const inesperados = errores.filter(e => !/WebSocket|ERR_|livekit|Fetch API|Failed to|publication|track resolver|leave request|reconnect|Content Security Policy/i.test(e));
  assert.deepEqual(inesperados, []);
  console.log('PASA: voz');
} catch (error) {
  console.log('Consola:', errores.map(e => e.slice(0, 120)));
  throw error;
} finally {
  await cerrar();
  try { docker('rm', '-f', NOMBRE); } catch { /* ya no estaba */ }
}
