// Comprueba que cada <script> en línea de aidesing.html se puede analizar (sin ejecutarlo).
import { readFileSync } from 'node:fs'; import vm from 'node:vm';
const h = readFileSync(new URL('../aidesing.html', import.meta.url), 'utf8'); let n = 0;
for (const m of h.matchAll(/<script(?![^>]*src=)[^>]*>([\s\S]*?)<\/script>/g)) { new vm.Script(m[1]); n++; }
console.log('scripts válidos:', n);
