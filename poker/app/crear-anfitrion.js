// Crea la cuenta del anfitrión (o le cambia el PIN). Uso: docker exec -it poker node /app/crear-anfitrion.js
import { createInterface } from 'node:readline/promises';
import { Writable } from 'node:stream';
import { abrirAlmacen } from './almacen.js';

let ocultar = false;
const salida = new Writable({ write(texto, _, listo) { if (!ocultar) process.stdout.write(texto); listo(); } });
const rl = createInterface({ input: process.stdin, output: salida, terminal: true });
try {
  const nombre = await rl.question('Tu nombre en la mesa: ');
  process.stdout.write('PIN de 6 números (no se ve al escribir): ');
  ocultar = true;
  const pin = await rl.question('');
  ocultar = false;
  abrirAlmacen(process.env.POKER_DB ?? '/datos/poker.db').crearAnfitrion(nombre, pin);
  console.log('\nListo: ya puedes entrar y crear la mesa.');
} catch (error) {
  console.error(`\nNo se pudo: ${error.message}`);
  process.exitCode = 1;
} finally {
  rl.close();
}
