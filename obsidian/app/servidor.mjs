// obsidian v1 — servidor MCP del vault de Obsidian (servicio "obsidian-mcp" del VPS opciones.aidesing.com)
//
//  :8080  /obsidian-mcp/<TOKEN>/mcp  -> MCP (Streamable HTTP, sin sesión) para el conector de claude.ai
//  :8080  /salud                     -> solo red interna (Caddy solo pasa /obsidian-mcp/*)
//
// El vault llega desde el PC de Orlando por Syncthing (contenedor obsidian-sync).
// No toca brokers ni Telegram.

import http from "node:http";
import fs from "node:fs";
import crypto from "node:crypto";
import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import { ListToolsRequestSchema, CallToolRequestSchema } from "@modelcontextprotocol/sdk/types.js";
import { crearVault } from "./vault.mjs";

const DATOS = process.env.DATOS_DIR || "/datos";
const PUERTO = Number(process.env.PUERTO_MCP || 8080);
const log = (...a) => console.log(new Date().toISOString(), "[obsidian]", ...a);

function leerToken() {
  const t = fs.readFileSync(`${DATOS}/mcp_token`, "utf8").trim();
  if (t.length < 32) throw new Error("mcp_token demasiado corto");
  return t;
}
const RUTA_MCP = `/obsidian-mcp/${leerToken()}/mcp`;

const vault = crearVault({ raiz: `${DATOS}/vault`, dirVersiones: `${DATOS}/versiones`, dirPapelera: `${DATOS}/papelera` });

const cad = (descripcion) => ({ type: "string", description: descripcion });
const HERRAMIENTAS = [
  { name: "obsidian_listar", fn: vault.listar,
    description: "Lista carpetas y notas del vault de Obsidian de Orlando. Sin carpeta lista la raíz; con recursivo=true lista todas las notas debajo.",
    inputSchema: { type: "object", additionalProperties: false, properties: {
      carpeta: cad("Ruta relativa al vault, p. ej. 'Trading/Diario'. Vacío = raíz."), recursivo: { type: "boolean" } } } },
  { name: "obsidian_buscar", fn: vault.buscar,
    description: "Busca texto (sin distinguir mayúsculas) en el nombre y contenido de las notas. Devuelve rutas y líneas que coinciden.",
    inputSchema: { type: "object", additionalProperties: false, required: ["texto"], properties: {
      texto: cad("Texto a buscar (mínimo 2 letras)."), carpeta: cad("Limitar a esta carpeta."), max: { type: "integer", minimum: 1, maximum: 100 } } } },
  { name: "obsidian_leer", fn: vault.leer,
    description: "Lee una nota completa del vault (markdown).",
    inputSchema: { type: "object", additionalProperties: false, required: ["ruta"], properties: { ruta: cad("Ruta relativa, p. ej. 'Ideas/Plan.md'.") } } },
  { name: "obsidian_recientes", fn: vault.recientes,
    description: "Las notas modificadas más recientemente.",
    inputSchema: { type: "object", additionalProperties: false, properties: { n: { type: "integer", minimum: 1, maximum: 100 } } } },
  { name: "obsidian_escribir", fn: vault.escribir,
    description: "Crea una nota nueva (crea las carpetas que falten). Para reemplazar una nota existente entera pasa sobrescribir=true; la versión anterior se guarda en el VPS. Los cambios llegan al PC por Syncthing.",
    inputSchema: { type: "object", additionalProperties: false, required: ["ruta", "contenido"], properties: {
      ruta: cad("Ruta relativa terminada en .md (u otra extensión de texto)."), contenido: cad("Markdown completo de la nota."), sobrescribir: { type: "boolean" } } } },
  { name: "obsidian_anexar", fn: vault.anexar,
    description: "Añade texto al final de una nota (la crea si no existe). Ideal para diarios y bitácoras.",
    inputSchema: { type: "object", additionalProperties: false, required: ["ruta", "texto"], properties: { ruta: cad("Ruta relativa."), texto: cad("Texto a añadir.") } } },
  { name: "obsidian_reemplazar", fn: vault.reemplazar,
    description: "Edita una nota cambiando un fragmento exacto por otro. El fragmento debe aparecer exactamente 1 vez. Guarda la versión anterior.",
    inputSchema: { type: "object", additionalProperties: false, required: ["ruta", "buscar", "reemplazo"], properties: {
      ruta: cad("Ruta relativa."), buscar: cad("Texto exacto actual."), reemplazo: cad("Texto nuevo.") } } },
  { name: "obsidian_mover", fn: vault.mover,
    description: "Mueve o renombra una nota o carpeta dentro del vault. Ojo: no actualiza los [[enlaces]] de otras notas.",
    inputSchema: { type: "object", additionalProperties: false, required: ["origen", "destino"], properties: { origen: cad("Ruta actual."), destino: cad("Ruta nueva.") } } },
  { name: "obsidian_borrar", fn: vault.borrar,
    description: "Borra UNA nota del vault (también del PC vía Syncthing). Se guarda una copia en la papelera del VPS. Confirma con Orlando antes de usarla.",
    inputSchema: { type: "object", additionalProperties: false, required: ["ruta"], properties: { ruta: cad("Ruta relativa de la nota.") } } },
];
const POR_NOMBRE = new Map(HERRAMIENTAS.map((h) => [h.name, h]));

