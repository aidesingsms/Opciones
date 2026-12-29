// Página para instalar la app. Uso: node poker/pruebas/instalar.mjs [carpeta-capturas]
import assert from 'node:assert/strict';
import { preparar, PAUSA_DEDO } from './navegador.js';

const capturas = process.argv[2];
const { abrir, entrar, cerrar, errores, base } = await preparar({ puerto: 8937 });
const foto = (p, n) => capturas && p.screenshot({ path: `${capturas}/i${n}.png` });
const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1';
const ANDROID = 'Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36';

try {
  const iphone = await abrir(`${base}/instalar`, { userAgent: IPHONE });
  await iphone.getByText('Agregar a inicio').first().waitFor();
  assert.equal(await iphone.getByLabel('PIN').count(), 0, 'no pide entrar para ver cómo instalar');
  await foto(iphone, '1-iphone');

  // Android: si Chrome ofrece instalar, basta un botón.
  const android = await abrir(`${base}/instalar`, { userAgent: ANDROID });
  await android.getByText('Instalar app').first().waitFor();
  await android.evaluate(() => {
    const e = new Event('beforeinstallprompt', { cancelable: true });
    e.prompt = async () => { window.pidio = true; };
    e.userChoice = Promise.resolve({ outcome: 'accepted' });
    dispatchEvent(e);
  });
  await android.getByRole('button', { name: 'Instalar ahora' }).click();
  assert.equal(await android.evaluate(() => window.pidio), true);
  await foto(android, '2-android');

  // Chrome confirma que cumple los requisitos para instalarse.
  const cdp = await android.context().newCDPSession(android);
  const { installabilityErrors } = await cdp.send('Page.getInstallabilityErrors');
  assert.deepEqual(installabilityErrors.filter(e => e.errorId !== 'in-incognito'), []); // las pruebas corren en incógnito

  // Ya instalada: no ofrece instalarla otra vez.
  const instalada = await abrir(`${base}/instalar`, { userAgent: IPHONE, antes: () => { Object.defineProperty(navigator, 'standalone', { value: true }); } });
  await instalada.getByText('Ya la tienes instalada').waitFor();

  // Dentro de la app se entra a una mesa pegando el enlace, aunque venga con el texto de WhatsApp.
  const ana = await entrar('Ana');
  await ana.getByRole('button', { name: 'Crear mesa' }).click();
  await ana.waitForURL(/\/m\//);
  const beto = await entrar('Beto');
  await beto.getByRole('button', { name: 'Instalar la app' }).waitFor();
  await beto.getByLabel('Enlace de la mesa').fill('hola');
  await beto.getByRole('button', { name: 'Entrar a la mesa' }).click();
  await beto.getByText('Ese enlace no es de una mesa').waitFor();
  await beto.waitForTimeout(PAUSA_DEDO);
  await beto.getByLabel('Enlace de la mesa').fill(`Entra a la mesa de poker: ${ana.url()}`);
  await foto(beto, '3-inicio');
  await beto.getByRole('button', { name: 'Entrar a la mesa' }).click();
  await beto.getByRole('button', { name: 'Pedir asiento' }).waitFor();
  assert.deepEqual(errores, []);
  console.log('PASA: instalar');
} catch (error) { console.log('Consola:', errores); throw error; } finally { await cerrar(); }
