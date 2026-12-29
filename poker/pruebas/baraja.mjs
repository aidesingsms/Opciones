// Baraja verificable en navegadores reales. Uso: node poker/pruebas/baraja.mjs [carpeta-capturas]
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { preparar, PAUSA_DEDO } from './navegador.js';

const capturas = process.argv[2];
const { entrar, cerrar, errores } = await preparar({ puerto: 8936 });
const foto = (p, n) => capturas && p.screenshot({ path: `${capturas}/b${n}.png` });
const tocar = async (p, nombre) => { await p.getByRole('button', { name: nombre }).first().click(); await p.waitForTimeout(PAUSA_DEDO); };
const codigo = p => p.locator('#sello small').innerText();
const tipo = (p, t) => p.locator(`#acciones button[data-tipo=${t}]:enabled`);

try {
  const ana = await entrar('Ana');
  await ana.getByLabel('Segundos para ver').fill('3');
  await tocar(ana, 'Crear mesa');
  await ana.waitForURL(/\/m\//);
  const beto = await entrar('Beto', { url: ana.url() });
  await tocar(beto, 'Pedir asiento');
  await tocar(ana, /^Aceptar a/);
  await ana.waitForTimeout(300);
  await ana.getByRole('button', { name: 'Empezar' }).click();
  for (const p of [ana, beto]) await p.locator('#sello', { hasText: '🔒' }).waitFor({ timeout: 6000 });
  assert.equal(await codigo(ana), await codigo(beto));
  await tocar(ana, 'Baraja verificable');
  await ana.getByText('Tu azar se usó para barajar').waitFor();
  await foto(ana, '1-panel');
  const cortos = [(await ana.locator('.codigo').innerText())];
  await tocar(ana, 'Pedir revisión');
  await ana.getByText('mano 1 (Ana)').waitFor();
  await tocar(ana, 'Cerrar');
  const cartasBeto = await beto.locator('#mis-cartas [data-carta]').evaluateAll(l => l.map(c => c.dataset.carta));

  // Mano 1: Beto se retira sin mostrar. Mano 2: hasta el final; todas las cartas comprobadas.
  await tipo(beto, 'retirarse').click();
  await ana.locator('.letrero').waitFor();
  await ana.locator('#mensaje:not(.resultado)').waitFor({ timeout: 8000 });
  for (let i = 0; i < 40 && !await ana.locator('.letrero').count(); i++) {
    for (const p of [ana, beto]) if (await tipo(p, 'pasar').count()) await tipo(p, 'pasar').click();
    await ana.waitForTimeout(PAUSA_DEDO);
  }
  await ana.locator('#sello', { hasText: '🔒' }).waitFor();
  assert.notEqual((await codigo(ana)).slice(-8), cortos[0]);
  assert.equal(await ana.locator('#sello.alerta').count(), 0);
  await foto(ana, '2-mesa');

  // Al terminar la noche solo se revela la mano pedida, con las cartas que Beto no mostró.
  await tocar(ana, 'Menú');
  await tocar(ana, 'Terminar la noche');
  await ana.getByRole('button', { name: /Seguro/ }).click();
  await tocar(beto, 'Ir al inicio');
  await tocar(beto, 'Ver la mano revisada');
  await beto.getByText('La baraja se rehízo y cuadra').waitFor();
  assert.equal(await beto.locator('.revisada').count(), 1);
  assert.deepEqual(await beto.locator('.fila-cartas', { hasText: 'Beto' }).locator('[data-carta]').evaluateAll(l => l.map(c => c.dataset.carta)), cartasBeto);
  assert.match(await beto.locator('.hoja').innerText(), /son los mismos que vio este teléfono/);
  assert.ok(await beto.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await foto(beto, '3-registro');

  // El registro descargado pasa el verificador independiente.
  const [descarga] = await Promise.all([beto.waitForEvent('download'), beto.getByText('Descargar el registro').click()]);
  const salida = execFileSync('python3', ['-I', new URL('../app/publico/verificar.py', import.meta.url).pathname, await descarga.path()], { encoding: 'utf8' });
  assert.match(salida, /Mano 1 .*CORRECTA/);
  assert.match(salida, new RegExp(`Beto: ${cartasBeto.join(' ')}`));
  assert.match(salida, /Mano 2 .*nadie pidió/);
  assert.deepEqual(errores, []);
  console.log('PASA: baraja');
} catch (error) { console.log('Consola:', errores); throw error; } finally { await cerrar(); }
