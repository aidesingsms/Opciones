// Opciones panel backend (phase 1): login for a few family users, sessions, and the protected panel.
// Next phases add the market-data adapters (Webull, IBKR), the 24/7 trigger engine and the Claude review endpoint.
import express from 'express';
import session from 'express-session';
import createFileStore from 'session-file-store'; // sesiones-disco v1
import rateLimit from 'express-rate-limit';
import crypto from 'node:crypto';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { check } from './users.js';
import { callTool, bridgeHealth, SourceError, rateInfo, streamInfo } from './fuentes.js';
import { reviewJson, claudeReady } from './claude.js';
import * as reg from './registro.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.PORT || 3000);
const PROD = process.env.NODE_ENV === 'production';
if (PROD && !process.env.SESSION_SECRET) { console.error('Falta SESSION_SECRET en .env'); process.exit(1); }

const app = express();

// Lectura interna del estado para el servicio 'registro' (solo red Docker + token)
app.get('/interno/estado', (req, res) => {
  const tok = process.env.REGISTRO_TOKEN_MOTOR || '';
  if (!tok || req.get('x-forwarded-for') || req.get('authorization') !== 'Bearer ' + tok) return res.status(404).end();
  return ESTADO ? res.json(ESTADO) : res.status(204).end();
});

app.set('trust proxy', 1); // behind Caddy (HTTPS terminates there)
app.disable('x-powered-by');
app.use(express.urlencoded({ extended: false, limit: '10kb' }));
app.use(express.json({ limit: '2mb' })); // journal footprint docs and review prompts can be large

const FileStore = createFileStore(session); // sesiones-disco v1: sobreviven a reinicios
const SESSIONS_DIR = path.join(process.env.DATA_DIR || './data', 'sessions');
app.use(session({
  name: 'opc.sid',
  secret: process.env.SESSION_SECRET || crypto.randomBytes(32).toString('hex'),
  store: new FileStore({ path: SESSIONS_DIR, ttl: 3 * 24 * 3600, retries: 1, reapInterval: 3600, logFn: () => {} }),
  resave: false,
  saveUninitialized: false,
  rolling: true, // idle timeout: renewed on each request
  cookie: { httpOnly: true, sameSite: 'lax', secure: 'auto', maxAge: 3 * 24 * 3600e3 }, // secure on HTTPS (Caddy); plain on the internal network (engine)
}));

// rol-narrador v1: un usuario con rol 'narrador' solo ve Aidesing Market (/oficina/narrador/), sin el panel del bot
const NARRADOR_HOME = '/oficina/narrador/';
const narradorPuede = (uri) => {
  const p = String(uri || '').split('?')[0];
  if (!p || /\.\.|%|\/\/|\\/.test(p)) return false;            // nada de rutas raras o codificadas
  const q = p.toLowerCase();
  if (q === '/oficina/narrador' || q === '/oficina/nav.js') return true;
  return q.startsWith('/oficina/narrador/') && q !== '/oficina/narrador/bot' && !q.startsWith('/oficina/narrador/bot/');
};
app.use((req, res, next) => {
  if (req.session.user?.role !== 'narrador') return next();
  if (['/login', '/salir', '/api/yo'].includes(req.path)) return next();
  if (req.method === 'GET' && !req.path.startsWith('/api/')) return res.redirect(NARRADOR_HOME);
  return res.status(403).json({ error: { code: 'solo_narrador', message: 'Este usuario solo tiene acceso a Aidesing Market' } });
});

// 5 failed logins per 15 min per IP, then wait.
const loginLimiter = rateLimit({
  windowMs: 15 * 60e3, limit: 5, skipSuccessfulRequests: true, requestWasSuccessful: (req) => !!req.loginOk, // failures redirect (302), so mark success by hand
  standardHeaders: true, legacyHeaders: false,
  handler: (req, res) => res.redirect('/login?e=bloqueado'),
});

const needLogin = (req, res, next) => {
  if (req.session.user) return next();
  if (req.path.startsWith('/api/')) return res.status(401).json({ error: 'no_session' });
  return res.redirect('/login');
};
const needAdminJson = (req, res, next) => (req.session.user?.role === 'admin' ? next() : res.status(403).json({ error: { code: 'not_granted', message: 'Solo el administrador puede usar Claude' } }));

