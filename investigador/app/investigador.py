# investigador v4 — lee filings de la SEC (EDGAR) para la watchlist y para las
# empresas que mueven SPY / QQQ / IWM. Solo lee y avisa: nunca envía órdenes.
import csv, io, json, os, re, sqlite3, threading, time, tomllib, traceback, html as htmlmod
import urllib.request, urllib.error
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
APP = os.path.dirname(os.path.abspath(__file__))
CONF = os.environ.get("INV_CONFIG", "/config/config.toml")
DB = os.environ.get("INV_DB", "/datos/investigador.db")
SEC_WWW = os.environ.get("SEC_WWW", "https://www.sec.gov")
SEC_DATA = os.environ.get("SEC_DATA", "https://data.sec.gov")
ANTHROPIC_URL = os.environ.get("ANTHROPIC_URL", "https://api.anthropic.com/v1/messages")
TELEGRAM_URL = os.environ.get("TELEGRAM_URL", "https://api.telegram.org")

ITEMS_8K = {
    "1.01": "Acuerdo material", "1.02": "Fin de acuerdo material", "1.05": "Incidente de ciberseguridad",
    "2.01": "Compra/venta de activos", "2.02": "Resultados (earnings)", "2.03": "Nueva deuda",
    "2.05": "Reestructuración / despidos", "2.06": "Deterioro de activos", "3.01": "Aviso de exclusión de bolsa",
    "3.02": "Venta de acciones no registrada", "4.01": "Cambio de auditor", "4.02": "Estados financieros no confiables",
    "5.02": "Cambio de ejecutivos/directores", "5.03": "Cambio de estatutos", "5.07": "Votación de accionistas",
    "7.01": "Regulación FD (presentación)", "8.01": "Otros eventos", "9.01": "Estados financieros y anexos",
}
FORMAS = {"8-K", "8-K/A", "10-Q", "10-Q/A", "10-K", "10-K/A", "6-K", "20-F"}
NAVEGADOR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36",
             "Accept": "*/*", "Accept-Language": "en-US,en"}
# Fuentes de pesos por ETF, en orden de preferencia (investigador v2)
ETF_FUENTES = {
    "SPY": [("xlsx", "https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/holdings-daily-us-en-spy.xlsx"),
            ("csv", "https://www.ishares.com/us/products/239726/ishares-core-sp-500-etf/1467271812596.ajax?fileType=csv&fileName=IVV_holdings&dataType=fund")],
    "QQQ": [("nasdaq", "https://api.nasdaq.com/api/quote/list-type/nasdaq100"),
            ("csv", "https://www.invesco.com/us/financial-products/etfs/holdings/main/holdings/0?audienceType=Investor&action=download&ticker=QQQ")],
    "IWM": [("xlsx", "https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/holdings-daily-us-en-twok.xlsx"),
            ("json", "https://investor.vanguard.com/investment-products/etfs/profile/api/VTWO/portfolio-holding/stock"),
            ("csv", "https://www.ishares.com/us/products/239710/ishares-russell-2000-etf/1467271812596.ajax?fileType=csv&fileName=IWM_holdings&dataType=fund")],
}

for _e in list(ETF_FUENTES):  # para pruebas: ETF_URL_SPY="tipo|url"
    if os.environ.get(f"ETF_URL_{_e}"):
        ETF_FUENTES[_e] = [tuple(os.environ[f"ETF_URL_{_e}"].split("|", 1))]
RECHAZADOS = set()  # símbolos que Webull no reconoce

LOG = []          # bitácora en memoria para la barra inferior
ESTADO = {"inicio": time.time(), "ultimo_escaneo": None, "ultimo_precio": None, "errores": 0, "resumenes_hoy": 0, "dia": None}
LOCK = threading.Lock()


def log(msg, tipo="info"):
    linea = {"ts": time.time(), "hora": datetime.now(ET).strftime("%H:%M:%S"), "tipo": tipo, "msg": msg}
    with LOCK:
        LOG.append(linea)
        del LOG[:-300]
    print(f"[{linea['hora']}] {tipo.upper()} {msg}", flush=True)


def cfg():
    with open(CONF, "rb") as f:
        c = tomllib.load(f)
    c["sec"]["user_agent"] = f'{c["sec"].get("nombre", "Investigador")} {os.environ.get("SEC_CONTACTO", "").strip()}'.strip()
    return c


