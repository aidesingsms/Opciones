// obsidian v1 — operaciones sobre el vault. Todo pasa por rutaSegura(): nada sale del vault.
// Antes de pisar, editar o borrar una nota se guarda la versión anterior en /datos/versiones
// (borrar = mover a /datos/papelera), así ningún cambio del conector es irrecuperable.

import fs from "node:fs/promises";
import path from "node:path";

const EXT_TEXTO = new Set([".md", ".txt", ".canvas", ".base", ".csv", ".json"]);
const OCULTAS = new Set([".obsidian", ".trash", ".stfolder", ".stversions", ".git"]);
const MAX_LEER = 400_000;          // bytes devueltos por obsidian_leer
const MAX_ESCRIBIR = 1_000_000;    // bytes por escritura
const MAX_ARCHIVOS_BUSQUEDA = 20_000;

export function crearVault({ raiz, dirVersiones, dirPapelera }) {
  const RAIZ = path.resolve(raiz);

  function marcaTiempo() {
    return new Date().toISOString().replace(/[:.]/g, "-");
  }

  // Convierte una ruta relativa del usuario en absoluta dentro del vault, o lanza error.
  async function rutaSegura(rel, { debeExistir = false, paraEscribir = false } = {}) {
    if (typeof rel !== "string") throw new Error("ruta inválida");
    const limpia = rel.replace(/\\/g, "/").replace(/^\/+/, "").trim();
    if (limpia.includes("\0")) throw new Error("ruta inválida");
    const abs = path.resolve(RAIZ, limpia);
    if (abs !== RAIZ && !abs.startsWith(RAIZ + path.sep)) throw new Error("la ruta sale del vault");
    const partes = path.relative(RAIZ, abs).split(path.sep);
    if (partes.some((p) => OCULTAS.has(p) || p === ".stignore")) throw new Error("carpeta reservada");
    if (paraEscribir && !EXT_TEXTO.has(path.extname(abs).toLowerCase())) {
      throw new Error(`solo se escriben archivos ${[...EXT_TEXTO].join(", ")}`);
    }
    // Evita escapar del vault con enlaces simbólicos: se revisa el padre real.
    const real = await realOPadre(abs);
    if (real !== RAIZ && !real.startsWith(RAIZ + path.sep)) throw new Error("la ruta sale del vault");
    if (debeExistir && !(await existe(abs))) throw new Error(`no existe: ${limpia}`);
    return abs;
  }

  async function realOPadre(dir) {
    let d = dir;
    for (;;) {
      const r = await fs.realpath(d).catch(() => null);
      if (r) return r;
      const arriba = path.dirname(d);
      if (arriba === d) return d;
      d = arriba;
    }
  }

  const relativa = (abs) => path.relative(RAIZ, abs).split(path.sep).join("/");

  async function* recorrer(dir) {
    let entradas;
    try { entradas = await fs.readdir(dir, { withFileTypes: true }); } catch { return; }
    for (const e of entradas) {
      if (OCULTAS.has(e.name) || e.name === ".stignore" || e.name.startsWith(".syncthing.")) continue;
      const abs = path.join(dir, e.name);
      if (e.isDirectory()) { yield* recorrer(abs); }
      else if (e.isFile()) { yield abs; }
    }
  }

  async function respaldar(abs, destinoBase) {
    const destino = path.join(destinoBase, marcaTiempo(), relativa(abs));
    await fs.mkdir(path.dirname(destino), { recursive: true });
    await fs.copyFile(abs, destino);
    return destino;
  }

  async function existe(abs) {
    return fs.stat(abs).then(() => true, () => false);
  }

  // ---------- herramientas ----------
  async function listar({ carpeta = "", recursivo = false } = {}) {
    const abs = await rutaSegura(carpeta, { debeExistir: true });
    if (recursivo) {
      const archivos = [];
      for await (const f of recorrer(abs)) {
        archivos.push(relativa(f));
        if (archivos.length >= 5000) break;
      }
      return { carpeta: relativa(abs) || "/", archivos: archivos.sort(), truncado: archivos.length >= 5000 };
    }
    const entradas = await fs.readdir(abs, { withFileTypes: true });
    const visibles = entradas.filter((e) => !OCULTAS.has(e.name) && e.name !== ".stignore" && !e.name.startsWith(".syncthing."));
    return {
      carpeta: relativa(abs) || "/",
      carpetas: visibles.filter((e) => e.isDirectory()).map((e) => e.name).sort(),
      archivos: visibles.filter((e) => e.isFile()).map((e) => e.name).sort(),
    };
  }

  async function leer({ ruta }) {
    const abs = await rutaSegura(ruta, { debeExistir: true });
    const st = await fs.stat(abs);
    if (!st.isFile()) throw new Error("no es un archivo");
    const buf = await fs.readFile(abs);
    const texto = buf.subarray(0, MAX_LEER).toString("utf8");
    return { ruta: relativa(abs), bytes: st.size, modificado: st.mtime.toISOString(), truncado: st.size > MAX_LEER, contenido: texto };
  }

  async function buscar({ texto, carpeta = "", max = 30 }) {
    const q = String(texto || "").trim().toLowerCase();
    if (q.length < 2) throw new Error("escribe al menos 2 letras para buscar");
    const tope = Math.min(Math.max(Number(max) || 30, 1), 100);
    const base = await rutaSegura(carpeta, { debeExistir: true });
    const resultados = [];
    let revisados = 0;
    for await (const f of recorrer(base)) {
      if (++revisados > MAX_ARCHIVOS_BUSQUEDA || resultados.length >= tope) break;
      const rel = relativa(f);
      const porNombre = rel.toLowerCase().includes(q);
      const ext = path.extname(f).toLowerCase();
      const lineas = [];
      if (EXT_TEXTO.has(ext)) {
        const contenido = await fs.readFile(f, "utf8").catch(() => "");
        contenido.split("\n").forEach((l, i) => {
          if (lineas.length < 5 && l.toLowerCase().includes(q)) lineas.push({ linea: i + 1, texto: l.trim().slice(0, 240) });
        });
      }
      if (porNombre || lineas.length) resultados.push({ ruta: rel, coincide_nombre: porNombre, lineas });
    }
    return { texto: q, encontrados: resultados.length, resultados };
  }

  async function recientes({ n = 20 } = {}) {
    const tope = Math.min(Math.max(Number(n) || 20, 1), 100);
    const lista = [];
    for await (const f of recorrer(RAIZ)) {
      const st = await fs.stat(f).catch(() => null);
      if (st) lista.push({ ruta: relativa(f), modificado: st.mtime.toISOString(), ms: st.mtimeMs });
    }
    lista.sort((a, b) => b.ms - a.ms);
    return { notas: lista.slice(0, tope).map(({ ruta, modificado }) => ({ ruta, modificado })) };
  }

  async function escribir({ ruta, contenido, sobrescribir = false }) {
    if (typeof contenido !== "string") throw new Error("falta el contenido");
    if (Buffer.byteLength(contenido) > MAX_ESCRIBIR) throw new Error("contenido demasiado grande");
    const abs = await rutaSegura(ruta, { paraEscribir: true });
    let respaldo = null;
    if (await existe(abs)) {
      if (!sobrescribir) throw new Error(`ya existe ${relativa(abs)}; usa sobrescribir=true, obsidian_anexar u obsidian_reemplazar`);
      respaldo = await respaldar(abs, dirVersiones);
    }
    await fs.mkdir(path.dirname(abs), { recursive: true });
    await fs.writeFile(abs, contenido, "utf8");
    return { ok: true, ruta: relativa(abs), creada: !respaldo, version_anterior_guardada: !!respaldo };
  }

  async function anexar({ ruta, texto }) {
    if (typeof texto !== "string" || !texto) throw new Error("falta el texto");
    if (Buffer.byteLength(texto) > MAX_ESCRIBIR) throw new Error("texto demasiado grande");
    const abs = await rutaSegura(ruta, { paraEscribir: true });
    const habia = await existe(abs);
    let prefijo = "";
    if (habia) {
      const actual = await fs.readFile(abs, "utf8");
      if (actual && !actual.endsWith("\n")) prefijo = "\n";
    } else {
      await fs.mkdir(path.dirname(abs), { recursive: true });
    }
    await fs.appendFile(abs, prefijo + texto, "utf8");
    return { ok: true, ruta: relativa(abs), creada: !habia };
  }

  async function reemplazar({ ruta, buscar: viejo, reemplazo }) {
    if (typeof viejo !== "string" || !viejo) throw new Error("falta el texto a buscar");
    if (typeof reemplazo !== "string") throw new Error("falta el reemplazo");
    const abs = await rutaSegura(ruta, { debeExistir: true, paraEscribir: true });
    const actual = await fs.readFile(abs, "utf8");
    const veces = actual.split(viejo).length - 1;
    if (veces !== 1) throw new Error(`el texto a buscar aparece ${veces} veces; debe aparecer exactamente 1`);
    await respaldar(abs, dirVersiones);
    await fs.writeFile(abs, actual.replace(viejo, () => reemplazo), "utf8");
    return { ok: true, ruta: relativa(abs), version_anterior_guardada: true };
  }

  async function mover({ origen, destino }) {
    const a = await rutaSegura(origen, { debeExistir: true });
    const b = await rutaSegura(destino);
    if (await existe(b)) throw new Error(`ya existe ${relativa(b)}`);
    if ((await fs.stat(a)).isFile() && path.extname(a).toLowerCase() !== path.extname(b).toLowerCase()) {
      throw new Error("no cambies la extensión del archivo");
    }
    await fs.mkdir(path.dirname(b), { recursive: true });
    await fs.rename(a, b);
    return { ok: true, origen: relativa(a), destino: relativa(b) };
  }

  async function borrar({ ruta }) {
    const abs = await rutaSegura(ruta, { debeExistir: true });
    if (abs === RAIZ) throw new Error("no se puede borrar el vault completo");
    const st = await fs.stat(abs);
    if (!st.isFile()) throw new Error("solo se borran notas una por una");
    await respaldar(abs, dirPapelera);
    await fs.unlink(abs);
    return { ok: true, ruta: relativa(abs), nota: "Se guardó una copia en la papelera del VPS (obsidian/datos/papelera)." };
  }

  return { listar, leer, buscar, recientes, escribir, anexar, reemplazar, mover, borrar };
}
