// 24/7 trigger engine: keeps the panel open in a headless browser as user "motor", 24 hours a day.
// The page computes triggers with the panel's own rules and publishes them to the server (/api/estado).
// Watchdog: relaunch on crash, reload when the published state goes stale, fresh reload every day before the open.
import { chromium } from 'playwright';

const BASE = process.env.APP_URL || 'http://app:3000';
const USER = process.env.MOTOR_USER || 'motor', PASS = process.env.MOTOR_PASS;
if (!PASS) { console.error('Falta MOTOR_PASS en .env'); process.exit(1); }

const log = (...a) => console.log(new Date().toISOString(), ...a);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const ny = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const nyNow = () => { const p = Object.fromEntries(ny.formatToParts(new Date()).map((x) => [x.type, x.value])); return { wd: p.weekday, min: Number(p.hour) * 60 + Number(p.minute) }; };

async function session() {
  const browser = await chromium.launch({ args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  try {
    const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
    let errs = 0;
    page.on('pageerror', (e) => { if (++errs <= 20) log('[pagina] error:', String(e).slice(0, 200)); });
    page.on('crash', () => log('[pagina] se cayó'));

    await page.goto(BASE + '/login', { waitUntil: 'domcontentloaded' });
    await page.fill('input[name=usuario]', USER);
    await page.fill('input[name=clave]', PASS);
    await Promise.all([page.waitForURL((u) => !u.pathname.startsWith('/login'), { timeout: 20000 }), page.click('button[type=submit]')]);
    await page.goto(BASE + '/?motor=1', { waitUntil: 'domcontentloaded' });
    log('[motor] panel abierto como', USER);

    const started = Date.now(); let lastReloadKey = null;
    for (;;) {
      await sleep(60000);
      if (page.isClosed()) throw new Error('página cerrada');
      // Published state must be fresh (the page publishes at least every 30 s).
      const age = await page.evaluate(async () => { try { const r = await fetch('/api/estado'); if (r.status !== 200) return null; const s = await r.json(); return Date.now() - s.at; } catch { return null; } }).catch(() => null);
      if (Date.now() - started > 180000 && (age == null || age > 180000)) throw new Error('estado sin publicar hace ' + Math.round((age ?? 0) / 1000) + ' s');
      // Fresh page every trading day: 9:20 ET (before the open) and 16:20 ET (after the close).
      const { wd, min } = nyNow(), key = wd + (min >= 980 ? 'pm' : 'am');
      if (!['Sat', 'Sun'].includes(wd) && ((min >= 560 && min < 565) || (min >= 980 && min < 985)) && lastReloadKey !== key) {
        lastReloadKey = key; log('[motor] recarga programada'); await page.reload({ waitUntil: 'domcontentloaded' });
      }
    }
  } finally { await browser.close().catch(() => {}); }
}

for (;;) {
  try { await session(); } catch (e) { log('[motor] reinicio:', e.message); }
  await sleep(10000);
}
