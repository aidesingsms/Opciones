// Users live in DATA_DIR/users.json: { "<username>": { hash, role, createdAt } }. Passwords are bcrypt hashes only.
import fs from 'node:fs';
import path from 'node:path';
import bcrypt from 'bcryptjs';

const DATA_DIR = process.env.DATA_DIR || './data';
const FILE = path.join(DATA_DIR, 'users.json');
export const ROLES = ['admin', 'lectura', 'motor', 'narrador']; // motor = the server's own 24/7 engine (not a person)

export function load() {
  try { return JSON.parse(fs.readFileSync(FILE, 'utf8')); } catch { return {}; }
}
function save(users) {
  fs.mkdirSync(DATA_DIR, { recursive: true });
  const tmp = FILE + '.tmp';
  fs.writeFileSync(tmp, JSON.stringify(users, null, 2), { mode: 0o600 });
  fs.renameSync(tmp, FILE);
}
export const normalize = (u) => String(u || '').trim().toLowerCase();

export function setUser(username, password, role) {
  const u = normalize(username);
  if (!/^[a-z0-9._-]{3,32}$/.test(u)) throw new Error('Usuario inválido: 3-32 letras, números, punto, guion');
  if (!ROLES.includes(role)) throw new Error('Rol inválido: ' + ROLES.join(' o '));
  const users = load();
  users[u] = { hash: bcrypt.hashSync(password, 12), role, createdAt: users[u]?.createdAt || new Date().toISOString() };
  save(users);
  return u;
}
export function removeUser(username) {
  const users = load(), u = normalize(username);
  if (!users[u]) return false;
  delete users[u]; save(users); return true;
}

// Constant-ish time: always run one bcrypt compare, even for unknown users.
const DUMMY = bcrypt.hashSync('dummy-password-for-timing', 12);
export function check(username, password) {
  const users = load(), u = normalize(username), rec = users[u];
  const ok = bcrypt.compareSync(String(password || ''), rec ? rec.hash : DUMMY);
  return ok && rec ? { username: u, role: rec.role } : null;
}
