// Invitar a un anfitrión y dos mesas a la vez. Uso: node poker/pruebas/anfitriones.mjs [carpeta-capturas]
import assert from 'node:assert/strict';
import { preparar, PAUSA_DEDO } from './navegador.js';

const capturas = process.argv[2];
const { entrar, cerrar, errores } = await preparar({ puerto: 8935 });
const foto = (p, n) => capturas && p.screenshot({ path: `${capturas}/a${n}.png`, fullPage: true });
const tocar = async (p, nombre) => { await p.getByRole('button', { name: nombre }).first().click(); await p.waitForTimeout(PAUSA_DEDO); };

try {
  const ana = await entrar('Ana');
  await tocar(ana, 'Invitar a un anfitrión');
  const enlace = await ana.getByLabel('Enlace de anfitrión').inputValue();
  assert.match(enlace, /\/i\/[\w-]{32}$/);
  await foto(ana, '1-invitar');

  // Beto abre el enlace, entra y arma su mesa. No ve la administración.
  const beto = await entrar('Beto', { url: enlace });
  await beto.getByRole('button', { name: 'Crear mesa' }).waitFor();
  assert.equal(new URL(beto.url()).pathname, '/');
  assert.equal(await beto.getByText('Invitar a un anfitrión').count(), 0);
  await tocar(beto, 'Crear mesa');
  await beto.waitForURL(/\/m\//);

  // El mismo enlace no sirve dos veces.
  const caro = await entrar('Caro', { url: enlace });
  await caro.getByText('Esa invitación no sirve').waitFor();
  await foto(caro, '2-gastada');
  await tocar(caro, 'Ir al inicio');
  assert.equal(await caro.getByRole('button', { name: 'Crear mesa' }).count(), 0);

  // Ana no ve la mesa de Beto en su inicio y arma la suya; las dos juegan a la vez.
  await ana.reload();
  await ana.getByRole('button', { name: 'Crear mesa' }).waitFor();
  assert.equal(await ana.getByText('mesa de Beto').count(), 0);
  await ana.getByText('Amigos que ya tienen cuenta').click();
  await ana.getByRole('button', { name: 'Quitar permiso a Beto' }).waitFor();
  await ana.getByRole('button', { name: 'Hacer anfitrión a Caro' }).waitFor();
  assert.ok(await ana.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await foto(ana, '3-lista');
  await tocar(ana, 'Crear mesa');
  await ana.waitForURL(/\/m\//);

  // Aun con el enlace de Beto, Ana está fuera hasta que se levante de la suya y él la acepte.
  const pestana = await ana.context().newPage();
  await pestana.goto(beto.url());
  await pestana.getByRole('heading', { name: 'Mesa de Beto' }).waitFor();
  assert.equal(await pestana.locator('.asiento, .pano').count(), 0);
  await pestana.getByRole('button', { name: 'Pedir asiento' }).click();
  await pestana.getByText('Primero levántate').waitFor();
  await pestana.close();

  const dani = await entrar('Dani', { url: beto.url() }), eli = await entrar('Eli', { url: ana.url() });
  for (const [anfitrion, amigo] of [[beto, dani], [ana, eli]]) {
    await tocar(amigo, 'Pedir asiento');
    await anfitrion.getByRole('button', { name: /^Aceptar a/ }).click();
    await anfitrion.waitForTimeout(PAUSA_DEDO);
    await anfitrion.getByRole('button', { name: 'Empezar' }).click();
  }
  for (const p of [ana, eli, beto, dani]) await p.locator('#mis-cartas [data-carta]').nth(1).waitFor();
  assert.equal(await ana.locator('.asiento', { hasText: 'Eli' }).count(), 1);
  assert.equal(await ana.locator('.asiento', { hasText: 'Dani' }).count(), 0);
  assert.deepEqual(errores.filter(e => !/40[09]/.test(e)), []); // los rechazos esperados se ven en la consola
  console.log('PASA: anfitriones');
} catch (error) { console.log('Consola:', errores); throw error; } finally { await cerrar(); }
