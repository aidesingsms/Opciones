// Prueba de la página con navegadores reales. Uso: node poker/pruebas/pagina.mjs [carpeta-capturas]
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { abrirAlmacen } from '../app/almacen.js';
import { crearServidor } from '../app/servidor.js';

// Playwright y Chromium ya instalados en el VPS para el comando `captura`.
const NAVEGADOR = '/opt/herramientas/navegador';
process.env.PLAYWRIGHT_BROWSERS_PATH ??= `${NAVEGADOR}/browsers`;
const { chromium } = createRequire(import.meta.url)(`${NAVEGADOR}/lib/python3.14/site-packages/playwright/driver/package`);
const PUERTO = 8931, BASE = `http://localhost:${PUERTO}`, PIN = '111111';
const capturas = process.argv[2];
const almacen = abrirAlmacen(':memory:');
almacen.crearAnfitrion('Ana', PIN);
const servidor = crearServidor({ almacen, origen: BASE });
await new Promise(r => servidor.listen(PUERTO, r));
const navegador = await chromium.launch();
const errores = [];
const PAUSA_DEDO = 700; // más que la protección contra doble toque
const foto = (p, nombre) => capturas && p.screenshot({ path: `${capturas}/${nombre}.png` });

async function entrar(nombre, url = BASE, viewport = { width: 390, height: 844 }) {
  const p = await (await navegador.newContext({ viewport })).newPage();
  p.on('pageerror', e => errores.push(e.message));
  p.on('console', m => { if (m.type() === 'error' && !m.text().includes('401')) errores.push(m.text()); });
  await p.goto(url);
  await p.getByLabel('Nombre').fill(nombre);
  await p.getByLabel('PIN').fill(PIN);
  await p.getByRole('button', { name: 'Entrar' }).click();
  await p.waitForTimeout(PAUSA_DEDO);
  return p;
}
const cartas = p => p.locator('#mis-cartas [data-carta]').evaluateAll(l => l.map(c => c.dataset.carta));
const sinDesborde = async (p, donde) => assert.ok(
  await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `desplazamiento horizontal en ${donde}`);
async function sinEncimar(p) {
  const cajas = await p.locator('.asiento, #comunes').evaluateAll(l => l.map(x => x.getBoundingClientRect().toJSON()));
  for (const [i, a] of cajas.entries()) for (const b of cajas.slice(i + 1)) {
    const libre = a.right <= b.left + 1 || b.right <= a.left + 1 || a.bottom <= b.top + 1 || b.bottom <= a.top + 1;
    assert.ok(libre, `asientos encimados: ${JSON.stringify([a, b])}`);
  }
}
/** Dos toques seguidos en el mismo punto, como un dedo nervioso. */
async function dobleToque(p, localizador) {
  const c = await localizador.boundingBox();
  const [x, y] = [c.x + c.width / 2, c.y + c.height / 2];
  await p.mouse.click(x, y);
  await p.waitForTimeout(120);
  await p.mouse.click(x, y);
}
/** Todos pasan o igualan hasta que termine la mano. */
async function jugarMano(paginas) {
  for (let i = 0; i < 80; i++) {
    if (await paginas[0].locator('#mensaje.resultado').isVisible()) return;
    for (const p of paginas) {
      const b = p.locator('#acciones button[data-tipo=pasar]:enabled, #acciones button[data-tipo=igualar]:enabled');
      if (await b.count()) {
        const quedo = await b.first().evaluate(x => { x.click(); return x.disabled; }).catch(() => true);
        assert.ok(quedo, 'el botón debe desactivarse al tocarlo');
      }
    }
    await paginas[0].waitForTimeout(PAUSA_DEDO);
  }
  throw new Error('la mano no terminó');
}

