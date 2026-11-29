// Shared trade journal (one store for the household): DATA_DIR/registro.json { "<docId>": {...} }.
// Writes are debounced and atomic; only admins write (enforced in server.js).
import fs from 'node:fs';
import path from 'node:path';

const FILE = path.join(process.env.DATA_DIR || './data', 'registro.json');
let docs = {};
try { docs = JSON.parse(fs.readFileSync(FILE, 'utf8')); } catch { docs = {}; }
let timer = null;
function flush() {
  timer = null;
  const tmp = FILE + '.tmp';
  fs.mkdirSync(path.dirname(FILE), { recursive: true });
  fs.writeFileSync(tmp, JSON.stringify(docs), { mode: 0o600 });
  fs.renameSync(tmp, FILE);
}
const schedule = () => { if (!timer) timer = setTimeout(flush, 2000); };
process.on('SIGTERM', () => { if (timer) { clearTimeout(timer); flush(); } process.exit(0); });

export const getDoc = (id) => docs[id] ?? null;
export function setDoc(id, data) { docs[id] = data; schedule(); }
export function delDoc(id) { delete docs[id]; schedule(); }
export function query(field, op, value) {
  const ok = op === '==' ? (v) => v === value : op === '<' ? (v) => v < value : op === '>' ? (v) => v > value : op === '>=' ? (v) => v >= value : op === '<=' ? (v) => v <= value : null;
  if (!ok) throw new Error('Operador no soportado: ' + op);
  return Object.entries(docs).filter(([, d]) => d && ok(d[field])).map(([id, data]) => ({ id, data }));
}
