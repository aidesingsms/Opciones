// obsidian v1 — pruebas del módulo vault: node --test pruebas/
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { crearVault } from "../app/vault.mjs";

async function nuevo() {
  const d = await fs.mkdtemp(path.join(os.tmpdir(), "vault-"));
  await fs.mkdir(`${d}/vault/Diario`, { recursive: true });
  await fs.mkdir(`${d}/vault/.obsidian`);
  await fs.writeFile(`${d}/vault/Diario/hoy.md`, "SPY CALL 680\nnota");
  await fs.writeFile(`${d}/vault/.obsidian/app.json`, "{}");
  await fs.writeFile(`${d}/secreto.txt`, "x");
  return { d, v: crearVault({ raiz: `${d}/vault`, dirVersiones: `${d}/versiones`, dirPapelera: `${d}/papelera` }) };
}

test("no deja salir del vault ni entrar a .obsidian", async () => {
  const { d, v } = await nuevo();
  await assert.rejects(v.leer({ ruta: "../secreto.txt" }), /sale del vault/);
  await assert.rejects(v.leer({ ruta: ".obsidian/app.json" }), /reservada/);
  await assert.rejects(v.escribir({ ruta: "../x.md", contenido: "a" }), /sale del vault/);
  await fs.symlink(d, `${d}/vault/enlace`);
  await assert.rejects(v.leer({ ruta: "enlace/secreto.txt" }), /sale del vault/);
  await assert.rejects(v.escribir({ ruta: "enlace/nuevo.md", contenido: "a" }), /sale del vault/);
});

test("listar oculta .obsidian y buscar encuentra líneas", async () => {
  const { v } = await nuevo();
  const raiz = await v.listar({});
  assert.deepEqual(raiz.carpetas, ["Diario"]);
  const r = await v.buscar({ texto: "spy call" });
  assert.equal(r.resultados[0].ruta, "Diario/hoy.md");
  assert.equal(r.resultados[0].lineas[0].linea, 1);
});

test("escribir no pisa sin permiso y guarda versión anterior", async () => {
  const { d, v } = await nuevo();
  await assert.rejects(v.escribir({ ruta: "Diario/hoy.md", contenido: "nuevo" }), /ya existe/);
  const r = await v.escribir({ ruta: "Diario/hoy.md", contenido: "nuevo", sobrescribir: true });
  assert.equal(r.version_anterior_guardada, true);
  const vers = await fs.readdir(`${d}/versiones`, { recursive: true });
  assert.ok(vers.some((f) => f.endsWith("hoy.md")));
  await assert.rejects(v.escribir({ ruta: "a.exe", contenido: "x" }), /solo se escriben/);
});

test("anexar, reemplazar exacto, mover y borrar a la papelera", async () => {
  const { d, v } = await nuevo();
  await v.anexar({ ruta: "Diario/hoy.md", texto: "PUT 670" });
  assert.equal(await fs.readFile(`${d}/vault/Diario/hoy.md`, "utf8"), "SPY CALL 680\nnota\nPUT 670");
  await assert.rejects(v.reemplazar({ ruta: "Diario/hoy.md", buscar: "0", reemplazo: "1" }), /2 veces/);
  await v.reemplazar({ ruta: "Diario/hoy.md", buscar: "nota", reemplazo: "$& nota" });
  assert.match(await fs.readFile(`${d}/vault/Diario/hoy.md`, "utf8"), /\n\$& nota\n/);
  await v.mover({ origen: "Diario/hoy.md", destino: "Archivo/hoy.md" });
  await assert.rejects(v.mover({ origen: "Archivo/hoy.md", destino: "Archivo/hoy.txt" }), /extensión/);
  await v.borrar({ ruta: "Archivo/hoy.md" });
  await assert.rejects(fs.stat(`${d}/vault/Archivo/hoy.md`));
  const pap = await fs.readdir(`${d}/papelera`, { recursive: true });
  assert.ok(pap.some((f) => f.endsWith("hoy.md")));
  await assert.rejects(v.borrar({ ruta: "" }), /vault completo/);
});