// Public health check says only up/down; the details (Webull calls, stream, Claude) need a session.
app.get('/salud', async (req, res) => {
  const webull = await bridgeHealth();
  if (!req.session.user) return res.json({ ok: true, webull });
  res.json({ ok: true, webull, consultasWebull: rateInfo(), streaming: await streamInfo(), claude: claudeReady(), at: new Date().toISOString() });
});

app.get('/login', (req, res) => {
  if (req.session.user) return res.redirect('/');
  res.sendFile(path.join(__dirname, 'public', 'login.html'));
});
app.post('/login', loginLimiter, (req, res) => {
  const u = check(req.body.usuario, req.body.clave);
  if (!u) return res.redirect('/login?e=1');
  req.loginOk = true;
  req.session.regenerate((err) => {
    if (err) return res.redirect('/login?e=1');
    req.session.user = u;
    console.log(`[login] ${u.username} (${u.role}) ${new Date().toISOString()}`);
    res.redirect('/');
  });
});
app.post('/salir', (req, res) => req.session.destroy(() => { res.clearCookie('opc.sid'); res.redirect('/login'); }));

app.get('/api/yo', needLogin, (req, res) => { // claude: an Anthropic key is configured
  const u = req.session.user;
  if (u.role === 'narrador') { // rol-narrador v1: Caddy (forward_auth) manda la ruta pedida en X-Forwarded-Uri
    const uri = req.get('x-forwarded-uri');
    if (!narradorPuede(uri)) {
      const esPagina = (req.get('x-forwarded-method') || 'GET') === 'GET' && uri && !/\/api\//.test(uri.split('?')[0]);
      return esPagina ? res.redirect(NARRADOR_HOME) : res.status(403).json({ error: { code: 'solo_narrador' } });
    }
  }
  res.json({ ...u, claude: claudeReady() });
});

// ---- market data for the panel ----
const SERVERS = new Set(['Webull', 'Interactive Brokers (IBKR)', 'Trading view', 'Crypto.com']);
app.post('/api/tool', needLogin, async (req, res) => {
  const { server, tool, args } = req.body || {};
  if (!SERVERS.has(server) || typeof tool !== 'string' || !/^[\w.-]{1,64}$/.test(tool)) return res.status(400).json({ error: { code: 'bad_request', message: 'Solicitud inválida' } });
  try { res.json({ data: await callTool(server, tool, args && typeof args === 'object' ? args : {}), at: Date.now() }); }
  catch (e) {
    const code = e instanceof SourceError ? e.code : 'error_servidor';
    if (!(e instanceof SourceError)) console.error('[tool]', server, tool, e.message);
    res.status(code === 'no_disponible' ? 404 : 502).json({ error: { code, message: e.message || 'Error' } });
  }
});

// ---- Claude review (admin only, max 30 per hour) ----
const claudeLimiter = rateLimit({ windowMs: 3600e3, limit: 30, standardHeaders: true, legacyHeaders: false,
  handler: (req, res) => res.status(429).json({ error: { code: 'rate_limited', message: 'Demasiadas revisiones en la última hora' } }) });
app.post('/api/claude', needLogin, needAdminJson, claudeLimiter, async (req, res) => {
  try { res.json({ data: await reviewJson((req.body || {}).prompt || '') }); }
  catch (e) { res.status(e.code === 'rate_limited' ? 429 : 502).json({ error: { code: e.code || 'claude_error', message: e.message } }); }
});

// ---- Analista IA (bot Vigía, red interna): solo admin, comparte el límite de 30/h de Claude ----
app.post('/api/analista', needLogin, needAdminJson, claudeLimiter, async (req, res) => {
  const { ticker, pregunta } = req.body || {};
  if (!/^[A-Za-z.]{1,8}$/.test(String(ticker || ''))) return res.status(400).json({ error: { code: 'ticker', message: 'Ticker inválido' } });
  try {
    const r = await fetch((process.env.BOT_URL || 'http://bot:8080') + '/analiza', {
      method: 'POST', signal: AbortSignal.timeout(90000),
      headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + (process.env.REGISTRO_TOKEN_MOTOR || '') },
      body: JSON.stringify({ ticker: String(ticker).toUpperCase(), pregunta: String(pregunta || '').slice(0, 500) }),
    });
    const j = await r.json();
    if (!j.ok) throw new Error(j.error || 'sin respuesta');
    res.json({ texto: j.texto });
  } catch (e) { res.status(502).json({ error: { code: 'analista', message: 'El analista no respondió: ' + e.message } }); }
});

