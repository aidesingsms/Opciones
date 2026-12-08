// etrade v3 — Puente MCP de solo lectura para E*TRADE (servicio "etrade" del VPS opciones.aidesing.com)
//
//  :8080  /etrade-mcp/<TOKEN>/mcp  -> MCP (Streamable HTTP, sin sesión) para el conector de claude.ai
//  :8081  /salud /estado /auth/start /auth/finish /renew  -> solo red interna (lo usa Vigía)
//
// Reglas: solo lectura. Las herramientas de órdenes NUNCA se exponen (ETRADE_ALLOW_ORDERS se fuerza a 0
// y además hay lista blanca aquí). Telegram: solo sendMessage (Vigía es el único que lee getUpdates).

import http from "node:http";
import fs from "node:fs";
import crypto from "node:crypto";
import { execFile } from "node:child_process";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";
import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import { ListToolsRequestSchema, CallToolRequestSchema } from "@modelcontextprotocol/sdk/types.js";
import { crearMercado } from "./mercado.mjs"; // etrade v2

const DIR_CFG = process.env.ETRADE_CFG_DIR || "/config";
const HOME = process.env.HOME || "/datos";
const PKG = process.env.ETRADE_PKG_DIR || "/srv/node_modules/etrade-mcp/dist";
const PUERTO_MCP = Number(process.env.PUERTO_MCP || 8080);
const PUERTO_ADMIN = Number(process.env.PUERTO_ADMIN || 8081);

const SOLO_LECTURA = new Set([
  "etrade_list_accounts", "etrade_get_balance", "etrade_get_portfolio",
  "etrade_list_transactions", "etrade_get_transaction", "etrade_list_orders", "etrade_snapshot",
]);

// etrade v3 — herramientas propias del puente (datos de mercado, solo lectura)
const HERRAMIENTAS_MERCADO = [
  {
    name: "etrade_quote",
    description: "Cotización de E*TRADE para 1 a 25 símbolos: último, bid/ask, volumen, apertura/máximo/mínimo, cambio. Acciones/ETF: SPY. Opciones: SPY:2026:12:02:CALL:680.",
    inputSchema: { type: "object", additionalProperties: false, required: ["simbolos"],
      properties: { simbolos: { type: "array", minItems: 1, maxItems: 25, items: { type: "string" } } } },
  },
  {
    name: "etrade_option_expirations",
    description: "Vencimientos de opciones disponibles (desde hoy) para un símbolo, con DTE. Úsalo para elegir 0DTE/1DTE antes de etrade_option_chain.",
    inputSchema: { type: "object", additionalProperties: false, required: ["simbolo"],
      properties: { simbolo: { type: "string" } } },
  },
  {
    name: "etrade_option_chain",
    description: "Cadena de opciones de E*TRADE alrededor del ATM: por strike, CALL y/o PUT con bid/ask/mid, último, volumen, OI, IV y griegas (delta, gamma, theta, vega). Sin vencimiento usa el más cercano (0DTE si hay); sin strike_cerca usa el último precio.",
    inputSchema: { type: "object", additionalProperties: false, required: ["simbolo"],
      properties: {
        simbolo: { type: "string" },
        vencimiento: { type: "string", description: "AAAA-MM-DD. Por defecto el más cercano." },
        lado: { type: "string", enum: ["CALL", "PUT", "CALLPUT"], description: "Por defecto CALLPUT." },
        strike_cerca: { type: "number", description: "Centra la cadena en este strike. Por defecto el último precio." },
        num_strikes: { type: "integer", minimum: 1, maximum: 40, description: "Por defecto 10." },
      } },
  },
];
const NOMBRES_MERCADO = new Set(HERRAMIENTAS_MERCADO.map((t) => t.name));

// etrade v3 — E*TRADE responde sin cuerpo cuando no hay posiciones: se devuelve una lista vacía clara.
function normalizarPortafolio(nombre, r) {
  if (nombre !== "etrade_get_portfolio" || !r || r.isError) return r;
  const texto = (r.content || []).map((c) => c.text || "").join("").trim();
  if (texto === "{}" || texto === "") {
    return { content: [{ type: "text", text: JSON.stringify({ PortfolioResponse: { AccountPortfolio: [] }, posiciones: 0, nota: "Sin posiciones abiertas en esta cuenta." }, null, 2) }] };
  }
  return r;
}

