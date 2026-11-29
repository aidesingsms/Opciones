#!/usr/bin/env python3
"""
Noticias · agente 24/7 del VPS (solo informa, NUNCA opera ni cambia reglas).

Qué hace en cada ciclo:
  1. Titulares de Webull por ticker y por tema (Fed, petróleo, aranceles, CPI, guerra...).
  2. Calendario macro del día (FOMC, CPI, empleo, inventarios de crudo) con avisos antes del dato.
  3. Petróleo, bonos y dólar (USO, TLT, UUP): avisa si se mueven fuerte en 15 min.
  4. Compras grandes: actividad inusual de Webull y flujo de capital (órdenes grandes).
  5. Juez IA (Haiku): impacto 0-100, sesgo CALL/PUT/NEUTRAL, tickers afectados. Solo con titulares nuevos.
  6. Contexto para el motor (opción A): por ticker deja sesgo y score en contexto.json y en /api/contexto,
     y a cada gatillo nuevo del registro le anota qué noticia había activa. Las reglas no cambian:
     eso lo mide el panel (R con noticia a favor / en contra / sin noticia).

Todo queda en datos/noticias.db. El panel se ve en /oficina/noticias/ (detrás del login del panel).
"""
import json, math, os, re, sqlite3, sys, threading, time, logging, urllib.request, urllib.error, urllib.parse, html
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

try:
    import tomllib
except ImportError:  # pragma: no cover
    import tomli as tomllib

ET = ZoneInfo("America/New_York")
log = logging.getLogger("noticias")
AQUI = os.path.dirname(os.path.abspath(__file__))

# ----------------------------------------------------------------- categorías (reglas, sin IA)
CATS = [
    ("FED", r"\bFed\b|FOMC|Powell|Warsh|Waller|Williams|Kashkari|Musalem|Beige Book|rate (hike|cut)|interest rate|"
            r"Federal Reserve|tasas"),
    ("PETROLEO", r"\boil\b|crude|OPEC|Brent|WTI|petr[oó]leo|barrel|EIA .*Crude|gasoline|refiner"),
    ("MACRO", r"\bCPI\b|\bPPI\b|\bPCE\b|inflation|payroll|nonfarm|jobless|unemployment|GDP|retail sales|ISM|JOLTS|"
              r"consumer (sentiment|confidence)|treasury yield|10-year|bond yield|recession"),
    ("ARANCELES", r"tariff|trade war|export (ban|control|restriction)|sanction|aranc"),
    ("GEOPOLITICA", r"\bwar\b|missile|attack|Iran|Israel|Russia|Ukraine|China .*Taiwan|Taiwan|strike on|ceasefire|"
                    r"geopolit|OTAN|NATO"),
    ("COMPRAS", r"acqui|merger|buyout|takeover|buyback|stake|to buy|deal (to|for)|invest(s|ment) \$|block trade|"
                r"whale|billion order|purchase agreement"),
    ("EMPRESA", r"earnings|guidance|revenue|EPS|downgrade|upgrade|price target|CEO|recall|lawsuit|SEC|FDA|launch"),
]
CATS = [(n, re.compile(p, re.I)) for n, p in CATS]
BASE_IMP = {"FED": 60, "MACRO": 55, "PETROLEO": 50, "GEOPOLITICA": 55, "ARANCELES": 55, "COMPRAS": 45, "EMPRESA": 40}
EVENTO_ALTO = re.compile(r"FOMC|Fed|Interest Rate|Powell|Beige Book|CPI|Consumer Price|PPI|Producer Price|PCE|"
                         r"Nonfarm|Non-Farm|Payrolls|Unemployment Rate|GDP|Retail Sales|ISM|JOLTS|Jobless|"
                         r"EIA Wkly Crude Stk|Crude Oil Inventor|Michigan", re.I)
INDICES = ("SPY", "QQQ", "IWM")
MERCADO = {"USO": "Petróleo", "TLT": "Bonos 20a (tasas)", "UUP": "Dólar"}


def ahora_et():
    return datetime.now(ET)


def parse_ts(s):
    if not s:
        return None
    s = str(s).strip().replace(" ", "T")
    s = re.sub(r"\.\d+", "", s)
    s = re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", s)
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(ET)


def lista(x):
    if isinstance(x, list):
        return x
    if isinstance(x, dict):
        for k in ("data", "result", "list", "items"):
            v = x.get(k)
            if isinstance(v, list):
                return v
            if isinstance(v, dict):
                return lista(v)
    return []