// ---- shared trade journal (read: everyone; write: admin, others are silently ignored) ----
const isAdmin = (req) => ['admin', 'motor'].includes(req.session.user?.role); // journal writers: you and the 24/7 engine

// ---- 24/7 engine state: the engine (role motor) publishes, every screen reads ----
let ESTADO = null;
app.put('/api/estado', needLogin, (req, res) => {
  if (req.session.user.role !== 'motor') return res.status(403).json({ error: { code: 'solo_motor' } });
  ESTADO = { ...(req.body || {}), at: Date.now() }; res.json({ ok: true });
});
app.get('/api/estado', needLogin, (req, res) => (ESTADO ? res.json(ESTADO) : res.status(204).end()));
let MODO = (reg.getDoc('config-modo-v2') || {}).modo || 'MIXTO'; // kept across restarts; MIXTO is the default
app.get('/api/modo', needLogin, (req, res) => res.json({ modo: MODO }));
app.put('/api/modo', needLogin, (req, res) => {
  const m = (req.body || {}).modo;
  if (req.session.user.role !== 'admin') return res.status(403).json({ error: { code: 'solo_admin' } });
  if (!['MIXTO', 'RUPTURA', 'RETESTEO'].includes(m)) return res.status(400).json({ error: { code: 'modo' } });
  MODO = m; reg.setDoc('config-modo-v2', { kind: 'config', modo: m }); console.log('[modo] ' + m + ' por ' + req.session.user.username); res.json({ modo: MODO });
});
const okId = (id) => typeof id === 'string' && /^[\w.|:-]{1,200}$/.test(id);
app.get('/api/db/doc/:id', needLogin, (req, res) => okId(req.params.id) ? res.json({ data: reg.getDoc(req.params.id) }) : res.status(400).json({ error: { code: 'bad_id' } }));
app.put('/api/db/doc/:id', needLogin, (req, res) => { if (!okId(req.params.id)) return res.status(400).json({ error: { code: 'bad_id' } }); if (isAdmin(req)) reg.setDoc(req.params.id, req.body); res.json({ ok: true }); });
app.delete('/api/db/doc/:id', needLogin, (req, res) => { if (!okId(req.params.id)) return res.status(400).json({ error: { code: 'bad_id' } }); if (isAdmin(req)) reg.delDoc(req.params.id); res.json({ ok: true }); });
app.post('/api/db/query', needLogin, (req, res) => {
  const { field, op, value } = req.body || {};
  try { res.json({ docs: reg.query(String(field), String(op), value) }); } catch (e) { res.status(400).json({ error: { code: 'bad_query', message: e.message } }); }
});

app.get('/vendor/d3.min.js', needLogin, (req, res) => res.sendFile(path.join(__dirname, 'node_modules', 'd3', 'dist', 'd3.min.js')));

// Everything else requires a session: the panel itself and its assets.
// cadena-gex v1 · contexto-vix v1: lectura interna (solo GET, con login) de cadena y contexto
const proxyGet = (base) => async (req, res) => {
  try {
    const r = await fetch(base + req.url.replace(/^\/api\/(cadena|contexto)/, ''), { signal: AbortSignal.timeout(8000) });
    res.status(r.status).type(r.headers.get('content-type') || 'application/json').send(Buffer.from(await r.arrayBuffer()));
  } catch (e) { res.status(502).json({ error: { code: 'proxy', message: String((e && e.message) || e) } }); }
};
app.get(/^\/api\/cadena\//, needLogin, proxyGet(process.env.CADENA_URL || 'http://cadena:8300/api'));
app.get(/^\/api\/contexto\//, needLogin, proxyGet(process.env.CONTEXTO_URL || 'http://contexto:8300/api'));
app.use(needLogin, express.static(path.join(__dirname, 'private'), { index: 'index.html' }));

const server = app.listen(PORT, () => console.log(`Panel escuchando en :${PORT} (${PROD ? 'producción' : 'desarrollo'})`));
// keepalive-caddy v1: Node cierra conexiones inactivas a los 5 s y Caddy las reutiliza (502 'connection reset')
server.keepAliveTimeout = 125e3;
server.headersTimeout = 126e3;