const log = (...a) => console.log(new Date().toISOString(), "[etrade]", ...a);

// ---------- config.toml (clave = valor) ----------
function leerConfig() {
  const cfg = { entorno: "sandbox", renovar_cada_min: 90, aviso_hora: "08:30", aviso_dias: "1-5", avisar_telegram: true };
  try {
    for (const linea of fs.readFileSync(`${DIR_CFG}/config.toml`, "utf8").split("\n")) {
      const m = linea.replace(/#.*$/, "").match(/^\s*([a-z_]+)\s*=\s*(.+?)\s*$/);
      if (!m) continue;
      let v = m[2].replace(/^"(.*)"$/, "$1");
      if (v === "true") v = true; else if (v === "false") v = false; else if (/^\d+$/.test(v)) v = Number(v);
      cfg[m[1]] = v;
    }
  } catch { log("sin config.toml, uso valores por defecto"); }
  cfg.entorno = cfg.entorno === "prod" ? "prod" : "sandbox";
  return cfg;
}
const CFG = leerConfig();

function leerTokenMcp() {
  const t = fs.readFileSync(`${HOME}/mcp_token`, "utf8").trim();
  if (t.length < 32) throw new Error("mcp_token demasiado corto");
  return t;
}
const TOKEN = leerTokenMcp();
const RUTA_MCP = `/etrade-mcp/${TOKEN}/mcp`;

// Entorno para los procesos de etrade-mcp: solo lo necesario, órdenes forzadas a apagado.
function envEtrade() {
  const e = { PATH: process.env.PATH, HOME, ETRADE_ENV: CFG.entorno, ETRADE_ALLOW_ORDERS: "0" };
  for (const k of ["ETRADE_SANDBOX_API_KEY", "ETRADE_SANDBOX_API_KEY_SECRET", "ETRADE_PROD_API_KEY", "ETRADE_PROD_API_SECRET"]) {
    if (process.env[k]) e[k] = process.env[k];
  }
  return e;
}
function hayLlaves() {
  const e = envEtrade();
  return CFG.entorno === "prod" ? !!(e.ETRADE_PROD_API_KEY && e.ETRADE_PROD_API_SECRET)
                                : !!(e.ETRADE_SANDBOX_API_KEY && e.ETRADE_SANDBOX_API_KEY_SECRET);
}

// ---------- estado del token de E*TRADE ----------
const rutaToken = () => `${HOME}/.config/etrade-mcp/tokens.${CFG.entorno}.json`;
function estadoToken() {
  try {
    const t = JSON.parse(fs.readFileSync(rutaToken(), "utf8"));
    const vence = new Date(t.expires_at_midnight_et);
    return { existe: true, valido: Date.now() < vence.getTime(), vence: t.expires_at_midnight_et, obtenido: t.obtained_at };
  } catch { return { existe: false, valido: false }; }
}

function correrCli(bin, args = [], ms = 30000) {
  return new Promise((resolve) => {
    execFile(process.execPath, [`${PKG}/${bin}`, ...args], { env: envEtrade(), cwd: HOME, timeout: ms },
      (err, stdout, stderr) => resolve({ codigo: err ? (err.code ?? 1) : 0, stdout: String(stdout).trim(), stderr: String(stderr).trim() }));
  });
}

// ---------- cliente stdio hacia etrade-mcp ----------
let cliente = null;
let conectando = null;
async function obtenerCliente() {
  if (cliente) return cliente;
  if (conectando) return conectando;
  conectando = (async () => {
    const tr = new StdioClientTransport({ command: process.execPath, args: [`${PKG}/mcp.js`], env: envEtrade(), cwd: HOME, stderr: "inherit" });
    const c = new Client({ name: "puente-etrade", version: "1.0.0" });
    tr.onclose = () => { log("etrade-mcp se cerró; se reconecta en la próxima llamada"); cliente = null; };
    await c.connect(tr);
    log(`conectado a etrade-mcp (entorno=${CFG.entorno})`);
    cliente = c;
    return c;
  })().finally(() => { conectando = null; });
  return conectando;
}

function servidorMcp() {
  const s = new Server({ name: "etrade-solo-lectura", version: "1.0.0" }, { capabilities: { tools: {} } });
  s.setRequestHandler(ListToolsRequestSchema, async () => {
    const c = await obtenerCliente();
    const r = await c.listTools();
    return { tools: [...r.tools.filter((t) => SOLO_LECTURA.has(t.name)), ...HERRAMIENTAS_MERCADO] }; // etrade v3
  });
  s.setRequestHandler(CallToolRequestSchema, async (req) => {
    const nombre = req.params.name;
    if (NOMBRES_MERCADO.has(nombre)) { // etrade v3
      const args = req.params.arguments || {};
      try {
        const fn = { etrade_quote: mercado.cotizar, etrade_option_expirations: mercado.vencimientosTool, etrade_option_chain: mercado.cadena }[nombre];
        return { content: [{ type: "text", text: JSON.stringify(await fn(args), null, 2) }] };
      } catch (e) {
        log(`${nombre} falló:`, e.message);
        return { isError: true, content: [{ type: "text", text: String(e.message || e).slice(0, 400) }] };
      }
    }
    if (!SOLO_LECTURA.has(nombre)) {
      return { isError: true, content: [{ type: "text", text: `Herramienta '${nombre}' bloqueada: este conector es solo lectura.` }] };
    }
    const est = estadoToken();
    if (!est.valido) {
      return { isError: true, content: [{ type: "text", text: "La sesión de E*TRADE no está activa (vence a medianoche ET). Pídele a Orlando que escriba /etrade en Vigía (Telegram) para iniciar sesión." }] };
    }
    const c = await obtenerCliente();
    return normalizarPortafolio(nombre, await c.callTool({ name: nombre, arguments: req.params.arguments || {} })); // etrade v3
  });
  return s;
}

function iguales(a, b) {
  const x = Buffer.from(a), y = Buffer.from(b);
  return x.length === y.length && crypto.timingSafeEqual(x, y);
}

function leerCuerpo(req, max = 1_000_000) {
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

// ---------- :8080 MCP público (detrás de Caddy) ----------
const srvMcp = http.createServer(async (req, res) => {
  const ruta = (req.url || "").split("?")[0];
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

// ---------- Telegram (solo sendMessage) ----------
async function telegram(texto) {
  const tok = process.env.TELEGRAM_BOT_TOKEN, chat = process.env.TELEGRAM_CHAT_ID;
  if (!CFG.avisar_telegram || !tok || !chat) return;
  try {
    await fetch(`https://api.telegram.org/bot${tok}/sendMessage`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chat_id: chat, text: texto, disable_web_page_preview: true }),
      signal: AbortSignal.timeout(10000),
    });
  } catch (e) { log("telegram falló:", e.message); }
}

// etrade v2 — datos de mercado (/prima) y cierre del día (/resumen); solo lectura
const mercado = crearMercado({
  PKG, envEtrade, estadoToken, log,
  llamarHerramienta: async (nombre, args) => {
    if (!SOLO_LECTURA.has(nombre)) throw new Error(`herramienta ${nombre} bloqueada`);
    const c = await obtenerCliente();
    return await c.callTool({ name: nombre, arguments: args || {} });
  },
});

// ---------- :8081 admin interno (Vigía) ----------
const srvAdmin = http.createServer(async (req, res) => {
  const ruta = (req.url || "").split("?")[0];
  try {
    if (req.method === "GET" && ruta === "/salud") return json(res, 200, { ok: true });
    if (req.method === "GET" && ruta === "/estado") {
      return json(res, 200, { ok: true, entorno: CFG.entorno, llaves: hayLlaves(), token: estadoToken() });
    }
    if (req.method === "POST" && ruta === "/auth/start") {
      if (!hayLlaves()) return json(res, 200, { ok: false, error: `Faltan las llaves de ${CFG.entorno} en /opt/opciones/.env` });
      const r = await correrCli("auth-start.js");
      const url = r.stdout.split("\n").find((l) => l.startsWith("https://"));
      if (r.codigo !== 0 || !url) { log("auth-start falló:", r.stderr.slice(-300)); return json(res, 200, { ok: false, error: "E*TRADE no entregó el link (revisa logs del servicio etrade)" }); }
      return json(res, 200, { ok: true, url, entorno: CFG.entorno });
    }
    if (req.method === "POST" && ruta === "/auth/finish") {
      let v = "";
      try { v = String(JSON.parse(await leerCuerpo(req, 10000)).verificador || "").trim(); } catch {}
      if (!/^[A-Za-z0-9]{4,10}$/.test(v)) return json(res, 200, { ok: false, error: "Código inválido" });
      const r = await correrCli("auth-finish.js", [v]);
      if (r.codigo !== 0) { log("auth-finish falló:", r.stderr.slice(-300)); return json(res, 200, { ok: false, error: "E*TRADE rechazó el código (¿vencido? vuelve a pedir /etrade)" }); }
      avisoEnviado = ""; fallaRenovacion = false;
      return json(res, 200, { ok: true, token: estadoToken() });
    }
    if (req.method === "POST" && ruta === "/renew") {
      const r = await renovar();
      return json(res, 200, r);
    }
    if (req.method === "GET" && (ruta === "/prima" || ruta === "/resumen")) { // etrade v2
      const q = new URL(req.url, "http://x").searchParams;
      try {
        if (ruta === "/prima") return json(res, 200, await mercado.prima({ ticker: q.get("ticker"), lado: q.get("lado"), precio: q.get("precio") }));
        return json(res, 200, await mercado.resumen(q.get("fecha")));
      } catch (e) {
        log(`${ruta} falló:`, e.message);
        return json(res, 200, { ok: false, error: String(e.message || e).slice(0, 300) });
      }
    }
    res.writeHead(404); res.end();
  } catch (e) {
    log("error admin:", e.message);
    json(res, 500, { ok: false, error: "error interno" });
  }
});

// ---------- renovación y aviso diario ----------
function ahoraET() {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", hour12: false, weekday: "short", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  }).formatToParts(new Date()).map((x) => [x.type, x.value]));
  const dias = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };
  return { fecha: `${p.year}-${p.month}-${p.day}`, hm: `${p.hour === "24" ? "00" : p.hour}:${p.minute}`, dow: dias[p.weekday] };
}
function diaHabilAviso(dow) {
  const m = String(CFG.aviso_dias).match(/^(\d)-(\d)$/);
  return m ? dow >= Number(m[1]) && dow <= Number(m[2]) : true;
}

