// Dealer, mostrar cartas, avatares y teléfono acostado. Uso: node poker/pruebas/mesa-real.mjs [carpeta-capturas]
import assert from 'node:assert/strict';
import { preparar, PAUSA_DEDO } from './navegador.js';

const capturas = process.argv[2];
const { entrar, cerrar, errores } = await preparar({ puerto: 8934 });
const foto = (p, n) => capturas && p.screenshot({ path: `${capturas}/r${n}.png` });
const tocar = async (p, nombre) => { await p.getByRole('button', { name: nombre }).click(); await p.waitForTimeout(PAUSA_DEDO); };
const tipo = (p, t) => p.locator(`#acciones button[data-tipo=${t}]:enabled`);
async function cabeAcostado(p) {
  for (const [width, height] of [[844, 390], [740, 360], [667, 375]]) {
    await p.setViewportSize({ width, height });
    await p.waitForTimeout(150);
    const fuera = await p.evaluate(() => [...document.querySelectorAll('.partida button, .asiento, .letrero, .dealer, #mensaje')].filter(n => n.offsetParent)
      .map(n => [n.className || n.id || n.textContent, n.getBoundingClientRect()]).filter(([, r]) => r.bottom > innerHeight + 1 || r.right > innerWidth + 1 || r.left < -1).map(([n]) => n));
    assert.deepEqual(fuera, [], `fuera de la pantalla a ${width}x${height}`);
    const encimados = await p.evaluate(() => {
      const c = [...document.querySelectorAll('.partida button:not(.chica)')].filter(n => n.offsetParent).map(n => [n.getAttribute('aria-label') ?? n.textContent, n.getBoundingClientRect()]);
      return c.flatMap(([a, x], i) => c.slice(i + 1).filter(([, y]) => x.right > y.left + 2 && y.right > x.left + 2 && x.bottom > y.top + 2 && y.bottom > x.top + 2).map(([b]) => `${a} / ${b}`));
    });
    assert.deepEqual(encimados, [], `botones encimados a ${width}x${height}`);
  }
}

try {
  const ana = await entrar('Ana');
  await tocar(ana, 'Crear mesa');
  await ana.waitForURL(/\/m\//);
  const url = ana.url();
  const beto = await entrar('Beto', { url }), caro = await entrar('Caro', { url });
  for (const p of [beto, caro]) { await tocar(p, 'Pedir asiento'); await ana.getByRole('button', { name: /^Aceptar a/ }).first().click(); await ana.waitForTimeout(PAUSA_DEDO); }

  // Avatar: lo elijo yo y lo ven los demás.
  await tocar(beto, 'Cambiar mi avatar');
  await foto(beto, '1-avatares');
  await tocar(beto, 'Avatar 8');
  const figura = (p, nombre) => p.locator('.asiento', { hasText: nombre }).locator('.avatar').innerHTML();
  assert.equal(await figura(ana, 'Beto'), await beto.locator('.mi-avatar .avatar').innerHTML());

  // El dealer reparte: las cartas vuelan y las mías aparecen al llegar.
  await ana.getByRole('button', { name: 'Empezar' }).click();
  await ana.locator('.carta-volando').first().waitFor({ state: 'attached' });
  assert.ok(await ana.locator('.dealer.repartiendo').count());
  await ana.waitForTimeout(550);
  await foto(ana, '2-repartiendo');
  await ana.waitForTimeout(1500);
  assert.equal(await ana.locator('.carta-volando').count(), 0);
  assert.equal(await ana.locator('.dealer.repartiendo').count(), 0);
  assert.equal(await ana.locator('#mis-cartas [data-llegada]').count(), 0);
  await ana.reload();
  await ana.locator('#mis-cartas [data-carta]').nth(1).waitFor();
  assert.equal(await ana.locator('.carta-volando').count(), 0, 'recargar no vuelve a repartir');

  // Beto (primero en hablar), con el teléfono acostado, apuesta medio bote.
  await cabeAcostado(beto);
  await beto.setViewportSize({ width: 844, height: 390 });
  await foto(beto, '3-acostado-turno');
  await beto.getByRole('button', { name: /^½ bote/ }).click();
  await cabeAcostado(beto);
  assert.equal(await tipo(beto, 'subir').innerText(), 'Apostar $1');
  await tipo(beto, 'subir').click();
  for (const p of [caro, ana]) await tipo(p, 'retirarse').click();

  // Todos se retiraron: solo Beto puede mostrar.
  await beto.getByRole('button', { name: 'Mostrar mis cartas' }).waitFor();
  assert.equal(await ana.getByRole('button', { name: 'Mostrar mis cartas' }).count(), 0);
  assert.equal(await ana.locator('.asiento .carta[data-carta]').count(), 0);
  assert.match(await ana.locator('.letrero').innerText(), /Beto gana/);
  assert.match(await ana.locator('#mensaje').innerText(), /Próxima mano en \d+ s/);
  await foto(beto, '4-mostrar-o-no');
  const suyas = await beto.locator('#mis-cartas [data-carta]').evaluateAll(l => l.map(c => c.dataset.carta));
  await beto.waitForTimeout(PAUSA_DEDO);
  await beto.getByRole('button', { name: 'Mostrar mis cartas' }).click();
  await ana.locator('.letrero [data-carta]').nth(1).waitFor();
  assert.deepEqual(await ana.locator('.letrero [data-carta]').evaluateAll(l => l.map(c => c.dataset.carta)), suyas);
  await foto(ana, '5-mostro');

  // Todos con todo: no se anuncia el ganador hasta destapar la última carta.
  await tipo(caro, 'retirarse').waitFor({ timeout: 20000 }); // empieza el siguiente a la izquierda del botón
  for (const p of [caro, ana, beto]) {
    await tipo(p, 'retirarse').waitFor();
    const todo = p.getByRole('button', { name: /^Todo/ });
    if (await todo.isEnabled()) {
      await todo.click();
      await tipo(p, 'subir').click();
      await p.waitForTimeout(PAUSA_DEDO);
      await tipo(p, 'subir').click(); // confirma "¿Seguro? Todo"
    } else await tipo(p, 'igualar').click();
  }
  await ana.getByText('se destapan las cartas').waitFor();
  assert.equal(await ana.locator('.letrero').count(), 0);
  await ana.locator('.letrero').waitFor({ timeout: 8000 });
  assert.ok(await ana.locator('#comunes .gana').count() >= 3);
  // Lo que dicen mis fichas y lo que hay en el montón siempre cuadra.
  for (const p of [ana, beto, caro]) {
    const [total, monton] = await p.evaluate(() => [document.querySelector('.yo .fichas').textContent.replace(/[$,]/g, ''),
      [...document.querySelectorAll('.montones .ficha')].reduce((s, f) => { const [, v, n] = /Poner \$([\d.]+), tienes (\d+)/.exec(f.getAttribute('aria-label')); return s + v * n; }, 0)]);
    assert.equal(Number(total), monton);
  }
  await ana.waitForTimeout(1200);
  await foto(ana, '6-ganador');
  for (const p of [beto, caro]) await cabeAcostado(p);
  await beto.setViewportSize({ width: 844, height: 390 });
  await foto(beto, '7-acostado-ganador');
  assert.deepEqual(errores, []);
  console.log('PASA: mesa real');
} catch (error) {
  console.log('Consola:', errores);
  throw error;
} finally { await cerrar(); }