def num(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def esc(s):
    return html.escape(str(s or ""), quote=False)


# ----------------------------------------------------------------- base de datos
ESQUEMA = """
CREATE TABLE IF NOT EXISTS noticias (
  id TEXT PRIMARY KEY,
  ts_pub TEXT, ts_visto TEXT,
  titulo TEXT, titulo_es TEXT, resumen TEXT, fuente TEXT, url TEXT,
  sent_webull TEXT, relacionados TEXT, consulta TEXT,
  categoria TEXT,
  impacto INTEGER, sesgo TEXT, afecta TEXT, horizonte TEXT, razon TEXT,
  juez TEXT,                    -- IA / REGLAS / VIEJA
  enviado INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_not_visto ON noticias(ts_visto);
CREATE INDEX IF NOT EXISTS ix_not_pub ON noticias(ts_pub);
CREATE TABLE IF NOT EXISTS eventos (
  clave TEXT PRIMARY KEY, ts TEXT, nombre TEXT, fed INTEGER, alto INTEGER,
  previo TEXT, pronostico TEXT, actual TEXT, unidad TEXT, aviso30 INTEGER DEFAULT 0, aviso5 INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS mercado (sym TEXT, ts INTEGER, precio REAL, cambio_dia REAL, PRIMARY KEY (sym, ts));
CREATE TABLE IF NOT EXISTS inusual (clave TEXT PRIMARY KEY, ts TEXT, ticker TEXT, tipo TEXT, volumen REAL);
CREATE TABLE IF NOT EXISTS flujo (ticker TEXT, fecha TEXT, ts TEXT, grande_neto REAL, mediano_neto REAL,
  chico_neto REAL, total_neto REAL, PRIMARY KEY (ticker, fecha));
CREATE TABLE IF NOT EXISTS contexto_gatillos (
  gatillo_id INTEGER PRIMARY KEY, ts TEXT, ticker TEXT, direccion TEXT,
  score INTEGER, sesgo TEXT, relacion TEXT,      -- A_FAVOR / EN_CONTRA / SIN_NOTICIA / NEUTRAL
  evento_cerca TEXT, noticias TEXT
);
CREATE TABLE IF NOT EXISTS alertas (id INTEGER PRIMARY KEY, ts TEXT, tipo TEXT, texto TEXT, enviado INTEGER);
CREATE TABLE IF NOT EXISTS ia (id INTEGER PRIMARY KEY, ts TEXT, titulares INTEGER, tokens INTEGER, costo REAL, ok INTEGER);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""


class DB:
    def __init__(self, ruta):
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        self.ruta = ruta
        self.lock = threading.Lock()
        with self.con() as c:
            c.executescript(ESQUEMA)

    def con(self):
        c = sqlite3.connect(self.ruta, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        return c

    def q(self, sql, args=()):
        with self.con() as c:
            return [dict(r) for r in c.execute(sql, args)]

    def x(self, sql, args=()):
        with self.lock, self.con() as c:
            cur = c.execute(sql, args)
            return cur.lastrowid

    def get(self, k, d=None):
        r = self.q("select v from kv where k=?", (k,))
        return json.loads(r[0]["v"]) if r else d

    def set(self, k, v):
        self.x("insert or replace into kv values (?,?)", (k, json.dumps(v, default=str)))


# ----------------------------------------------------------------- Webull vía servicio datos
class Webull:
    def __init__(self, url):
        self.url = url.rstrip("/") + "/tool"
        self.estado = {}           # herramienta -> "ok" / mensaje de error
        self.llamadas = 0

    def tool(self, nombre, args, timeout=25):
        req = urllib.request.Request(self.url, data=json.dumps({"tool": nombre, "args": args}).encode(),
                                     headers={"Content-Type": "application/json"})
        self.llamadas += 1
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                j = json.loads(r.read().decode())
        except Exception as e:  # noqa: BLE001
            self.estado[nombre] = f"error: {str(e)[:80]}"
            raise
        if isinstance(j, dict) and j.get("ok") is False:
            self.estado[nombre] = f"{j.get('code')} {str(j.get('message'))[:80]}"
            raise RuntimeError(self.estado[nombre])
        self.estado[nombre] = "ok"
        return j.get("data") if isinstance(j, dict) and "data" in j and "ok" in j else j


# ----------------------------------------------------------------- IA (Haiku)
SIS_JUEZ = """Eres el agente de NOTICIAS de un trader intradía de opciones 0DTE/ITM (SPY, QQQ, TSLA, NVDA y otros).
Recibes titulares nuevos con su id. Para cada uno juzga si puede mover el precio HOY en las próximas horas.
Responde SOLO un arreglo JSON, sin texto extra, con un objeto por titular:
{"i": id, "impacto": 0-100, "sesgo": "CALL"|"PUT"|"NEUTRAL", "afecta": ["SPY",...], "horizonte": "minutos"|"horas"|"dias",
 "categorias": [...], "titulo_es": "traducción al español, máx 14 palabras", "razon": "por qué, en español, máx 20 palabras"}
"categorias" es la lista de temas de los que REALMENTE trata la noticia (0 a 2, la principal primero), elegidos solo de:
FED (Reserva Federal, tasas, funcionarios de la Fed), PETROLEO (crudo, OPEP, gasolina, energía), MACRO (datos económicos:
CPI, empleo, PIB, bonos, recesión), ARANCELES (aranceles, controles de exportación, sanciones comerciales),
GEOPOLITICA (guerras, ataques, conflictos entre países), COMPRAS (fusiones, adquisiciones, recompras, compras grandes de
acciones), EMPRESA (resultados, guía, CEO, analistas, productos, demandas de una empresa).
No marques un tema solo porque una palabra aparece de pasada en el resumen.
Guía de impacto: 80-100 = mueve el mercado entero ya (decisión de la Fed, CPI sorpresa, guerra, aranceles nuevos,
compra/fusión gigante de un ticker vigilado). 60-79 = mueve un ticker vigilado o el sector. 30-59 = contexto.
0-29 = ruido, opinión o noticia vieja/repetida.
CALL = favorece que suba; PUT = favorece que baje. "afecta" usa solo tickers de esta lista: {tickers}.
Noticias de Fed/macro/petróleo/geopolítica afectan a SPY y QQQ salvo que digan otra cosa.
Sé estricto: la mayoría de los titulares son ruido."""


class Juez:
    def __init__(self, cfg, db):
        self.c, self.db = cfg["ia"], db

    def gasto_hoy(self):
        r = self.db.q("select count(*) n, coalesce(sum(costo),0) usd from ia where ts like ?",
                      (ahora_et().strftime("%Y-%m-%d") + "%",))[0]
        return r["n"], r["usd"]

    def activa(self):
        if not self.c.get("activo", True) or not os.environ.get("ANTHROPIC_API_KEY"):
            return False
        n, usd = self.gasto_hoy()
        return n < self.c.get("max_llamadas_dia", 80) and usd < self.c.get("tope_diario_usd", 0.5)

    def juzgar(self, items, tickers):
        """items: [(i, titulo, resumen, fuente, relacionados)] -> {i: dict} o {} si falla."""
        lineas = [{"i": i, "titulo": t[:220], "resumen": (r or "")[:300], "fuente": f, "relacionados": rel}
                  for i, t, r, f, rel in items]
        body = json.dumps({
            "model": self.c.get("modelo", "claude-haiku-5-5"), "max_tokens": self.c.get("max_tokens", 4000),
            "system": [{"type": "text", "text": SIS_JUEZ.replace("{tickers}", ", ".join(tickers)),
                        "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": json.dumps(lineas, ensure_ascii=False)}]})
        req = urllib.request.Request(self.c.get("url", "https://api.anthropic.com/v1/messages"), data=body.encode(),
                                     headers={"x-api-key": os.environ.get("ANTHROPIC_API_KEY", ""),
                                              "anthropic-version": "2023-06-01", "content-type": "application/json"})
        ts = ahora_et().isoformat(timespec="seconds")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                resp = json.loads(r.read().decode())
        except Exception as e:  # noqa: BLE001
            log.warning("IA falló: %s", e)
            self.db.x("insert into ia (ts, titulares, tokens, costo, ok) values (?,?,?,?,0)", (ts, len(items), 0, 0.0))
            return {}
        u = resp.get("usage", {})
        tin = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
        tout = u.get("output_tokens", 0)
        costo = tin / 1e6 * self.c.get("usd_mtok_entrada", 1.0) + tout / 1e6 * self.c.get("usd_mtok_salida", 5.0)
        txt = "".join(b.get("text", "") for b in resp.get("content", []))
        m = re.search(r"\[.*\]", txt, re.S)
        out = {}
        try:
            for o in json.loads(m.group(0)) if m else []:
                if isinstance(o, dict) and "i" in o:
                    out[int(o["i"])] = o
        except (ValueError, TypeError):
            log.warning("IA devolvió JSON inválido: %s", txt[:200])
        self.db.x("insert into ia (ts, titulares, tokens, costo, ok) values (?,?,?,?,?)",
                  (ts, len(items), tin + tout, costo, 1 if out else 0))
        return out


# ----------------------------------------------------------------- Telegram (solo envía)
class Telegram:
    def __init__(self, cfg, db):
        self.c, self.db = cfg["telegram"], db
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.chat = os.environ.get("TELEGRAM_CHAT_ID", "")

    def listo(self):
        return bool(self.c.get("activo", True) and self.token and self.chat)

    def enviados_hoy(self):
        return self.db.q("select count(*) n from alertas where enviado=1 and ts like ?",
                         (ahora_et().strftime("%Y-%m-%d") + "%",))[0]["n"]

    def avisar(self, tipo, texto):
        ts = ahora_et().isoformat(timespec="seconds")
        enviado = 0
        if self.listo() and self.enviados_hoy() < self.c.get("max_dia", 25):
            datos = urllib.parse.urlencode({"chat_id": self.chat, "text": texto, "parse_mode": "HTML",
                                            "disable_web_page_preview": "true"}).encode()
            try:
                with urllib.request.urlopen(f"https://api.telegram.org/bot{self.token}/sendMessage", data=datos,
                                            timeout=15) as r:
                    enviado = 1 if json.loads(r.read().decode()).get("ok") else 0
            except Exception as e:  # noqa: BLE001
                log.warning("Telegram falló: %s", e)
        self.db.x("insert into alertas (ts, tipo, texto, enviado) values (?,?,?,?)", (ts, tipo, texto, enviado))
        return enviado



# ----------------------------------------------------------------- el agente
class Agente:
    def __init__(self, cfg):
        self.cfg = cfg
        self.db = DB(cfg["general"]["db"])
        self.wb = Webull(cfg["fuentes"]["datos_url"])
        self.juez = Juez(cfg, self.db)
        self.tg = Telegram(cfg, self.db)
        self.tickers = cfg["fuentes"]["tickers"]
        self.nucleo = cfg["fuentes"]["nucleo"]
        self.temas = cfg["fuentes"]["temas"]
        self.ciclo_n = 0
        self.ultimo_ciclo = None
        self.trabajando = False
        self.errores = []
        self._t = {}

    # --- utilidades de horario
    def en_sesion(self, d=None):
        d = d or ahora_et()
        if d.weekday() >= 5:
            return False
        m = d.hour * 60 + d.minute
        a, b = (int(x.split(":")[0]) * 60 + int(x.split(":")[1]) for x in self.cfg["general"]["horario_activo"])
        return a <= m < b

    def toca(self, clave, cada_s):
        if time.time() - self._t.get(clave, 0) >= cada_s:
            self._t[clave] = time.time()
            return True
        return False

    def err(self, donde, e):
        msg = f"{ahora_et():%H:%M} {donde}: {str(e)[:120]}"
        log.warning(msg)
        self.errores = ([msg] + self.errores)[:12]

    # --- 1. titulares
    def categoria(self, texto):
        cats = [n for n, rx in CATS if rx.search(texto)]
        return cats

    def reglas(self, n):
        """Juicio sin IA: impacto por categoría y sentimiento de Webull."""
        cats = (n["categoria"] or "").split(",") if n["categoria"] else []
        imp = max([BASE_IMP.get(c, 30) for c in cats] or [25])
        rel = [t for t in json.loads(n["relacionados"] or "[]") if t in self.tickers]
        txt = n["titulo"] or ""
        nombrados = [t for t in self.tickers if re.search(rf"\b{t}\b", txt)]
        afecta = set(rel + nombrados)
        if n["consulta"] in self.tickers:
            afecta.add(n["consulta"])
        afecta = sorted(afecta)
        if any(c in cats for c in ("FED", "MACRO", "PETROLEO", "GEOPOLITICA", "ARANCELES")) and not afecta:
            afecta = ["SPY", "QQQ"]
        if any(t in self.nucleo for t in afecta):
            imp += 10
        s = (n["sent_webull"] or "").upper()
        sesgo = "CALL" if s == "POSITIVE" else "PUT" if s == "NEGATIVE" else "NEUTRAL"
        if sesgo == "NEUTRAL":
            imp -= 10
        return {"impacto": max(0, min(85, imp)), "sesgo": sesgo, "afecta": afecta, "horizonte": "horas",
                "razon": "Juzgada por reglas (categoría + sentimiento Webull)"}

    def leer_titulares(self):
        nuevos = []
        consultas = []
        # núcleo en cada ciclo, el resto rotando; temas rotando de 3 en 3
        resto = [t for t in self.tickers if t not in self.nucleo]
        k = self.ciclo_n
        consultas += [("TICKER", t) for t in self.nucleo]
        if resto:
            consultas += [("TICKER", resto[(k * 2 + j) % len(resto)]) for j in range(min(2, len(resto)))]
        if self.temas:
            consultas += [("TEMA", self.temas[(k * 3 + j) % len(self.temas)]) for j in range(min(3, len(self.temas)))]
        hoy = ahora_et().strftime("%Y-%m-%d")
        ayer = (ahora_et() - timedelta(days=1)).strftime("%Y-%m-%d")
        for tipo, q in consultas:
            try:
                if tipo == "TICKER":
                    filas = lista(self.wb.tool("get_stock_news", {"symbol": q}))
                else:
                    filas = lista(self.wb.tool("search_news", {"keyword": q, "start_date": ayer, "end_date": hoy}))
            except Exception as e:  # noqa: BLE001
                self.err(f"noticias {q}", e)
                continue
            for x in filas[:15]:
                nid = str(x.get("news_id") or x.get("id") or x.get("url") or x.get("title"))
                if not x.get("title"):
                    continue
                nuevos.append((nid, x, q))
        return nuevos

    def procesar_titulares(self):
        crudos = self.leer_titulares()
        if not crudos:
            return 0
        vistos = {r["id"] for r in self.db.q(
            "select id from noticias where id in (%s)" % ",".join("?" * len(crudos)), [c[0] for c in crudos])}
        primera_vez = self.db.get("inicializado") is None
        ahora = ahora_et()
        max_edad = timedelta(minutes=self.cfg["general"].get("edad_max_min", 240))
        pend = []
        hechos = set()
        for nid, x, q in crudos:
            if nid in vistos or nid in hechos:
                continue
            hechos.add(nid)
            pub = parse_ts(x.get("publish_time"))
            texto = f"{x.get('title', '')} {x.get('summary') or ''}"
            n = {"id": nid, "ts_pub": pub.isoformat(timespec="seconds") if pub else None,
                 "ts_visto": ahora.isoformat(timespec="seconds"), "titulo": x.get("title", "")[:400],
                 "resumen": (x.get("summary") or "")[:1200], "fuente": x.get("source"), "url": x.get("url"),
                 "sent_webull": x.get("sentiment"),
                 "relacionados": json.dumps(sorted(set(x.get("related_symbols") or []))),
                 "consulta": q, "categoria": ",".join(self.categoria(texto))}
            vieja = primera_vez or (pub is not None and ahora - pub > max_edad)
            r = self.reglas(n)
            n.update(impacto=r["impacto"], sesgo=r["sesgo"], afecta=json.dumps(r["afecta"]), horizonte=r["horizonte"],
                     razon=r["razon"], juez="VIEJA" if vieja else "REGLAS", titulo_es=None)
            self.db.x("insert or ignore into noticias (id, ts_pub, ts_visto, titulo, titulo_es, resumen, fuente, url, "
                      "sent_webull, relacionados, consulta, categoria, impacto, sesgo, afecta, horizonte, razon, juez) "
                      "values (:id,:ts_pub,:ts_visto,:titulo,:titulo_es,:resumen,:fuente,:url,:sent_webull,"
                      ":relacionados,:consulta,:categoria,:impacto,:sesgo,:afecta,:horizonte,:razon,:juez)", n)
            # a la IA: lo nuevo con categoría o del núcleo
            if not vieja and (n["categoria"] or q in self.nucleo or any(t in self.nucleo for t in r["afecta"])):
                pend.append(n)
        if primera_vez:
            self.db.set("inicializado", ahora.isoformat())
            log.info("Primer arranque: %d titulares previos guardados sin avisar", len(hechos))
            return len(hechos)
        self.juzgar(pend)
        for n in pend:
            self.quizas_avisar(n["id"])
        return len(hechos)

    def juzgar(self, pend):
        lote = self.cfg["ia"].get("lote", 8)
        for k in range(0, len(pend), lote):
            grupo = pend[k:k + lote]
            if not self.juez.activa():
                return
            res = self.juez.juzgar([(i, n["titulo"], n["resumen"], n["fuente"], json.loads(n["relacionados"]))
                                    for i, n in enumerate(grupo)], self.tickers)
            for i, n in enumerate(grupo):
                o = res.get(i)
                if not o:
                    continue
                sesgo = str(o.get("sesgo", "NEUTRAL")).upper()
                afecta = [t for t in (o.get("afecta") or []) if t in self.tickers]
                cats_ia = o.get("categorias")  # categorias-ia v2
                cats = (",".join(c for c in (str(x).upper() for x in cats_ia) if c in BASE_IMP)
                        if isinstance(cats_ia, list) else n["categoria"])
                self.db.x("update noticias set impacto=?, sesgo=?, afecta=?, horizonte=?, razon=?, titulo_es=?, "
                          "categoria=?, juez='IA' where id=?",
                          (int(max(0, min(100, num(o.get("impacto")) or 0))),
                           sesgo if sesgo in ("CALL", "PUT", "NEUTRAL") else "NEUTRAL",
                           json.dumps(afecta), str(o.get("horizonte", ""))[:12], str(o.get("razon", ""))[:200],
                           str(o.get("titulo_es", ""))[:200] or None, cats, n["id"]))

    def quizas_avisar(self, nid):
        n = self.db.q("select * from noticias where id=?", (nid,))[0]
        if n["enviado"] or n["impacto"] < self.cfg["telegram"].get("umbral_impacto", 70):
            return
        if self.cfg["telegram"].get("solo_ia", True) and n["juez"] != "IA":
            return
        icono = "🟢" if n["sesgo"] == "CALL" else "🔴" if n["sesgo"] == "PUT" else "⚪"
        af = ", ".join(json.loads(n["afecta"] or "[]")) or "mercado"
        pub = parse_ts(n["ts_pub"])
        hora = f" · {pub:%H:%M} ET" if pub else ""
        txt = (f"📰 <b>NOTICIA · impacto {n['impacto']}</b> {icono} {n['sesgo']}\n"
               f"<b>{esc(n['titulo_es'] or n['titulo'])}</b>\n"
               f"{esc(n['razon'])}\n"
               f"Afecta: {esc(af)} · {esc(n['categoria'] or 'general')}{hora}")
        txt += "\n<i>Solo contexto. Las reglas de Vigía no cambian.</i>"
        if self.tg.avisar("NOTICIA", txt):
            self.db.x("update noticias set enviado=1 where id=?", (nid,))

    # --- 2. calendario macro
    def calendario(self):
        hoy = ahora_et().strftime("%Y-%m-%d")
        fin = (ahora_et() + timedelta(days=3)).strftime("%Y-%m-%d")
        filas, pk = [], None
        for _ in range(4):
            args = {"start_date": hoy, "end_date": fin}
            if pk:
                args["pagination_key"] = pk
            try:
                d = self.wb.tool("get_macroeconomic_calendar", args)
            except Exception as e:  # noqa: BLE001
                self.err("calendario", e)
                break
            filas += lista(d)
            pk = d.get("pagination_key") if isinstance(d, dict) else None
            if not pk or len(lista(d)) < 30:
                break
        for e in filas:
            nombre = (e.get("event_name") or "").strip()
            t = parse_ts(e.get("publish_time"))
            if not nombre or not t:
                continue
            alto = 1 if (EVENTO_ALTO.search(nombre) or e.get("is_fed_related")) else 0
            clave = f"{t:%Y%m%d%H%M}|{nombre}"
            self.db.x("insert into eventos (clave, ts, nombre, fed, alto, previo, pronostico, actual, unidad) "
                      "values (?,?,?,?,?,?,?,?,?) on conflict(clave) do update set "
                      "previo=excluded.previo, pronostico=excluded.pronostico, actual=excluded.actual",
                      (clave, t.isoformat(timespec="seconds"), nombre, 1 if e.get("is_fed_related") else 0, alto,
                       e.get("prior_value"), e.get("forecast_value"), e.get("actual_value") or e.get("actual"),
                       e.get("unit")))

    def avisos_eventos(self):
        ahora = ahora_et()
        filas = self.db.q("select * from eventos where alto=1 and ts between ? and ?",
                          ((ahora - timedelta(minutes=2)).isoformat(), (ahora + timedelta(minutes=31)).isoformat()))
        # agrupar por hora para no mandar 5 avisos del mismo minuto
        por_hora = {}
        for e in filas:
            por_hora.setdefault(e["ts"], []).append(e)
        for ts, evs in por_hora.items():
            falta = (parse_ts(ts) - ahora).total_seconds() / 60
            for marca, lim in (("aviso30", 31), ("aviso5", 6)):
                if falta <= lim and not all(e[marca] for e in evs) and (marca == "aviso5" or falta > 6):
                    nombres = sorted({e["nombre"] for e in evs})[:4]
                    fed = any(e["fed"] for e in evs)
                    txt = (f"⏰ <b>{'FED · ' if fed else ''}Dato macro en {max(0, round(falta))} min</b> ({parse_ts(ts):%H:%M} ET)\n"
                           + "\n".join(f"• {esc(n)}" for n in nombres)
                           + "\nVolatilidad probable alrededor del dato.")
                    self.tg.avisar("EVENTO", txt)
                    for e in evs:
                        self.db.x(f"update eventos set {marca}=1 where clave=?", (e["clave"],))

    # --- 3. petróleo, bonos, dólar
    def mercado(self):
        syms = list(MERCADO)
        try:
            filas = lista(self.wb.tool("get_stock_snapshot", {"symbols": ",".join(syms), "category": "US_ETF",
                                                               "extend_hour_required": True}))
        except Exception as e:  # noqa: BLE001
            self.err("mercado", e)
            return
        ts = int(time.time())
        for q in filas:
            s = q.get("symbol")
            p = num(q.get("price") or q.get("close"))
            if s not in MERCADO or p is None:
                continue
            ch = num(q.get("change_ratio"))
            self.db.x("insert or replace into mercado values (?,?,?,?)", (s, ts, p, ch * 100 if ch is not None else None))
            antes = self.db.q("select precio from mercado where sym=? and ts between ? and ? order by ts limit 1",
                              (s, ts - 17 * 60, ts - 13 * 60))
            if antes and self.en_sesion():
                mov = (p / antes[0]["precio"] - 1) * 100
                umbral = self.cfg["alertas"].get("mov_15m_pct", {}).get(s, 1.5)
                clave = f"mov_{s}"
                if abs(mov) >= umbral and self.toca(clave, 30 * 60):
                    txt = (f"{'🛢️' if s == 'USO' else '🏦' if s == 'TLT' else '💵'} <b>{MERCADO[s]} se mueve fuerte</b>\n"
                           f"{s} {mov:+.2f}% en 15 min (precio {p:.2f})\n"
                           + ("Petróleo arriba suele presionar tasas e índices." if s == "USO" and mov > 0 else
                              "Petróleo abajo alivia inflación." if s == "USO" else
                              "Bonos abajo = tasas arriba: presión a QQQ." if s == "TLT" and mov < 0 else
                              "Bonos arriba = tasas abajo: alivio a QQQ." if s == "TLT" else
                              "Dólar fuerte presiona índices." if mov > 0 else "Dólar débil ayuda a índices."))
                    self.tg.avisar("MERCADO", txt)
        self.db.x("delete from mercado where ts < ?", (ts - 3 * 86400,))

    # --- 4. compras grandes
    def inusual(self):
        for t in self.nucleo:
            try:
                filas = lista(self.wb.tool("get_stock_unusual_activities",
                                           {"symbol": t, "count": 10, "extended_hours_required": True}))
            except Exception as e:  # noqa: BLE001
                self.err(f"inusual {t}", e)
                return
            for x in filas:
                ts = parse_ts(x.get("time"))
                if not ts:
                    continue
                self.db.x("insert or ignore into inusual values (?,?,?,?,?)",
                          (f"{t}|{x.get('time')}|{x.get('alert_type')}", ts.isoformat(timespec="seconds"), t,
                           x.get("alert_type"), num(x.get("volume"))))

    def flujo(self):
        for t in self.cfg["fuentes"].get("flujo", ["SPY", "QQQ"]):
            cat = "US_ETF" if t in INDICES else "US_STOCK"
            try:
                filas = lista(self.wb.tool("get_stock_capital_flow", {"symbol": t, "category": cat, "count": 3}))
            except Exception as e:  # noqa: BLE001
                self.err(f"flujo {t}", e)
                continue
            for x in filas:
                g = (num(x.get("large_in")) or 0) - (num(x.get("large_out")) or 0)
                m = (num(x.get("medium_in")) or 0) - (num(x.get("medium_out")) or 0)
                c = (num(x.get("small_in")) or 0) - (num(x.get("small_out")) or 0)
                self.db.x("insert or replace into flujo values (?,?,?,?,?,?,?)",
                          (t, x.get("date"), ahora_et().isoformat(timespec="seconds"), g, m, c, g + m + c))

    # --- 5. contexto para el motor
    def contexto(self):
        ahora = ahora_et()
        ventana = self.cfg["general"].get("ventana_contexto_min", 90)
        vida = self.cfg["general"].get("vida_media_min", 45)
        filas = self.db.q("select * from noticias where juez!='VIEJA' and impacto>=? and ts_visto>=? "
                          "order by ts_visto desc",
                          (self.cfg["general"].get("impacto_min_contexto", 50),
                           (ahora - timedelta(minutes=ventana)).isoformat()))
        por = {t: {"suma": 0.0, "noticias": []} for t in self.tickers}
        for n in filas:
            if n["sesgo"] not in ("CALL", "PUT"):
                continue
            t0 = parse_ts(n["ts_pub"]) or parse_ts(n["ts_visto"])
            edad = max(0.0, (ahora - t0).total_seconds() / 60)
            peso = n["impacto"] / 100 * 0.5 ** (edad / vida) * (1 if n["sesgo"] == "CALL" else -1)
            for t in json.loads(n["afecta"] or "[]") or ["SPY", "QQQ"]:
                if t in por:
                    por[t]["suma"] += peso
                    if len(por[t]["noticias"]) < 3:
                        por[t]["noticias"].append({"t": f"{t0:%H:%M}", "imp": n["impacto"], "sesgo": n["sesgo"],
                                                   "titulo": n["titulo_es"] or n["titulo"]})
        out = {}
        for t, v in por.items():
            sc = int(round(100 * math.tanh(v["suma"])))
            out[t] = {"score": sc, "sesgo": "CALL" if sc >= 25 else "PUT" if sc <= -25 else "NEUTRAL",
                      "noticias": v["noticias"]}
        prox = self.db.q("select ts, nombre, fed from eventos where alto=1 and ts between ? and ? order by ts limit 8",
                         ((ahora - timedelta(minutes=5)).isoformat(), (ahora + timedelta(hours=24)).isoformat()))
        cerca = [e for e in prox if (parse_ts(e["ts"]) - ahora).total_seconds() <= 30 * 60]
        merc = {}
        for s in MERCADO:
            r = self.db.q("select precio, cambio_dia, ts from mercado where sym=? order by ts desc limit 1", (s,))
            r15 = self.db.q("select precio from mercado where sym=? and ts <= ? order by ts desc limit 1",
                            (s, int(time.time()) - 15 * 60))
            if r:
                merc[s] = {"nombre": MERCADO[s], "precio": r[0]["precio"], "dia_pct": r[0]["cambio_dia"],
                           "m15_pct": round((r[0]["precio"] / r15[0]["precio"] - 1) * 100, 2) if r15 else None}
        ctx = {"ts": ahora.isoformat(timespec="seconds"), "por_ticker": out, "eventos_proximos": prox,
               "evento_en_30min": bool(cerca), "evento_cerca": cerca[0]["nombre"] if cerca else None,
               "mercado": merc, "nota": "Solo contexto (opción A): no cambia reglas del motor ni de Vigía."}
        ruta = self.cfg["general"]["contexto_json"]
        tmp = ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(ctx, f, ensure_ascii=False, default=str)
        os.replace(tmp, ruta)
        self.ctx = ctx
        return ctx

    def anotar_gatillos(self):
        """Opción A: a cada gatillo nuevo del registro le anota la noticia activa (solo lectura del registro)."""
        reg = self.cfg["fuentes"].get("registro_db")
        if not reg or not os.path.exists(reg):
            return
        ultimo = self.db.get("ultimo_gatillo")
        try:
            con = sqlite3.connect(f"file:{reg}?mode=ro", uri=True, timeout=5)
            con.row_factory = sqlite3.Row
            if ultimo is None:
                r = con.execute("select max(id) m from gatillos").fetchone()
                self.db.set("ultimo_gatillo", r["m"] or 0)
                con.close()
                return
            nuevos = [dict(r) for r in con.execute("select id, ts, ticker, direccion from gatillos where id>? order by id",
                                                    (ultimo,))]
            con.close()
        except Exception as e:  # noqa: BLE001
            self.err("registro", e)
            return
        ctx = getattr(self, "ctx", None) or self.contexto()
        for g in nuevos:
            c = ctx["por_ticker"].get(g["ticker"]) or {"score": 0, "sesgo": "NEUTRAL", "noticias": []}
            if not c["noticias"]:
                rel = "SIN_NOTICIA"
            elif c["sesgo"] == "NEUTRAL":
                rel = "NEUTRAL"
            else:
                rel = "A_FAVOR" if c["sesgo"] == g["direccion"] else "EN_CONTRA"
            self.db.x("insert or ignore into contexto_gatillos values (?,?,?,?,?,?,?,?,?)",
                      (g["id"], g["ts"], g["ticker"], g["direccion"], c["score"], c["sesgo"], rel,
                       ctx.get("evento_cerca"), json.dumps(c["noticias"], ensure_ascii=False)))
            self.db.set("ultimo_gatillo", g["id"])

    # --- ciclo
    def ciclo(self):
        self.trabajando = True
        try:
            g = self.cfg["general"]
            if self.toca("cal", 3600):
                self.calendario()
            n = self.procesar_titulares()
            if self.toca("merc", g.get("mercado_s", 60)):
                self.mercado()
            if self.en_sesion() and self.toca("inu", g.get("inusual_s", 300)):
                self.inusual()
            if self.en_sesion() and self.toca("flu", g.get("flujo_s", 600)):
                self.flujo()
            self.avisos_eventos()
            self.contexto()
            self.anotar_gatillos()
            self.ciclo_n += 1
            self.ultimo_ciclo = ahora_et().isoformat(timespec="seconds")
            log.info("ciclo %d: %d titulares nuevos · llamadas Webull %d", self.ciclo_n, n, self.wb.llamadas)
        except Exception as e:  # noqa: BLE001
            self.err("ciclo", e)
        finally:
            self.trabajando = False

    def correr(self):
        g = self.cfg["general"]
        while True:
            self.ciclo()
            espera = g.get("ciclo_sesion_s", 120) if self.en_sesion() else g.get("ciclo_fuera_s", 900)
            t0 = time.time()
            while time.time() - t0 < espera:
                time.sleep(5)
                if self.en_sesion():
                    self.avisos_eventos()   # los avisos de evento no esperan al ciclo
                    if time.time() - t0 >= g.get("ciclo_sesion_s", 120):
                        break

    # --- API
    def estado(self):
        hoy = ahora_et().strftime("%Y-%m-%d")
        n_ia, usd = self.juez.gasto_hoy()
        hoy_n = self.db.q("select count(*) n, sum(impacto>=70) altas, sum(juez='IA') ia from noticias "
                          "where ts_visto like ? and juez!='VIEJA'", (hoy + "%",))[0]
        ult = self.db.q("select id, ts_pub, ts_visto, titulo, titulo_es, impacto, sesgo, afecta, categoria, razon "
                        "from noticias where juez!='VIEJA' order by ts_visto desc, impacto desc limit 6")
        alta = self.db.q("select ts_visto, titulo, titulo_es, impacto, sesgo, afecta from noticias "
                         "where juez!='VIEJA' and impacto>=70 order by ts_visto desc limit 1")
        return {"ts": ahora_et().isoformat(timespec="seconds"), "ultimo_ciclo": self.ultimo_ciclo,
                "trabajando": self.trabajando, "ciclo": self.ciclo_n, "en_sesion": self.en_sesion(),
                "hoy": {"noticias": hoy_n["n"] or 0, "altas": hoy_n["altas"] or 0, "con_ia": hoy_n["ia"] or 0},
                "ia": {"activa": self.juez.activa(), "llamadas": n_ia, "usd": round(usd, 4),
                       "max_llamadas": self.cfg["ia"].get("max_llamadas_dia", 80),
                       "tope_usd": self.cfg["ia"].get("tope_diario_usd", 0.5), "modelo": self.cfg["ia"].get("modelo")},
                "telegram": {"listo": self.tg.listo(), "enviados_hoy": self.tg.enviados_hoy()},
                "fuentes": self.wb.estado, "errores": self.errores[:6],
                "ultimas": ult, "ultima_alta": alta[0] if alta else None,
                "contexto": getattr(self, "ctx", None)}

    def noticias(self, horas=24, impacto=0, limite=300):
        desde = (ahora_et() - timedelta(hours=horas)).isoformat()
        return self.db.q("select * from noticias where coalesce(ts_pub, ts_visto)>=? and impacto>=? "
                         "order by coalesce(ts_pub, ts_visto) desc limit ?", (desde, impacto, limite))

    def extras(self):
        ahora = ahora_et()
        ev = self.db.q("select ts, nombre, fed, alto, previo, pronostico, actual, unidad from eventos "
                       "where ts between ? and ? order by ts",
                       ((ahora - timedelta(hours=6)).isoformat(), (ahora + timedelta(days=3)).isoformat()))
        inu = self.db.q("select ts, ticker, tipo, volumen from inusual where ts>=? order by ts desc limit 40",
                        ((ahora - timedelta(hours=18)).isoformat(),))
        flu = self.db.q("select * from flujo order by fecha desc, ticker limit 12")
        alertas = self.db.q("select ts, tipo, texto, enviado from alertas order by id desc limit 30")
        cg = self.db.q("select * from contexto_gatillos order by gatillo_id desc limit 200")
        # resultado de cada gatillo (solo lectura del registro)
        reg = self.cfg["fuentes"].get("registro_db")
        if cg and reg and os.path.exists(reg):
            try:
                con = sqlite3.connect(f"file:{reg}?mode=ro", uri=True, timeout=5)
                ids = [r["gatillo_id"] for r in cg]
                rs = {r[0]: (r[1], r[2]) for r in con.execute(
                    "select id, estado, r_final from gatillos where id in (%s)" % ",".join("?" * len(ids)), ids)}
                con.close()
                for r in cg:
                    r["estado"], r["r_final"] = rs.get(r["gatillo_id"], (None, None))
            except Exception as e:  # noqa: BLE001
                self.err("registro", e)
        stats = {}
        for r in cg:
            if r.get("r_final") is None:
                continue
            s = stats.setdefault(r["relacion"], {"n": 0, "r": 0.0, "g": 0})
            s["n"] += 1
            s["r"] += r["r_final"]
            s["g"] += 1 if r["r_final"] > 0 else 0
        for s in stats.values():
            s["r_prom"] = round(s["r"] / s["n"], 2)
            s["acierto"] = round(100 * s["g"] / s["n"])
            s["r"] = round(s["r"], 2)
        return {"eventos": ev, "inusual": inu, "flujo": flu, "alertas": alertas, "gatillos": cg[:60], "stats": stats}


# ----------------------------------------------------------------- servidor HTTP (solo lectura)
def servir(ag, puerto):
    panel = os.path.join(AQUI, "panel.html")

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _env(self, code, cuerpo, tipo="application/json; charset=utf-8"):
            if isinstance(cuerpo, (dict, list)):
                cuerpo = json.dumps(cuerpo, ensure_ascii=False, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", tipo)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def do_GET(self):  # noqa: N802
            ruta, _, qs = self.path.partition("?")
            ruta = re.sub(r"^/oficina/noticias", "", ruta) or "/"
            p = dict(urllib.parse.parse_qsl(qs))
            try:
                if ruta in ("/", "/index.html"):
                    with open(panel, "rb") as f:
                        return self._env(200, f.read(), "text/html; charset=utf-8")
                if ruta == "/api/estado":
                    return self._env(200, ag.estado())
                if ruta == "/api/noticias":
                    return self._env(200, ag.noticias(min(int(p.get("horas", 24)), 168), int(p.get("impacto", 0))))
                if ruta == "/api/extras":
                    return self._env(200, ag.extras())
                if ruta == "/api/contexto":
                    ctx = getattr(ag, "ctx", None) or {}
                    t = p.get("ticker", "").upper()
                    if t:
                        return self._env(200, {"ts": ctx.get("ts"), "ticker": t,
                                               **(ctx.get("por_ticker", {}).get(t) or {}),
                                               "evento_en_30min": ctx.get("evento_en_30min"),
                                               "evento_cerca": ctx.get("evento_cerca")})
                    return self._env(200, ctx)
                if ruta == "/salud":
                    return self._env(200, {"ok": True, "ultimo_ciclo": ag.ultimo_ciclo})
            except Exception as e:  # noqa: BLE001
                return self._env(500, {"error": str(e)[:200]})
            return self._env(404, {"error": "no"})

    ThreadingHTTPServer(("0.0.0.0", puerto), H).serve_forever()


def cargar_cfg(ruta):
    with open(ruta, "rb") as f:
        return tomllib.load(f)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = cargar_cfg(sys.argv[1] if len(sys.argv) > 1 else "/config/config.toml")
    ag = Agente(cfg)
    if "--una-vez" in sys.argv:
        ag.ciclo()
        print(json.dumps(ag.estado(), ensure_ascii=False, default=str, indent=1)[:4000])
        return
    threading.Thread(target=servir, args=(ag, cfg["general"].get("puerto", 8200)), daemon=True).start()
    log.info("Noticias arrancó · IA %s · Telegram %s", "activa" if ag.juez.activa() else "apagada",
             "listo" if ag.tg.listo() else "sin configurar")
    ag.correr()


if __name__ == "__main__":
    main()