try {
  const ana = await entrar('Ana');
  await foto(ana, '1-inicio');
  await ana.getByRole('button', { name: 'Crear mesa' }).click();
  await ana.waitForURL(/\/m\//);
  const enlace = ana.url();
  const beto = await entrar('Beto', enlace), html = await entrar('<b>x</b>', enlace);
  for (const p of [beto, html]) await p.getByRole('button', { name: 'Pedir asiento' }).click();
  await foto(beto, '2-espera');
  for (let i = 0; i < 2; i++) {
    await ana.getByRole('button', { name: /^Aceptar a/ }).first().click();
    await ana.waitForTimeout(PAUSA_DEDO);
    await ana.waitForFunction(n => document.querySelectorAll('.asiento').length === n, i + 1);
  }
  assert.equal(await ana.locator('.asiento b').count(), 0, 'el nombre se interpretó como HTML');
  assert.ok(await ana.getByText('<b>x</b>').first().isVisible());
  await ana.getByRole('button', { name: 'Empezar' }).click();
  for (const p of [ana, beto, html]) await p.locator('#mis-cartas [data-carta]').nth(1).waitFor();

  const deAna = await cartas(ana), deBeto = await cartas(beto);
  const pagina = await ana.content();
  for (const c of deBeto) assert.ok(!pagina.includes(`"${c}"`), 'Ana puede ver cartas de Beto');
  await ana.reload();
  await ana.locator('#mis-cartas [data-carta]').nth(1).waitFor();
  assert.deepEqual(await cartas(ana), deAna);
  await foto(ana, '3-mesa');

  // Subir: el panel sobrevive a los cambios de otros y "todo" pide confirmar.
  await dobleToque(ana, ana.locator('#acciones button[data-tipo=abrir-subir]'));
  await ana.waitForTimeout(300);
  assert.ok(await ana.locator('#acciones button[data-tipo=subir]').isEnabled(), 'el doble toque en Subir no debe apostar');
  await ana.getByLabel('Subir a').fill('60');
  await beto.getByRole('button', { name: 'Reacciones' }).click();
  await beto.getByRole('button', { name: '🔥' }).click();
  await ana.locator('.reaccion').first().waitFor();
  assert.equal(await ana.getByLabel('Subir a').inputValue(), '60');
  await foto(ana, '4-subir');
  await ana.getByRole('button', { name: 'Todo', exact: true }).click();
  await dobleToque(ana, ana.locator('#acciones button[data-tipo=subir]'));
  await ana.waitForTimeout(PAUSA_DEDO);
  assert.match(await ana.locator('#acciones button[data-tipo=subir]').innerText(), /Seguro/);
  await ana.getByLabel('Subir a').fill('60');
  await ana.locator('#acciones button[data-tipo=subir]').click();
  await beto.locator('#acciones button[data-tipo=igualar]:enabled').waitFor();
  await jugarMano([ana, beto, html]);
  await foto(ana, '5-resultado');
  await sinDesborde(ana, '390');

  // Doble toque al levantarse: pide confirmar y no saca a nadie.
  await html.getByRole('button', { name: 'Menú' }).click();
  await dobleToque(html, html.getByRole('button', { name: 'Levantarme de la mesa' }));
  await html.waitForTimeout(300);
  assert.equal(await ana.locator('.asiento').count(), 2);
  await html.keyboard.press('Escape');

  // Mesa llena, en teléfono pequeño y en escritorio.
  await ana.getByRole('button', { name: 'Menú' }).click();
  await ana.getByRole('button', { name: 'Pausar' }).click();
  const otros = [];
  for (const n of ['Caro', 'Daniela Fernández', 'Eli', 'Fer', 'Gabo', 'Hugo']) {
    const p = await entrar(n, enlace);
    await p.getByRole('button', { name: 'Pedir asiento' }).click();
    await ana.getByRole('button', { name: `Aceptar a ${n}` }).click();
    otros.push(p);
  }
  await ana.getByRole('button', { name: 'Reanudar' }).click();
  await ana.keyboard.press('Escape');
  await otros[0].locator('#mis-cartas [data-carta]').nth(1).waitFor({ timeout: 8000 });
  for (const [ancho, alto] of [[390, 844], [360, 640], [1280, 800]]) {
    await ana.setViewportSize({ width: ancho, height: alto });
    await sinDesborde(ana, ancho);
    await sinEncimar(ana);
    await foto(ana, `6-nueve-${ancho}`);
  }
  await ana.setViewportSize({ width: 390, height: 844 });
  await ana.getByRole('button', { name: 'Menú' }).click();
  await foto(ana, '7-menu');
  await ana.getByRole('button', { name: 'Terminar la noche' }).click();
  await ana.waitForTimeout(PAUSA_DEDO);
  await ana.getByRole('button', { name: /Seguro/ }).click();
  for (const p of [ana, beto]) await p.getByRole('heading', { name: 'Resultado de la noche' }).waitFor();
  await foto(ana, '8-final');
  await ana.waitForTimeout(PAUSA_DEDO);
  await beto.getByRole('button', { name: 'Ir al inicio' }).click();
  await beto.getByRole('heading', { name: 'Noches anteriores' }).waitFor();
  assert.ok(await beto.locator('.noche').count() === 1);
  await foto(beto, '9-noches');
  assert.deepEqual(errores, []);
  console.log('PASA: página');
} finally {
  await navegador.close();
  await servidor.apagar();
  almacen.cerrar();
}
