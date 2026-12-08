// Manage panel users from the server shell.
//   node adduser.js add <usuario> <admin|lectura|narrador>   -> creates/resets the user and prints a random password once
//   node adduser.js del <usuario>
//   node adduser.js list
import crypto from 'node:crypto';
import { setUser, removeUser, load } from './users.js';

const [cmd, name, role] = process.argv.slice(2);
try {
  if (cmd === 'add') {
    // 16 chars from an unambiguous alphabet (no 0/O, 1/l/I).
    const abc = 'abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789';
    const pw = Array.from(crypto.randomBytes(16), (b) => abc[b % abc.length]).join('');
    const u = setUser(name, pw, role || 'lectura');
    console.log(`Usuario: ${u}\nRol: ${role || 'lectura'}\nContraseña: ${pw}\n(Se muestra solo esta vez. Guárdala en tu gestor de contraseñas.)`);
  } else if (cmd === 'set') { // set <usuario> <rol> with the password from env NEW_PASS (used by instalar.sh for the engine user)
    if (!process.env.NEW_PASS) throw new Error('Falta NEW_PASS');
    console.log('Usuario listo: ' + setUser(name, process.env.NEW_PASS, role || 'lectura'));
  } else if (cmd === 'del') {
    console.log(removeUser(name) ? 'Usuario borrado: ' + name : 'No existe: ' + name);
  } else if (cmd === 'list') {
    const users = load();
    for (const [u, r] of Object.entries(users)) console.log(`${u}\t${r.role}\tcreado ${r.createdAt}`);
    if (!Object.keys(users).length) console.log('(sin usuarios)');
  } else {
    console.log('Uso: node adduser.js add <usuario> <admin|lectura|narrador> | del <usuario> | list');
    process.exitCode = 1;
  }
} catch (e) { console.error('Error: ' + e.message); process.exitCode = 1; }
