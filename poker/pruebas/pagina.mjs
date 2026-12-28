// Prueba de la página con navegadores reales. Uso: node poker/pruebas/pagina.mjs [carpeta-capturas]
import assert from 'node:assert/strict';
import { preparar, PAUSA_DEDO } from './navegador.js';

const capturas = process.argv[2];
const { entrar, cerrar, errores } = await preparar({ puerto: 8931 });
const foto = (p, nombre) => capturas && p.screenshot({ path: `${capturas}/${nombre}.png` });
const cartas = p => p.locator('#mis-cartas [data-carta]').evaluateAll(l => l.map(c => c.dataset.carta));
const sinDesborde = async (p, donde) => assert.ok(
  await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `desplazamiento horizontal en ${donde}`);
async function sinEncimar(p) {
  const cajas = await p.locator('.asiento, #comunes, .dealer, .letrero').evaluateAll(l => l.map(x => x.getBoundingClientRect().toJSON()));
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
  const beto = await entrar('Beto', { url: enlace }), html = await entrar('<b>x</b>', { url: enlace });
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

  // Cada uno puso $0.50; habla el primero a la izquierda del botón (Beto).
  assert.match(await ana.locator('.bote').innerText(), /\$1\.50/);
  assert.match(await ana.locator('.yo .fichas').innerText(), /\$29\.50/);
  const ficha = (p, v) => p.locator('.montones').getByRole('button', { name: `Poner ${v},` });
  const confirmar = p => p.locator('#acciones button[data-tipo=subir]');
  assert.ok(await confirmar(beto).isDisabled());
  // Toques rápidos en la misma ficha cuentan todos; se quita una y nada se juega sin confirmar.
  await ficha(beto, '$2').click(); await ficha(beto, '$2').click(); await ficha(beto, '$1').click();
  assert.equal(await confirmar(beto).innerText(), 'Apostar $5');
  await beto.locator('.puestas').getByRole('button', { name: 'Quitar $1' }).click();
  assert.equal(await confirmar(beto).innerText(), 'Apostar $4');
  assert.match(await ana.locator('.bote').innerText(), /\$1\.50/);
  // Lo puesto sobrevive a los cambios de otros.
  await ana.getByRole('button', { name: 'Reacciones' }).click();
  await ana.getByRole('button', { name: '🔥' }).click();
  await beto.locator('.reaccion').first().waitFor();
  assert.equal(await confirmar(beto).innerText(), 'Apostar $4');
  await foto(beto, '4-apostar');
  await sinDesborde(beto, 'mi turno');
  // "Todo" pide confirmar aunque se toque dos veces seguidas.
  await beto.getByRole('button', { name: 'Quitar todas las fichas' }).click();
  await beto.getByRole('button', { name: /^Bote/ }).click();
  assert.equal(await confirmar(beto).innerText(), 'Apostar $1.50');
  await beto.getByRole('button', { name: 'Quitar todas las fichas' }).click();
  await foto(beto, '4b-rapidas');
  await beto.getByRole('button', { name: /^Todo/ }).click();
  await dobleToque(beto, confirmar(beto));
  await beto.waitForTimeout(PAUSA_DEDO);
  assert.match(await confirmar(beto).innerText(), /Seguro/);
  while (await beto.getByRole('button', { name: 'Quitar la última ficha' }).isEnabled()) await beto.getByRole('button', { name: 'Quitar la última ficha' }).click();
  await ficha(beto, '$5').click();
  await confirmar(beto).click();
  await html.locator('#acciones button[data-tipo=igualar]:enabled').waitFor();
  assert.equal(await html.locator('#acciones button[data-tipo=igualar]').innerText(), 'Igualar $5');
  await ficha(html, '$1').click();
  assert.equal(await confirmar(html).innerText(), 'Faltan $4');
  assert.match(await beto.locator('.yo .fichas').innerText(), /\$24\.50/);
  assert.match(await beto.locator('.montones').getByRole('button', { name: 'Poner $5,' }).getAttribute('aria-label'), /tienes 1$/);
  await jugarMano([ana, beto, html]);
  await foto(ana, '5-resultado');
  await sinDesborde(ana, '390');

  // Doble toque al levantarse: pide confirmar y no saca a nadie.
  await html.getByRole('button', { name: 'Menú' }).click();
  await dobleToque(html, html.getByRole('button', { name: 'Levantarme de la mesa' }));
  await html.waitForTimeout(300);
  assert.equal(await ana.locator('.asiento').count(), 2);
  await html.keyboard.press('Escape');

  // Alguien pierde todo: el juego espera a que Ana autorice la recompra.
  for (let intento = 0; intento < 12 && !await ana.getByText('sin fichas').count(); intento++) {
    for (let i = 0; i < 120 && !await ana.getByText('sin fichas').count(); i++) {
      for (const p of [ana, beto, html]) {
        const todo = p.getByRole('button', { name: /^Todo/ });
        const pagar = p.locator('#acciones button[data-tipo=igualar]:enabled');
        const subir = confirmar(p);
        if (!await subir.count()) continue;
        if (await todo.isEnabled().catch(() => false)) {
          await todo.click();
          await subir.click(); await p.waitForTimeout(PAUSA_DEDO); await subir.click().catch(() => {});
        } else if (await pagar.count()) await pagar.first().click().catch(() => {});
      }
      await ana.waitForTimeout(150);
    }
  }
  await sinEncimar(ana);
  await ana.waitForTimeout(700);
  await foto(ana, '5b-recompra-anfitrion');
  const mano = () => ana.locator('.bote').innerText();
  const congelado = await mano();
  await ana.waitForTimeout(6500);
  assert.equal(await mano(), congelado, 'no debe empezar otra mano');
  for (const p of [beto, html]) if (await p.getByText('Juego en pausa').count()) await foto(p, '5c-recompra-jugador');
  await sinDesborde(ana, 'recompra');
  while (await ana.getByRole('button', { name: /^Autorizar recompra/ }).count()) {
    await ana.getByRole('button', { name: /^Autorizar recompra/ }).first().click();
    await ana.getByRole('button', { name: '$40', exact: true }).waitFor();
    await foto(ana, '5d-elegir-cantidad');
    await ana.getByLabel('Otra cantidad').fill('45.5');
    await ana.getByRole('button', { name: 'Autorizar esta cantidad' }).click();
    await ana.waitForTimeout(PAUSA_DEDO);
  }
  await ana.locator('#mensaje:not(.resultado)').waitFor({ timeout: 12000 });
  assert.match(await ana.content(), /\$45/);
  await jugarMano([ana, beto, html]);

  // Mesa llena, en teléfono pequeño y en escritorio.
  await ana.getByRole('button', { name: 'Menú' }).click();
  await ana.getByRole('button', { name: 'Pausar' }).click();
  const otros = [];
  for (const n of ['Caro', 'Daniela Fernández', 'Eli', 'Fer', 'Gabo', 'Hugo']) {
    const p = await entrar(n, { url: enlace });
    await p.getByRole('button', { name: 'Pedir asiento' }).click();
    await ana.getByRole('button', { name: `Aceptar a ${n}` }).click();
    otros.push(p);
  }
  await ana.getByRole('button', { name: 'Reanudar' }).click();
  await ana.keyboard.press('Escape');
  await ana.waitForTimeout(PAUSA_DEDO);
  while (await ana.getByRole('button', { name: /^Autorizar recompra/ }).count()) { // alguien pudo quebrar en la última mano
    await ana.getByRole('button', { name: /^Autorizar recompra/ }).first().click();
    await ana.getByRole('button', { name: '$30', exact: true }).click();
    await ana.waitForTimeout(PAUSA_DEDO);
  }
  await otros[0].locator('#mis-cartas [data-carta]').nth(1).waitFor({ timeout: 12000 });
  await ana.waitForTimeout(4000); // termina el reparto
  for (const [ancho, alto] of [[390, 844], [360, 640], [1280, 800], [844, 390], [740, 360], [667, 375]]) {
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
  assert.match(await ana.locator('table').innerText(), /\$30/);
  await foto(ana, '8-final');
  await ana.waitForTimeout(PAUSA_DEDO);
  await beto.getByRole('button', { name: 'Ir al inicio' }).click();
  await beto.getByRole('heading', { name: 'Noches anteriores' }).waitFor();
  assert.ok(await beto.locator('.noche').count() === 1);
  await foto(beto, '9-noches');
  assert.deepEqual(errores, []);
  console.log('PASA: página');
} finally {
  await cerrar();
}