let ultimaRenovacion = Date.now();
let fallaRenovacion = false;
let avisoEnviado = "";

async function renovar() {
  const est = estadoToken();
  if (!est.valido) return { ok: false, error: "No hay sesión activa que renovar" };
  const r = await correrCli("auth-renew-cli.js");
  ultimaRenovacion = Date.now();
  if (r.codigo === 0) { log("token renovado"); fallaRenovacion = false; return { ok: true, token: estadoToken() }; }
  log("renovación falló:", r.stderr.slice(-300));
  if (!fallaRenovacion) {
    fallaRenovacion = true;
    await telegram("⚠️ E*TRADE: no pude renovar la sesión. Escribe /etrade en Vigía para volver a entrar.");
  }
  return { ok: false, error: "E*TRADE no renovó la sesión; hace falta /etrade" };
}

setInterval(async () => {
  try {
    const { fecha, hm, dow } = ahoraET();
    const est = estadoToken();
    if (est.valido && Date.now() - ultimaRenovacion >= Number(CFG.renovar_cada_min) * 60000) await renovar();
    if (!est.valido && hm >= CFG.aviso_hora && hm < "12:00" && diaHabilAviso(dow) && avisoEnviado !== fecha && hayLlaves()) {
      avisoEnviado = fecha;
      await telegram("🔐 E*TRADE: la sesión de hoy no está activa. Escribe /etrade en Vigía para conectar el conector de Claude.");
    }
  } catch (e) { log("error en el ciclo:", e.message); }
}, 60000);

srvMcp.listen(PUERTO_MCP, () => log(`MCP escuchando en :${PUERTO_MCP} (entorno=${CFG.entorno}, solo lectura)`));
srvAdmin.listen(PUERTO_ADMIN, () => log(`admin escuchando en :${PUERTO_ADMIN}`));
