import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash, randomBytes } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { crearMazo } from '../app/cartas.js';
import * as S from '../app/publico/sello.js';

const azar = () => randomBytes(32).toString('hex');
const real = t => createHash('sha256').update(t).digest('hex');
function manoSellada(n = 3, mano = 7) {
  const mesa = 'Mesa_de-prueba', secreto = azar();
  const aportes = Array.from({ length: n }, (_, i) => { const id = `j${(i * 7) % 5}-${i}`, aporte = azar(); return { id, aporte, sello: S.sellarAporte(mesa, mano, id, aporte) }; });
  if (n > 2) aportes[1].aporte = null; // selló y no reveló
  const orden = Array.from({ length: n }, (_, k) => ({ id: `${k}`, nombre: `Ñ${k}` }));
  const { mazo, selloSecreto, cartas, codigo } = S.sellarBaraja({ mesa, mano, secreto, aportes, orden });
  return { mesa, mano, secreto, aportes, orden, selloSecreto, cartas, codigo, mazo };
}

test('H es SHA-256 para cualquier largo y con acentos', () => {
  for (let n = 0; n < 300; n++) { const t = 'ñá'.repeat(n % 7) + 'x'.repeat(n); assert.equal(S.H(t), real(t)); }
  const largo = azar().repeat(200);
  assert.equal(S.H(largo), real(largo));
});
test('la baraja tiene las 52 cartas y depende de cada aporte y del secreto', () => {
  const m = manoSellada();
  assert.deepEqual(m.mazo.toSorted(), crearMazo().toSorted());
  assert.deepEqual(S.barajaDe(m), m.mazo);
  assert.deepEqual(S.barajaDe({ ...m, aportes: m.aportes.toReversed() }), m.mazo, 'el orden de llegada no importa');
  assert.notDeepEqual(S.barajaDe({ ...m, secreto: azar() }), m.mazo);
  assert.notDeepEqual(S.barajaDe({ ...m, aportes: m.aportes.map((a, i) => (i ? a : { ...a, aporte: azar() })) }), m.mazo);
});
test('barajado parejo: cada carta cae en cada zona con la misma frecuencia', () => {
  const veces = new Map();
  const N = 4000;
  for (let i = 0; i < N; i++) { const c = S.barajaDe({ mesa: 'm', mano: i, secreto: 'a'.repeat(64), aportes: [] })[0]; veces.set(c, (veces.get(c) ?? 0) + 1); }
  const esperado = N / 52;
  const chi = crearMazo().reduce((s, c) => s + ((veces.get(c) ?? 0) - esperado) ** 2 / esperado, 0);
  assert.ok(chi < 90, `chi² = ${chi}`); // 51 grados de libertad: pasar de 90 tiene menos de 0.1 % de probabilidad
});
test('una mano honesta cuadra; cualquier cambio se nota', () => {
  const m = manoSellada();
  assert.deepEqual(S.revisarMano(m), []);
  assert.ok(S.revisarMano({ ...m, secreto: azar() }).length);
  assert.ok(S.revisarMano({ ...m, codigo: azar() }).length);
  assert.ok(S.revisarMano({ ...m, aportes: m.aportes.map((a, i) => (i ? a : { ...a, aporte: azar() })) }).length);
  assert.ok(S.revisarMano({ ...m, aportes: m.aportes.slice(1) }).length);
  assert.ok(S.revisarMano({ ...m, orden: m.orden.toReversed() }).length);
});
test('el verificador independiente en Python llega a lo mismo', () => {
  const ruta = join(mkdtempSync(join(tmpdir(), 'poker-')), 'registro.json');
  const buenas = [2, 3, 6, 9].map((n, i) => manoSellada(n, i + 1));
  const correr = manos => { writeFileSync(ruta, JSON.stringify({ mesa: 'Mesa_de-prueba', manos })); return execFileSync('python3', ['-I', new URL('../app/publico/verificar.py', import.meta.url).pathname, ruta], { encoding: 'utf8' }); };
  const salida = correr([...buenas, { mano: 9, codigo: azar(), aportes: [], orden: [] }]);
  assert.equal(salida.match(/CORRECTA/g).length, 4);
  for (const m of buenas) assert.ok(salida.includes(`Ñ0: ${m.mazo[0]} ${m.mazo[m.orden.length]}`));
  assert.throws(() => correr([{ ...buenas[1], secreto: azar() }]));
});
