// Ayudas para las pruebas de página: Chromium del comando `captura` y un poker con base temporal.
import { createRequire } from 'node:module';
import { abrirAlmacen } from '../app/almacen.js';
import { crearServidor } from '../app/servidor.js';

const NAVEGADOR = '/opt/herramientas/navegador';
export const PIN = '111111';
export const PAUSA_DEDO = 700; // más que la protección contra doble toque

export async function preparar({ puerto, voz = null, args = [] }) {
  process.env.PLAYWRIGHT_BROWSERS_PATH ??= `${NAVEGADOR}/browsers`;
  const { chromium } = createRequire(import.meta.url)(`${NAVEGADOR}/lib/python3.14/site-packages/playwright/driver/package`);
  const base = `http://localhost:${puerto}`;
  const almacen = abrirAlmacen(':memory:');
  almacen.crearAnfitrion('Ana', PIN);
  const servidor = crearServidor({ almacen, origen: base, voz });
  await new Promise(r => servidor.listen(puerto, r));
  const navegador = await chromium.launch({ args });
  const errores = [];

  async function abrir(url, { userAgent, antes, viewport = { width: 390, height: 844 } } = {}) {
    const p = await (await navegador.newContext({ viewport, userAgent, deviceScaleFactor: process.argv[2] ? 2 : 1 })).newPage();
    if (antes) await p.addInitScript(antes);
    p.on('pageerror', e => errores.push(e.message));
    await p.goto(url);
    return p;
  }
  async function entrar(nombre, { url = base, antes, viewport = { width: 390, height: 844 } } = {}) {
    const p = await (await navegador.newContext({ viewport, deviceScaleFactor: process.argv[2] ? 2 : 1 })).newPage();
    if (antes) await p.addInitScript(antes);
    p.on('pageerror', e => errores.push(e.message));
    p.on('console', m => { if (m.type() === 'error' && !m.text().includes('401')) errores.push(m.text()); });
    await p.goto(url);
    await p.getByLabel('Nombre').fill(nombre);
    await p.getByLabel('PIN').fill(PIN);
    await p.getByRole('button', { name: 'Entrar' }).click();
    await p.waitForTimeout(PAUSA_DEDO);
    return p;
  }
  async function cerrar() {
    await navegador.close();
    await servidor.apagar();
    almacen.cerrar();
  }
  return { abrir, entrar, cerrar, errores, base };
}