def db():
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS filings(acc TEXT PRIMARY KEY, ticker TEXT, cik TEXT, form TEXT, items TEXT,
            fecha TEXT, aceptado TEXT, url TEXT, doc TEXT, resumen TEXT, sesgo TEXT, alertado INTEGER DEFAULT 0, visto REAL);
        CREATE INDEX IF NOT EXISTS ix_f_t ON filings(ticker, fecha);
        CREATE TABLE IF NOT EXISTS kpis(ticker TEXT PRIMARY KEY, datos TEXT, ts REAL);
        CREATE TABLE IF NOT EXISTS etf(etf TEXT, ticker TEXT, nombre TEXT, sector TEXT, peso REAL, fuente TEXT, ts REAL,
            PRIMARY KEY(etf, ticker));
        CREATE TABLE IF NOT EXISTS ciks(ticker TEXT PRIMARY KEY, cik TEXT, nombre TEXT);
        CREATE TABLE IF NOT EXISTS precios(ticker TEXT PRIMARY KEY, precio REAL, cambio REAL, cap REAL, ts REAL);
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS sic(ticker TEXT PRIMARY KEY, sic INTEGER, descr TEXT);
        CREATE TABLE IF NOT EXISTS conocidos(ticker TEXT PRIMARY KEY);
        INSERT OR IGNORE INTO conocidos SELECT DISTINCT ticker FROM filings;
        """)


def meta_get(k, d=None):
    with db() as c:
        r = c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return r[0] if r else d


def meta_set(k, v):
    with db() as c:
        c.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, str(v)))


# ---------------------------------------------------------------- HTTP
_ultimo_sec = [0.0]


def http(url, ua, data=None, headers=None, timeout=40, sec=False):
    if sec:  # la SEC pide máximo 10 por segundo; vamos a ~5
        espera = 0.2 - (time.time() - _ultimo_sec[0])
        if espera > 0:
            time.sleep(espera)
        _ultimo_sec[0] = time.time()
    h = {"User-Agent": ua, "Accept-Encoding": "identity"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def hoy_et():
    return datetime.now(ET).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- universo
def norm(t):
    return (t or "").strip().upper().replace(".", "-").replace("/", "-").replace(" ", "-")


def leer_holdings(texto):
    """CSV de iShares o Invesco -> lista de (ticker, nombre, sector, peso)."""
    lineas = texto.splitlines()
    ini = None
    for i, l in enumerate(lineas[:60]):
        bajo = l.lower()
        if "ticker" in bajo and "weight" in bajo:
            ini = i
            break
    if ini is None:
        return []
    filas = csv.DictReader(io.StringIO("\n".join(lineas[ini:])))
    out = []
    for f in filas:
        f = {k.strip().lower(): (v or "").strip() for k, v in f.items() if isinstance(k, str) and (v is None or isinstance(v, str))}
        tk = f.get("ticker") or f.get("holding ticker") or ""
        peso = f.get("weight (%)") or f.get("weight") or ""
        clase = f.get("asset class", "Equity")
        if not tk or tk == "-" or (clase and clase.lower() not in ("equity", "")):
            continue
        try:
            p = float(peso.replace("%", "").replace(",", ""))
        except ValueError:
            continue
        out.append((norm(tk), f.get("name", ""), f.get("sector", ""), p))
    out.sort(key=lambda x: -x[3])
    return out


def xlsx_a_csv(binario):
    """Lee la primera hoja de un .xlsx sin librerías externas y la devuelve como texto CSV."""
    import zipfile, xml.etree.ElementTree as ET_
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    z = zipfile.ZipFile(io.BytesIO(binario))
    comunes = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET_.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
            comunes.append("".join(t.text or "" for t in si.iter(f"{{{ns['m']}}}t")))
    hoja = sorted(n for n in z.namelist() if n.startswith("xl/worksheets/sheet"))[0]
    out = io.StringIO(); w = csv.writer(out)
    for fila in ET_.fromstring(z.read(hoja)).iter(f"{{{ns['m']}}}row"):
        celdas = {}
        for c in fila.findall("m:c", ns):
            col = re.match(r"[A-Z]+", c.get("r", "A")).group(0)
            idx = 0
            for ch in col:
                idx = idx * 26 + ord(ch) - 64
            v = c.find("m:v", ns); t = c.get("t")
            if t == "s" and v is not None:
                val = comunes[int(v.text)]
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(f"{{{ns['m']}}}t"))
            else:
                val = v.text if v is not None else ""
            celdas[idx] = val
        if celdas:
            w.writerow([celdas.get(i, "") for i in range(1, max(celdas) + 1)])
    return out.getvalue()


def leer_nasdaq(binario):
    filas = json.loads(binario)["data"]["data"]["rows"]
    caps = []
    for r in filas:
        try:
            caps.append((norm(r["symbol"]), r.get("companyName", ""), float(re.sub(r"[^0-9.]", "", r.get("marketCap") or "") or 0)))
        except (KeyError, ValueError):
            pass
    total = sum(c for _, _, c in caps) or 1
    return sorted(((t, n, "", c / total * 100) for t, n, c in caps if c > 0), key=lambda x: -x[3])


def leer_json_pesos(binario):
    """JSON genérico (Vanguard u otros): busca listas de objetos con ticker y algún campo de peso."""
    out = []
    def recorrer(x):
        if isinstance(x, list):
            for i in x:
                recorrer(i)
        elif isinstance(x, dict):
            claves = {k.lower(): k for k in x}
            tk = next((x[claves[k]] for k in ("ticker", "symbol") if k in claves), None)
            pk = next((claves[k] for k in claves if "weight" in k), None)
            if isinstance(tk, str) and pk:
                try:
                    out.append((norm(tk), x.get(claves.get("longname", ""), x.get(claves.get("name", ""), "")) or "",
                                x.get(claves.get("sectorname", ""), "") or "", float(str(x[pk]).replace("%", ""))))
                except ValueError:
                    pass
            else:
                for v in x.values():
                    recorrer(v)
    recorrer(json.loads(binario))
    return sorted(out, key=lambda r: -r[3])


def actualizar_etfs(c_):
    for etf, fuentes in ETF_FUENTES.items():
        n = int(c_["etfs"].get(f"top_{etf.lower()}", 15))
        filas, fuente = [], "respaldo"
        for tipo, url in fuentes:
            try:
                b = http(url, NAVEGADOR["User-Agent"], headers=NAVEGADOR, timeout=60)
                if tipo == "xlsx":
                    filas = leer_holdings(xlsx_a_csv(b))
                elif tipo == "nasdaq":
                    filas = leer_nasdaq(b)
                elif tipo == "json":
                    filas = leer_json_pesos(b)
                else:
                    filas = leer_holdings(b.decode("utf-8-sig", "replace"))
                filas = [f for f in filas if f[0] and "_" not in f[0] and f[0] not in ("-", "CASH", "USD")]
                if len(filas) >= 3:
                    fuente = {"xlsx": "State Street" if "ssga" in url else "xlsx", "nasdaq": "Nasdaq (por capitalización)",
                              "json": "Vanguard" if "vanguard" in url else "json"}.get(tipo, "iShares" if "ishares" in url else "Invesco" if "invesco" in url else "csv")
                    break
                log(f"{etf}: {url.split('/')[2]} sin filas reconocibles", "aviso")
            except Exception as e:
                log(f"{etf}: {url.split('/')[2]} falló ({e})", "aviso")
            filas = []
        if not filas:
            log(f"{etf}: ninguna fuente de pesos respondió; uso la lista de respaldo del config", "aviso")
            filas = [(norm(t.split(":")[0]), "", "", float(t.split(":")[1]) if ":" in t else None) for t in c_["etfs"].get(f"respaldo_{etf.lower()}", [])]
        if not filas:
            continue
        with db() as c:
            c.execute("DELETE FROM etf WHERE etf=?", (etf,))
            for tk, nom, sec, peso in filas[:n]:
                c.execute("INSERT OR REPLACE INTO etf VALUES(?,?,?,?,?,?,?)", (etf, tk, nom, sec, peso, fuente, time.time()))
        log(f"{etf}: {min(n, len(filas))} componentes cargados ({fuente})")
    meta_set("etfs_dia", hoy_et())
    meta_set("etfs_version", "3")


def actualizar_ciks(c_):
    datos = json.loads(http(f"{SEC_WWW}/files/company_tickers.json", c_["sec"]["user_agent"], sec=True))
    with db() as c:
        for v in datos.values():
            c.execute("INSERT OR REPLACE INTO ciks VALUES(?,?,?)", (norm(v["ticker"]), str(v["cik_str"]).zfill(10), v["title"]))
    meta_set("ciks_dia", hoy_et())
    log(f"Mapa ticker→CIK actualizado ({len(datos)} empresas)")


def sector_sic(sic):
    """Código SIC de la SEC -> sector amplio (aprox. GICS)."""
    try:
        n = int(sic)
    except (TypeError, ValueError):
        return None
    tramos = [((1300, 1399), "Energía"), ((2900, 2999), "Energía"), ((4900, 4999), "Servicios públicos"),
              ((2830, 2836), "Salud"), ((3840, 3851), "Salud"), ((8000, 8099), "Salud"), ((8731, 8731), "Salud"),
              ((3570, 3579), "Tecnología"), ((3600, 3699), "Tecnología"), ((3661, 3679), "Tecnología"), ((7370, 7379), "Tecnología"),
              ((3825, 3829), "Tecnología"), ((4800, 4899), "Comunicaciones"), ((2700, 2799), "Comunicaciones"), ((7810, 7841), "Comunicaciones"),
              ((6798, 6798), "Inmobiliario"), ((6500, 6553), "Inmobiliario"), ((6000, 6799), "Financiero"),
              ((2000, 2111), "Consumo básico"), ((2840, 2844), "Consumo básico"), ((5400, 5499), "Consumo básico"), ((5331, 5331), "Consumo básico"),
              ((5140, 5149), "Consumo básico"), ((3711, 3716), "Consumo discrecional"), ((5000, 5999), "Consumo discrecional"),
              ((7000, 7099), "Consumo discrecional"), ((5800, 5899), "Consumo discrecional"), ((2300, 2399), "Consumo discrecional"),
              ((1000, 1499), "Materiales"), ((2600, 2699), "Materiales"), ((2800, 2829), "Materiales"), ((3300, 3399), "Materiales"),
              ((1500, 1799), "Industrial"), ((3400, 3569), "Industrial"), ((3580, 3599), "Industrial"), ((3700, 3799), "Industrial"),
              ((4000, 4799), "Industrial"), ((7300, 7369), "Industrial"), ((8700, 8799), "Industrial")]
    for (a, b), nom in tramos:
        if a <= n <= b:
            return nom
    return None


def universo(c_):
    """dict ticker -> {etfs:{SPY:peso..}, watch:bool, cik, nombre, sector}"""
    u = {}
    for t in c_["universo"]["watchlist"]:
        u.setdefault(norm(t), {"etfs": {}, "watch": True})
    with db() as c:
        for r in c.execute("SELECT * FROM etf"):
            d = u.setdefault(r["ticker"], {"etfs": {}, "watch": False})
            d["etfs"][r["etf"]] = r["peso"]
            if r["sector"] and r["sector"] != "-" and not d.get("sector"):
                d["sector"] = r["sector"]
            if r["nombre"] and not d.get("nombre"):
                d["nombre"] = r["nombre"].title()
        for r in c.execute("SELECT * FROM sic"):
            if r["ticker"] in u:
                sec = sector_sic(r["sic"])
                if sec:
                    u[r["ticker"]]["sector"] = sec  # mismo idioma y criterio para todos
        for tk, d in u.items():
            r = None
            r = c.execute("SELECT * FROM ciks WHERE ticker=?", (tk,)).fetchone() or \
                c.execute("SELECT * FROM ciks WHERE REPLACE(ticker,'-','')=? ORDER BY LENGTH(ticker) LIMIT 1", (tk.replace("-", ""),)).fetchone()
            if r:
                d["cik"] = r["cik"]
                d["nombre"] = d.get("nombre") or r["nombre"].title()
    return u


# ---------------------------------------------------------------- filings
def escanear(c_, u, primera):
    ua = c_["sec"]["user_agent"]
    dias = int(c_["sec"].get("dias_historial", 45))
    desde = (datetime.now(ET) - timedelta(days=dias)).strftime("%Y-%m-%d")
    nuevos = []
    for tk, d in u.items():
        cik = d.get("cik")
        if not cik or tk in ("SPY", "QQQ", "IWM"):
            continue
        try:
            sub = json.loads(http(f"{SEC_DATA}/submissions/CIK{cik}.json", ua, sec=True))
        except Exception as e:
            log(f"{tk}: error leyendo EDGAR ({e})", "error")
            ESTADO["errores"] += 1
            continue
        rec = sub.get("filings", {}).get("recent", {})
        n = len(rec.get("accessionNumber", []))
        with db() as c:
            c.execute("INSERT OR REPLACE INTO sic VALUES(?,?,?)", (tk, int(sub.get("sic") or 0), sub.get("sicDescription", "")))
            conocido = primera or c.execute("SELECT 1 FROM conocidos WHERE ticker=?", (tk,)).fetchone() is not None
            silencio = primera or not conocido
            if not conocido:
                log(f"{tk}: empresa nueva en la lista, historial cargado sin alertar")
            for i in range(n):
                form, fecha = rec["form"][i], rec["filingDate"][i]
                if fecha < desde:
                    break
                if form not in FORMAS:
                    continue
                acc = rec["accessionNumber"][i]
                if c.execute("SELECT 1 FROM filings WHERE acc=?", (acc,)).fetchone():
                    continue
                doc = rec["primaryDocument"][i]
                url = f"{SEC_WWW}/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}"
                items = rec.get("items", [""] * n)[i] if rec.get("items") else ""
                c.execute("INSERT INTO filings(acc,ticker,cik,form,items,fecha,aceptado,url,doc,alertado,visto) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                          (acc, tk, cik, form, items, fecha, rec.get("acceptanceDateTime", [""] * n)[i], url, doc,
                           1 if silencio else 0, time.time()))
                nuevos.append(acc)
                log(f"{fecha} {tk} {form}" + (f" ítems {items}" if items else ""), "filing")
            c.execute("INSERT OR IGNORE INTO conocidos VALUES(?)", (tk,))
    ESTADO["ultimo_escaneo"] = time.time()
    return nuevos


def texto_filing(c_, cik, acc, doc):
    ua = c_["sec"]["user_agent"]
    base = f"{SEC_WWW}/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}"
    docs = [doc]
    try:
        idx = json.loads(http(f"{base}/index.json", ua, sec=True))
        for it in idx.get("directory", {}).get("item", []):
            nm = it.get("name", "")
            if re.search(r"ex-?99", nm, re.I) and nm.lower().endswith((".htm", ".html", ".txt")):
                docs.append(nm)
    except Exception:
        pass
    partes = []
    for d in docs[:3]:
        try:
            h = http(f"{base}/{d}", ua, sec=True).decode("utf-8", "replace")
        except Exception:
            continue
        h = re.sub(r"(?is)<(script|style|ix:header).*?</\1>", " ", h)
        t = htmlmod.unescape(re.sub(r"(?s)<[^>]+>", " ", h))
        partes.append(re.sub(r"\s+", " ", t).strip())
    return "\n\n---\n\n".join(partes)[: int(c_["ia"].get("max_caracteres", 24000))]


def resumir(c_, fila, d):
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not key or not c_["ia"].get("activo", True):
        return None, None
    texto = texto_filing(c_, fila["cik"], fila["acc"], fila["doc"])
    if len(texto) < 200:
        return None, None
    items = ", ".join(f"{i} {ITEMS_8K.get(i, '')}" for i in (fila["items"] or "").split(",") if i)
    pesos = ", ".join(f"{e} {p:.2f}%" for e, p in d.get("etfs", {}).items() if p) or "sin peso en ETF"
    prompt = (
        f"Eres analista de un trader de opciones 0DTE/1DTE. Resume este {fila['form']} de {fila['ticker']} "
        f"({d.get('nombre', '')}), presentado {fila['fecha']}. Ítems: {items or 'n/d'}. Peso en ETFs: {pesos}.\n"
        "Responde SOLO un JSON con estas claves: "
        '"resumen" (máx. 3 frases en español con las cifras clave y comparación vs año anterior o vs guía si aparece), '
        '"sesgo" ("CALL", "PUT" o "NEUTRAL" = efecto probable en el precio de la acción al abrir), '
        '"impacto" ("alto", "medio" o "bajo").\n\nDOCUMENTO:\n' + texto)
    cuerpo = json.dumps({"model": c_["ia"].get("modelo", "claude-haiku-5-5"), "max_tokens": max(8000, int(c_["ia"].get("max_tokens", 8000))),
                         "messages": [{"role": "user", "content": prompt}]}).encode()
    r = json.loads(http(ANTHROPIC_URL, "investigador", data=cuerpo, timeout=120,
                        headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}))
    salida = "".join(b.get("text", "") for b in r.get("content", []) if b.get("type") == "text")
    m = re.search(r"\{.*\}", salida, re.S)
    if not m:
        return salida.strip()[:600] or None, None
    j = json.loads(m.group(0))
    sesgo = str(j.get("sesgo", "NEUTRAL")).upper()
    if sesgo not in ("CALL", "PUT", "NEUTRAL"):
        sesgo = "NEUTRAL"
    return j.get("resumen", "").strip(), f"{sesgo}|{j.get('impacto', '')}"


def telegram(texto):
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_CHAT_ID", "")
    if not tok or not chat:
        return
    # Solo sendMessage: Vigía es el único que lee Telegram.
    cuerpo = json.dumps({"chat_id": chat, "text": texto, "parse_mode": "HTML", "disable_web_page_preview": True}).encode()
    http(f"{TELEGRAM_URL}/bot{tok}/sendMessage", "investigador", data=cuerpo, headers={"content-type": "application/json"})


def procesar_nuevos(c_, u):
    dia = hoy_et()
    if ESTADO["dia"] != dia:
        ESTADO["dia"], ESTADO["resumenes_hoy"] = dia, 0
    tope = int(c_["ia"].get("max_resumenes_dia", 25))
    with db() as c:
        pend = [dict(r) for r in c.execute("SELECT * FROM filings WHERE alertado=0 ORDER BY aceptado")]
    for f in pend:
        d = u.get(f["ticker"], {})
        resumen = sesgo = None
        if f["form"].startswith(("8-K", "6-K")) and ESTADO["resumenes_hoy"] < tope:
            try:
                resumen, sesgo = resumir(c_, f, d)
                if resumen:
                    ESTADO["resumenes_hoy"] += 1
            except Exception as e:
                log(f"{f['ticker']}: no se pudo resumir ({e})", "error")
        if f["form"].startswith(("10-Q", "10-K")):
            try:
                kpis_ticker(c_, f["ticker"], f["cik"])
                resumen = texto_kpis(f["ticker"])
            except Exception as e:
                log(f"{f['ticker']}: KPIs no disponibles ({e})", "aviso")
        with db() as c:
            c.execute("UPDATE filings SET resumen=?, sesgo=?, alertado=1 WHERE acc=?", (resumen, sesgo, f["acc"]))
        if c_["telegram"].get("activo", True):
            try:
                telegram(mensaje(f, d, resumen, sesgo))
            except Exception as e:
                log(f"Telegram falló ({e})", "error")


def mensaje(f, d, resumen, sesgo):
    pesos = " · ".join(f"{e} {p:.2f}%" if p else e for e, p in d.get("etfs", {}).items())
    items = "\n".join(f"• {i} {ITEMS_8K.get(i, '')}" for i in (f["items"] or "").split(",") if i)
    s = ""
    if sesgo:
        lado, imp = (sesgo.split("|") + [""])[:2]
        s = f"\nSesgo: <b>{lado}</b>" + (f" · impacto {imp}" if imp else "")
    return (f"🔎 <b>Investigador · {f['ticker']} {f['form']}</b>\n{htmlmod.escape(d.get('nombre', ''))}"
            f"{' · ' + pesos if pesos else ''}{' · watchlist' if d.get('watch') else ''}\n"
            f"{items + chr(10) if items else ''}{htmlmod.escape(resumen) + chr(10) if resumen else ''}{s}\n"
            f"<a href=\"{f['url']}\">Ver en SEC</a>")


# ---------------------------------------------------------------- KPIs XBRL
CONCEPTOS = {
    "ingresos": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
                 "RevenueFromContractWithCustomerIncludingAssessedTax"],
    "utilidad": ["NetIncomeLoss"],
    "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasic"],
    "flujo_op": ["NetCashProvidedByUsedInOperatingActivities"],
    "recompras": ["PaymentsForRepurchaseOfCommonStock"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
}


def _dias(a, b):
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).days


def serie(facts, conceptos, anual):
    mejor = None
    for con in conceptos:
        nodo = facts.get("us-gaap", {}).get(con)
        if not nodo:
            continue
        for unidad, vals in nodo.get("units", {}).items():
            pts = {}
            for v in vals:
                if "start" not in v:
                    continue
                dur = _dias(v["start"], v["end"])
                if (anual and 340 <= dur <= 380) or (not anual and 80 <= dur <= 100):
                    if v["end"] not in pts or v.get("filed", "") > pts[v["end"]].get("filed", ""):
                        pts[v["end"]] = v
            if pts:
                ult = max(pts)
                if mejor is None or ult > mejor[0]:
                    mejor = (ult, pts)
    if not mejor:
        return None
    ult, pts = mejor
    act = pts[ult]
    prev = None
    for e, v in pts.items():
        if 340 <= _dias(e, ult) <= 390:
            prev = v
    return {"fin": ult, "valor": act["val"], "previo": prev["val"] if prev else None,
            "var": (act["val"] / prev["val"] - 1) * 100 if prev and prev["val"] else None, "fp": act.get("fp"), "form": act.get("form")}


def kpis_ticker(c_, tk, cik):
    facts = json.loads(http(f"{SEC_DATA}/api/xbrl/companyfacts/CIK{cik}.json", c_["sec"]["user_agent"], sec=True, timeout=90)).get("facts", {})
    out = {"anual": {}, "trimestre": {}}
    for k, cons in CONCEPTOS.items():
        out["anual"][k] = serie(facts, cons, True)
        if k in ("ingresos", "utilidad", "eps"):
            out["trimestre"][k] = serie(facts, cons, False)
    with db() as c:
        c.execute("INSERT OR REPLACE INTO kpis VALUES(?,?,?)", (tk, json.dumps(out), time.time()))


def texto_kpis(tk):
    with db() as c:
        r = c.execute("SELECT datos FROM kpis WHERE ticker=?", (tk,)).fetchone()
    if not r:
        return None
    q = json.loads(r[0])["trimestre"]
    partes = []
    for k, nom in (("ingresos", "Ingresos"), ("utilidad", "Utilidad"), ("eps", "EPS")):
        s = q.get(k)
        if s:
            v = f"${s['valor']:.2f}" if k == "eps" else f"${s['valor'] / 1e9:.2f}B"
            partes.append(f"{nom} {v}" + (f" ({s['var']:+.1f}% a/a)" if s.get("var") is not None else ""))
    return ("Trimestre: " + " · ".join(partes)) if partes else None


def actualizar_kpis(c_, u):
    for tk, d in u.items():
        if d.get("cik") and tk not in ("SPY", "QQQ", "IWM"):
            try:
                kpis_ticker(c_, tk, d["cik"])
            except Exception as e:
                log(f"{tk}: sin KPIs XBRL ({e})", "aviso")
    meta_set("kpis_dia", hoy_et())
    log("KPIs financieros actualizados")


# ---------------------------------------------------------------- precios (servicio datos)
def datos_tool(c_, tool, args):
    cuerpo = json.dumps({"tool": tool, "args": args}).encode()
    r = json.loads(http(c_["datos"]["url"], "investigador", data=cuerpo, headers={"content-type": "application/json"}, timeout=30))
    if not r.get("ok"):
        raise RuntimeError(str(r)[:200])
    d = r.get("data")
    if isinstance(d, str):
        d = json.loads(d)
    if isinstance(d, dict):
        d = d.get("data") or d.get("result") or [d]
    return d or []


def actualizar_precios(c_, u):
    acc = [t for t in u if t not in ("SPY", "QQQ", "IWM") and t not in RECHAZADOS]
    grupos = [("US_ETF", ["SPY", "QQQ", "IWM"])] + [("US_STOCK", acc[i:i + 90]) for i in range(0, len(acc), 90)]
    n = 0
    for cat, tks in grupos:
        filas = None
        for _ in range(3):
            tks = [t for t in tks if t not in RECHAZADOS]
            if not tks:
                break
            try:
                filas = datos_tool(c_, "get_stock_snapshot", {"symbols": ",".join(t.replace("-", ".") for t in tks),
                                                              "category": cat, "extend_hour_required": True, "overnight_required": False})
                break
            except Exception as e:
                malos = re.findall(r"\[([^\]]+)\]", str(e))
                if not malos:
                    log(f"Snapshot {cat} falló ({e})", "error")
                    break
                for m in malos[-1].split(","):
                    RECHAZADOS.add(norm(m.strip().strip("'\"")))
                log(f"Webull no reconoce {malos[-1]}: lo salto y reintento", "aviso")
        with db() as c:
            for f in filas or []:
                try:
                    c.execute("INSERT OR REPLACE INTO precios VALUES(?,?,?,?,?)", (norm(f.get("symbol")), float(f.get("price") or 0),
                              float(f.get("change_ratio") or 0) * 100, float(f.get("market_value") or 0), time.time()))
                    n += 1
                except (TypeError, ValueError):
                    pass
    ESTADO["ultimo_precio"] = time.time()
    return n


def mercado_abierto():
    a = datetime.now(ET)
    return a.weekday() < 5 and (4, 0) <= (a.hour, a.minute) <= (20, 0)


# ---------------------------------------------------------------- bucle
def bucle():
    init_db()
    log("Investigador encendido")
    ult_scan = ult_precio = 0
    while True:
        try:
            c_ = cfg()
            if meta_get("ciks_dia") != hoy_et():
                actualizar_ciks(c_)
            if meta_get("etfs_dia") != hoy_et() or meta_get("etfs_version") != "3":
                actualizar_etfs(c_)
            u = universo(c_)
            ahora = time.time()
            if ahora - ult_scan >= int(c_["sec"].get("cada_min", 10)) * 60:
                primera = meta_get("primer_escaneo") is None
                nuevos = escanear(c_, u, primera)
                if primera:
                    meta_set("primer_escaneo", hoy_et())
                    log(f"Primer escaneo: {len(nuevos)} filings históricos cargados sin alertar")
                    marcar_resumenes_iniciales(c_, u)
                procesar_nuevos(c_, u)
                ult_scan = ahora
            if meta_get("kpis_dia") != hoy_et():
                actualizar_kpis(c_, u)
            if (mercado_abierto() and ahora - ult_precio >= int(c_["datos"].get("cada_seg", 60))) or ult_precio == 0:
                actualizar_precios(c_, u)
                ult_precio = ahora
        except Exception as e:
            ESTADO["errores"] += 1
            log(f"Error en el ciclo: {e}", "error")
            traceback.print_exc()
        time.sleep(5)


def marcar_resumenes_iniciales(c_, u):
    """En la primera corrida resume (sin alertar) los últimos 8-K de la watchlist para que la página no salga vacía."""
    n = int(c_["ia"].get("resumir_al_instalar", 6))
    if n <= 0:
        return
    with db() as c:
        filas = [dict(r) for r in c.execute("SELECT * FROM filings WHERE form LIKE '8-K%' ORDER BY aceptado DESC")]
    hechos = 0
    for f in filas:
        if hechos >= n:
            break
        if not u.get(f["ticker"], {}).get("watch"):
            continue
        try:
            r, s = resumir(c_, f, u[f["ticker"]])
            if r:
                with db() as c:
                    c.execute("UPDATE filings SET resumen=?, sesgo=? WHERE acc=?", (r, s, f["acc"]))
                hechos += 1
        except Exception as e:
            log(f"{f['ticker']}: resumen inicial falló ({e})", "aviso")


# ---------------------------------------------------------------- API
def estado_json():
    c_ = cfg()
    u = universo(c_)
    with db() as c:
        precios = {r["ticker"]: dict(r) for r in c.execute("SELECT * FROM precios")}
        filings = [dict(r) for r in c.execute("SELECT acc,ticker,form,items,fecha,aceptado,url,resumen,sesgo FROM filings ORDER BY aceptado DESC LIMIT 200")]
        kp = {r["ticker"]: json.loads(r["datos"]) for r in c.execute("SELECT * FROM kpis")}
        fuentes = {r["etf"]: r["fuente"] for r in c.execute("SELECT etf, fuente FROM etf GROUP BY etf")}
    empresas = []
    for tk, d in u.items():
        p = precios.get(tk, {})
        contrib = {e: round(w * p.get("cambio", 0), 2) for e, w in d["etfs"].items() if w}  # puntos básicos del ETF
        empresas.append({"ticker": tk, "nombre": d.get("nombre", ""), "sector": d.get("sector") or ("Watchlist" if d["watch"] else "Otros"),
                         "watch": d["watch"], "etfs": d["etfs"], "cik": d.get("cik"), "precio": p.get("precio"),
                         "cambio": p.get("cambio"), "cap": p.get("cap"), "contrib_pb": contrib, "kpis": kp.get(tk)})
    etfs = {e: {"precio": precios.get(e, {}).get("precio"), "cambio": precios.get(e, {}).get("cambio"), "fuente": fuentes.get(e)} for e in ("SPY", "QQQ", "IWM")}
    with LOCK:
        bit = LOG[-80:]
    return {"ahora": time.time(), "estado": {k: v for k, v in ESTADO.items()}, "etfs": etfs, "empresas": empresas,
            "filings": filings, "items8k": ITEMS_8K, "log": bit, "watchlist": c_["universo"]["watchlist"]}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path.split("?")[0]
        p = re.sub(r"^/oficina/investigador", "", p) or "/"
        try:
            if p in ("/", "/index.html"):
                with open(os.path.join(APP, "index.html"), "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            elif p == "/salud":
                self._send(200, json.dumps({"ok": True, "ultimo_escaneo": ESTADO["ultimo_escaneo"]}).encode(), "application/json")
            elif p == "/api/estado":
                self._send(200, json.dumps(estado_json()).encode(), "application/json")
            else:
                self._send(404, b"no", "text/plain")
        except Exception as e:
            self._send(500, json.dumps({"error": str(e)}).encode(), "application/json")


if __name__ == "__main__":
    init_db()
    threading.Thread(target=bucle, daemon=True).start()
    puerto = int(os.environ.get("PUERTO", "8300"))
    print(f"Investigador escuchando en :{puerto}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", puerto), H).serve_forever()