function servidorMcp() {
  const s = new Server({ name: "obsidian-vault", version: "1.0.0" }, { capabilities: { tools: {} } });
  s.setRequestHandler(ListToolsRequestSchema, async () => ({
    tools: HERRAMIENTAS.map(({ name, description, inputSchema }) => ({ name, description, inputSchema })),
  }));
  s.setRequestHandler(CallToolRequestSchema, async (req) => {
    const h = POR_NOMBRE.get(req.params.name);
    if (!h) return { isError: true, content: [{ type: "text", text: `Herramienta desconocida: ${req.params.name}` }] };
    try {
      const r = await h.fn(req.params.arguments || {});
      if (h.name !== "obsidian_leer" && h.name !== "obsidian_listar" && h.name !== "obsidian_buscar" && h.name !== "obsidian_recientes") {
        log(h.name, JSON.stringify({ ruta: r.ruta, origen: r.origen, destino: r.destino }));
      }
      return { content: [{ type: "text", text: JSON.stringify(r, null, 2) }] };
    } catch (e) {
      return { isError: true, content: [{ type: "text", text: String(e.message || e).slice(0, 300) }] };
    }
  });
  return s;
}

function iguales(a, b) {
  const x = Buffer.from(a), y = Buffer.from(b);
  return x.length === y.length && crypto.timingSafeEqual(x, y);
}

function leerCuerpo(req, max = 2_500_000) {
  return new Promise((resolve, reject) => {
    let n = 0; const partes = [];
    req.on("data", (d) => { n += d.length; if (n > max) { reject(new Error("cuerpo muy grande")); req.destroy(); } else partes.push(d); });
    req.on("end", () => resolve(Buffer.concat(partes).toString("utf8")));
    req.on("error", reject);
  });
}

function json(res, codigo, obj) {
  res.writeHead(codigo, { "Content-Type": "application/json; charset=utf-8" });
  res.end(JSON.stringify(obj));
}

const srv = http.createServer(async (req, res) => {
  const ruta = (req.url || "").split("?")[0];
  if (req.method === "GET" && ruta === "/salud") {
    const hayVault = fs.existsSync(`${DATOS}/vault`);
    return json(res, 200, { ok: hayVault });
  }
  if (!iguales(ruta, RUTA_MCP)) { res.writeHead(404); return res.end(); }
  if (req.method !== "POST") {
    res.writeHead(405, { Allow: "POST" });
    return res.end(JSON.stringify({ jsonrpc: "2.0", error: { code: -32000, message: "Método no permitido" }, id: null }));
  }
  let cuerpo;
  try { cuerpo = JSON.parse(await leerCuerpo(req)); } catch { return json(res, 400, { jsonrpc: "2.0", error: { code: -32700, message: "JSON inválido" }, id: null }); }
  const s = servidorMcp();
  const tr = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
  res.on("close", () => { tr.close(); s.close(); });
  try {
    await s.connect(tr);
    await tr.handleRequest(req, res, cuerpo);
  } catch (e) {
    log("error MCP:", e.message);
    if (!res.headersSent) json(res, 500, { jsonrpc: "2.0", error: { code: -32603, message: "Error interno" }, id: null });
  }
});

srv.listen(PUERTO, () => log(`MCP escuchando en :${PUERTO}`));
