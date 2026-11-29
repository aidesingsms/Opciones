# contexto v1 — VIX (VIX, VIX9D, VIX3M, VVIX) + calendario económico para opciones.aidesing.com
# Solo lee y avisa por Telegram (sendMessage). No envía órdenes ni cambia reglas de Vigía/motor.
import json, os, sqlite3, threading, time, math, traceback, urllib.request, urllib.parse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import tomllib
except ImportError:  # pragma: no cover
    tomllib = None
try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
except Exception:  # sin tzdata: aproximación EST/EDT
    ET = None

CONFIG_RUTA = os.environ.get("CONTEXTO_CONFIG", "/config/config.toml")
DB_RUTA = os.environ.get("CONTEXTO_DB", "/datos/contexto.db")
DATOS_URL = os.environ.get("DATOS_URL", "http://datos:8000/tool")
TG_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TG_CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")
TG_API = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
CBOE_URL = os.environ.get("CBOE_URL", "https://cdn.cboe.com/api/global/delayed_quotes/quotes/_{s}.json")
YAHOO_URL = os.environ.get("YAHOO_URL", "https://query1.finance.yahoo.com/v8/finance/chart/%5E{s}?interval=1m&range=1d")
UA = {"User-Agent": "Mozilla/5.0 (contexto-opciones)"}

CONFIG_DEFECTO = {
    "general": {"puerto": 8300, "vix_cada_seg": 120, "calendario_cada_min": 30, "dias_calendario": 7},
    "telegram": {"activo": True, "resumen_hora": "08:45", "aviso_min_antes": 10,
                 "ventana_min_antes": 10, "ventana_min_despues": 10,
                 "avisar_regimen": True, "enfriamiento_regimen_min": 30},
    "vix": {"bandas": [15, 20, 30], "simbolos": ["VIX", "VIX9D", "VIX3M", "VVIX"], "fuentes": ["yahoo", "cboe"]},
    "eventos": {
        "alto": ["Non-Farm Payrolls", "Unemployment Rate", "CPI", "Core CPI", "PPI", "PCE", "Core PCE",
                 "FOMC", "Fed Funds", "Interest Rate Decision", "Powell", "GDP", "Retail Sales",
                 "ISM Mfg PMI", "ISM N-Mfg PMI", "JOLTS", "Average Earnings MM"],
        "medio": ["ADP", "Initial Jobless", "Jobless Claims", "U Mich Sentiment", "Consumer Confidence",
                  "Durable Goods", "New Home Sales", "Existing Home Sales", "Crude", "EIA", "Fed"],
        "fed_es_alto": True,
    },
    "feriados": ["2026-11-26", "2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26",
                 "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24"],
}

ESTADO = {"vix": {}, "vix_fuente": None, "vix_ts": None, "eventos": [], "cal_ts": None,
          "spy": None, "qqq": None, "errores": [], "inicio": time.time()}
CANDADO = threading.Lock()


def log(*a):
    print(datetime.now(timezone.utc).strftime("%H:%M:%S"), *a, flush=True)


def error(msg):
    log("ERROR", msg)
    with CANDADO:
        ESTADO["errores"] = (ESTADO["errores"] + [{"ts": int(time.time()), "msg": str(msg)[:300]}])[-20:]


def mezclar(base, extra):
    out = dict(base)
    for k, v in (extra or {}).items():
        out[k] = mezclar(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


def cargar_config():
    cfg = CONFIG_DEFECTO
    if tomllib and os.path.exists(CONFIG_RUTA):
        try:
            with open(CONFIG_RUTA, "rb") as f:
                cfg = mezclar(CONFIG_DEFECTO, tomllib.load(f))
        except Exception as e:
            error(f"config.toml inválido, uso valores por defecto: {e}")
    return cfg


CFG = cargar_config()


# ---------- tiempo ET ----------
def ahora_et():
    u = datetime.now(timezone.utc)
    if ET:
        return u.astimezone(ET)
    # aproximación DST EE.UU.: 2º domingo de marzo a 1er domingo de noviembre
    y = u.year
    mar = datetime(y, 3, 8, 7, tzinfo=timezone.utc); mar += timedelta(days=(6 - mar.weekday()) % 7)
    nov = datetime(y, 11, 1, 6, tzinfo=timezone.utc); nov += timedelta(days=(6 - nov.weekday()) % 7)
    off = -4 if mar <= u < nov else -5
    return u.astimezone(timezone(timedelta(hours=off)))


def a_et(dt_utc):
    if ET:
        return dt_utc.astimezone(ET)
    return dt_utc + (ahora_et().utcoffset() or timedelta(hours=-5))


def dia_habil(d=None):
    d = d or ahora_et()
    return d.weekday() < 5 and d.strftime("%Y-%m-%d") not in set(CFG.get("feriados", []))


# ---------- base de datos ----------
def db():
    c = sqlite3.connect(DB_RUTA, timeout=10)
    c.execute("PRAGMA journal_mode=WAL")
    return c


def iniciar_db():
    os.makedirs(os.path.dirname(DB_RUTA), exist_ok=True)
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS vix(ts INTEGER, vix REAL, vix9d REAL, vix3m REAL, vvix REAL,
                     fuente TEXT)""")
        c.execute("CREATE INDEX IF NOT EXISTS vix_ts ON vix(ts)")
        c.execute("""CREATE TABLE IF NOT EXISTS eventos(clave TEXT PRIMARY KEY, ts_utc INTEGER, nombre TEXT,
                     impacto TEXT, periodo TEXT, unidad TEXT, previo TEXT, pronostico TEXT, real TEXT,
                     fed INTEGER, tipo TEXT, visto INTEGER)""")
        c.execute("CREATE TABLE IF NOT EXISTS avisos(clave TEXT PRIMARY KEY, ts INTEGER)")


def ya_avisado(clave):
    with db() as c:
        return c.execute("SELECT 1 FROM avisos WHERE clave=?", (clave,)).fetchone() is not None


def marcar_avisado(clave):
    with db() as c:
        c.execute("INSERT OR IGNORE INTO avisos VALUES(?,?)", (clave, int(time.time())))


# ---------- HTTP ----------
def http_json(url, datos=None, timeout=15):
    cuerpo = json.dumps(datos).encode() if datos is not None else None
    h = dict(UA)
    if cuerpo is not None:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=cuerpo, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def herramienta(tool, args):
    r = http_json(DATOS_URL, {"tool": tool, "args": args}, timeout=30)
    if isinstance(r, dict) and r.get("ok") is False:
        raise RuntimeError(f"datos/{tool}: {r.get('error') or r}")
    d = r.get("data") if isinstance(r, dict) and "data" in r and "ok" in r else r
    if isinstance(d, str):
        try:
            d = json.loads(d)
        except Exception:
            pass
    return d


def num(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


# ---------- VIX ----------
def vix_cboe(s):
    d = http_json(CBOE_URL.format(s=s))
    d = d.get("data", d)
    v = num(d.get("current_price")) or num(d.get("last")) or num(d.get("close"))
    return v, num(d.get("prev_day_close"))


def vix_yahoo(s):
    d = http_json(YAHOO_URL.format(s=s))
    m = d["chart"]["result"][0]["meta"]
    return num(m.get("regularMarketPrice")), num(m.get("chartPreviousClose") or m.get("previousClose"))


def actualizar_vix():
    res, previos, fuente = {}, {}, None
    lectores = {"cboe": vix_cboe, "yahoo": vix_yahoo}
    for nombre in CFG["vix"].get("fuentes", ["yahoo", "cboe"]):
        f = lectores.get(nombre)
        if not f: continue
        res, previos = {}, {}
        for s in CFG["vix"]["simbolos"]:
            try:
                v, p = f(s)
                if v:
                    res[s], previos[s] = v, p
            except Exception as e:
                log(f"{nombre} {s}: {e}")
        if res.get("VIX"):
            fuente = nombre
            break
    if not res.get("VIX"):
        error("No pude leer el VIX ni de CBOE ni de Yahoo")
        return
    spy = qqq = None
    try:
        snap = herramienta("get_stock_snapshot", {"symbols": "SPY,QQQ", "category": "US_ETF",
                                                  "extend_hour_required": True, "overnight_required": False})
        filas = snap if isinstance(snap, list) else (snap or {}).get("data", [])
        for f in filas or []:
            if f.get("symbol") == "SPY": spy = num(f.get("price"))
            if f.get("symbol") == "QQQ": qqq = num(f.get("price"))
    except Exception as e:
        log(f"snapshot SPY/QQQ: {e}")
    with CANDADO:
        anterior = ESTADO.get("vix", {})
        ESTADO.update({"vix": res, "vix_prev": previos, "vix_fuente": fuente, "vix_ts": int(time.time()),
                       "spy": spy or ESTADO.get("spy"), "qqq": qqq or ESTADO.get("qqq")})
    with db() as c:
        c.execute("INSERT INTO vix VALUES(?,?,?,?,?,?)", (int(time.time()), res.get("VIX"), res.get("VIX9D"),
                                                       res.get("VIX3M"), res.get("VVIX"), fuente))
    revisar_cambio_regimen(anterior, res)


def banda(v):
    b = CFG["vix"]["bandas"]
    if v is None: return None
    if v < b[0]: return "CALMA"
    if v < b[1]: return "NORMAL"
    if v < b[2]: return "TENSIÓN"
    return "PÁNICO"


def regimen(vx=None):
    vx = vx if vx is not None else ESTADO.get("vix", {})
    v, v9, v3 = vx.get("VIX"), vx.get("VIX9D"), vx.get("VIX3M")
    r9 = round(v9 / v, 3) if v and v9 else None
    r3 = round(v / v3, 3) if v and v3 else None
    notas = []
    if r9 is not None and r9 > 1:
        notas.append("VIX9D > VIX: estrés de corto plazo, espera días más movidos")
    if r3 is not None and r3 > 1:
        notas.append("VIX > VIX3M (backwardation): miedo; las caídas pueden acelerarse")
    if r9 is not None and r9 < 0.9 and (r3 or 0) < 0.9:
        notas.append("Curva en contango marcado: entorno tranquilo, rangos más cortos")
    base = v9 or v
    mov = round(base / math.sqrt(252), 2) if base else None  # % esperado para 1 día
    return {"banda": banda(v), "ratio_9d_vix": r9, "ratio_vix_3m": r3,
            "estres_corto": bool(r9 and r9 > 1), "backwardation": bool(r3 and r3 > 1),
            "mov_esperado_pct": mov, "notas": notas}


def movimientos(reg):
    mov = reg.get("mov_esperado_pct")
    out = {}
    for t, factor in (("SPY", 1.0), ("QQQ", 1.25)):  # QQQ ~1.25× la vol de SPY (aprox.)
        p = ESTADO.get(t.lower())
        if mov and p:
            pct = mov * factor
            out[t] = {"precio": p, "pct": round(pct, 2), "usd": round(p * pct / 100, 2)}
    return out


def revisar_cambio_regimen(antes, ahora):
    tg = CFG["telegram"]
    if not tg.get("avisar_regimen") or not antes.get("VIX") or not dia_habil():
        return
    h = ahora_et()
    if not (9 <= h.hour < 16):
        return
    ra, rn = regimen(antes), regimen(ahora)
    cambios = []
    if ra["banda"] != rn["banda"]:
        cambios.append(f"VIX pasó de {ra['banda']} a {rn['banda']} ({ahora['VIX']:.2f})")
    if ra["estres_corto"] != rn["estres_corto"]:
        cambios.append("VIX9D cruzó " + ("por ENCIMA" if rn["estres_corto"] else "por DEBAJO") + " del VIX")
    if ra["backwardation"] != rn["backwardation"]:
        cambios.append("Curva " + ("ENTRÓ en backwardation" if rn["backwardation"] else "volvió a contango"))
    if not cambios:
        return
    bloque = int(time.time() // (tg.get("enfriamiento_regimen_min", 30) * 60))
    clave = f"regimen:{h:%Y-%m-%d}:{bloque}"
    if ya_avisado(clave):
        return
    marcar_avisado(clave)
    enviar("🌡️ <b>Cambio de volatilidad</b>\n" + "\n".join("• " + c for c in cambios) + nota_fuente())


def nota_fuente():
    return "\n<i>VIX vía CBOE (~15 min de retraso)</i>" if ESTADO.get("vix_fuente") == "cboe" else ""


# ---------- calendario ----------
def impacto(nombre, fed):
    n = (nombre or "").lower()
    ev = CFG["eventos"]
    if any(k.lower() in n for k in ev.get("excluir", [])): return "bajo"  # excluir v1
    if any(k.lower() in n for k in ev["alto"]): return "alto"
    if fed and ev.get("fed_es_alto", True): return "alto"
    if any(k.lower() in n for k in ev["medio"]): return "medio"
    return "bajo"


def parse_ts(s):
    if not s: return None
    s = s.replace("Z", "+0000")
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return datetime.strptime(s, fmt).astimezone(timezone.utc)
        except ValueError:
            pass
    return None


def actualizar_calendario():
    hoy = ahora_et().date()
    fin = hoy + timedelta(days=int(CFG["general"]["dias_calendario"]))
    filas, clave_pag = [], None
    for _ in range(15):
        args = {"start_date": hoy.isoformat(), "end_date": fin.isoformat()}
        if clave_pag: args["pagination_key"] = clave_pag
        d = herramienta("get_macroeconomic_calendar", args)
        lote = d.get("data", []) if isinstance(d, dict) else (d or [])
        filas += lote
        clave_pag = d.get("pagination_key") if isinstance(d, dict) else None
        if not clave_pag or not lote:
            break
    eventos = []
    for f in filas:
        t = parse_ts(f.get("publish_time"))
        if not t: continue
        nombre = (f.get("event_name") or "").strip()
        fed = bool(f.get("is_fed_related"))
        e = {"clave": f"{t:%Y%m%d%H%M}|{nombre}", "ts_utc": int(t.timestamp()), "nombre": nombre,
             "hora_et": a_et(t).strftime("%Y-%m-%d %H:%M"), "impacto": impacto(nombre, fed),
             "periodo": f.get("period"), "unidad": f.get("unit"), "previo": limpio(f.get("prior_value")),
             "pronostico": limpio(f.get("forecast_value")),
             "real": limpio(f.get("actual_value") or f.get("actual") or f.get("value")),
             "fed": fed, "tipo": f.get("indicator_type")}
        eventos.append(e)
    eventos.sort(key=lambda e: (e["ts_utc"], e["nombre"]))
    with db() as c:
        for e in eventos:
            c.execute("""INSERT INTO eventos VALUES(?,?,?,?,?,?,?,?,?,?,?,0)
                         ON CONFLICT(clave) DO UPDATE SET real=excluded.real, pronostico=excluded.pronostico,
                         impacto=excluded.impacto""",
                      (e["clave"], e["ts_utc"], e["nombre"], e["impacto"], e["periodo"], e["unidad"],
                       str(e["previo"] or ""), str(e["pronostico"] or ""), str(e["real"] or ""),
                       int(e["fed"]), e["tipo"]))
    with CANDADO:
        ESTADO.update({"eventos": eventos, "cal_ts": int(time.time())})
    log(f"calendario: {len(eventos)} eventos ({sum(e['impacto'] == 'alto' for e in eventos)} de alto impacto)")


def ventana_evento(ts=None):
    """Ventana de cuidado alrededor de eventos de alto impacto (solo informativa)."""
    ts = ts or time.time()
    tg = CFG["telegram"]
    antes, despues = tg["ventana_min_antes"] * 60, tg["ventana_min_despues"] * 60
    for e in ESTADO.get("eventos", []):
        if e["impacto"] == "alto" and e["ts_utc"] - antes <= ts <= e["ts_utc"] + despues:
            return {"activa": True, "evento": e["nombre"], "hora_et": e["hora_et"],
                    "hasta_et": a_et(datetime.fromtimestamp(e["ts_utc"] + despues, timezone.utc)).strftime("%H:%M")}
    return {"activa": False}


# ---------- Telegram (solo sendMessage) ----------
def enviar(texto):
    if not CFG["telegram"].get("activo") or not TG_TOKEN or not TG_CHAT:
        log("telegram desactivado:", texto.replace("\n", " | ")[:200])
        return False
    try:
        http_json(f"{TG_API}/bot{TG_TOKEN}/sendMessage",
                  {"chat_id": TG_CHAT, "text": texto, "parse_mode": "HTML", "disable_web_page_preview": True})
        return True
    except Exception as e:
        error(f"telegram: {e}")
        return False


def limpio(x):
    v = num(x)
    return (f"{v:.4f}".rstrip("0").rstrip(".") if v is not None else str(x)) if x not in (None, "") else ""


def fmt_ev(e):
    extra = []
    if e.get("pronostico"): extra.append(f"pron. {limpio(e['pronostico'])}")
    if e.get("previo"): extra.append(f"prev. {limpio(e['previo'])}")
    return f"{e['hora_et'][11:]} {e['nombre']}" + (f" ({', '.join(extra)})" if extra else "")


def texto_resumen():
    vx, reg = ESTADO.get("vix", {}), regimen()
    hoy = ahora_et().strftime("%Y-%m-%d")
    ev_hoy = [e for e in ESTADO.get("eventos", []) if e["hora_et"].startswith(hoy) and e["impacto"] != "bajo"]
    L = [f"🧭 <b>Contexto del día {hoy}</b>"]
    if vx.get("VIX"):
        partes = [f"VIX {vx['VIX']:.2f} ({reg['banda']})"]
        for s in ("VIX9D", "VIX3M", "VVIX"):
            if vx.get(s): partes.append(f"{s} {vx[s]:.2f}")
        L.append(" · ".join(partes))
        for n in reg["notas"]: L.append("• " + n)
        for t, m in movimientos(reg).items():
            L.append(f"Movimiento esperado {t}: ±{m['pct']:.2f}% (±${m['usd']:.2f})")
    else:
        L.append("VIX: sin dato todavía")
    if ev_hoy:
        L.append("\n<b>Eventos de hoy (ET)</b>")
        for e in ev_hoy:
            L.append(("🔴 " if e["impacto"] == "alto" else "🟡 ") + fmt_ev(e))
        tg = CFG["telegram"]
        L.append(f"<i>Ventana de cuidado: {tg['ventana_min_antes']} min antes a {tg['ventana_min_despues']} min "
                 f"después de cada 🔴 (solo aviso, Vigía no cambia)</i>")
    else:
        L.append("\nSin eventos de impacto hoy.")
    return "\n".join(L) + nota_fuente()


def revisar_avisos():
    h = ahora_et()
    if not dia_habil(h):
        return
    tg = CFG["telegram"]
    hh, mm = map(int, tg["resumen_hora"].split(":"))
    if (h.hour, h.minute) >= (hh, mm) and h.hour < 16:
        clave = f"resumen:{h:%Y-%m-%d}"
        if not ya_avisado(clave):
            marcar_avisado(clave)
            enviar(texto_resumen())
    ahora = time.time()
    for e in ESTADO.get("eventos", []):
        if e["impacto"] != "alto": continue
        faltan = e["ts_utc"] - ahora
        et_h = int(e["hora_et"][11:13])
        if 0 < faltan <= tg["aviso_min_antes"] * 60 and 7 <= et_h < 16:
            clave = f"previo:{e['clave']}"
            if not ya_avisado(clave):
                marcar_avisado(clave)
                v = ventana_evento(e["ts_utc"])
                enviar(f"⚠️ <b>En {max(1, round(faltan / 60))} min: {e['nombre']}</b>\n{fmt_ev(e)}\n"
                       f"Ventana de cuidado hasta {v.get('hasta_et', '?')} ET")


# ---------- bucles ----------
def bucle():
    ult_vix = ult_cal = 0
    while True:
        try:
            ahora, h = time.time(), ahora_et()
            activo = 4 <= h.hour < 20
            if ahora - ult_cal >= CFG["general"]["calendario_cada_min"] * 60 or not ESTADO["eventos"] and ahora - ult_cal > 300:
                ult_cal = ahora
                try:
                    actualizar_calendario()
                except Exception as e:
                    error(f"calendario: {e}")
            cada = CFG["general"]["vix_cada_seg"] if (activo and dia_habil(h)) else 1800
            if ahora - ult_vix >= cada:
                ult_vix = ahora
                try:
                    actualizar_vix()
                except Exception as e:
                    error(f"vix: {e}")
            revisar_avisos()
        except Exception:
            error(traceback.format_exc())
        time.sleep(20)


def estado_publico():
    with CANDADO:
        reg = regimen()
        ahora = time.time()
        prox = [e for e in ESTADO["eventos"] if e["ts_utc"] >= ahora - 3600][:40]
        return {"version": "contexto v1", "ahora_et": ahora_et().strftime("%Y-%m-%d %H:%M:%S"),
                "dia_habil": dia_habil(), "vix": ESTADO["vix"], "vix_prev": ESTADO.get("vix_prev", {}),
                "vix_fuente": ESTADO["vix_fuente"], "vix_ts": ESTADO["vix_ts"], "regimen": reg,
                "movimiento_esperado": movimientos(reg), "ventana_evento": ventana_evento(),
                "eventos": prox, "cal_ts": ESTADO["cal_ts"], "errores": ESTADO["errores"][-5:]}


class Manejador(BaseHTTPRequestHandler):
    def _enviar(self, codigo, cuerpo, tipo="application/json; charset=utf-8"):
        b = cuerpo if isinstance(cuerpo, bytes) else cuerpo.encode()
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        ruta = urllib.parse.urlparse(self.path).path.rstrip("/") or "/"
        if ruta.endswith("/salud"):
            ok = ESTADO["vix_ts"] is not None or time.time() - ESTADO["inicio"] < 120
            return self._enviar(200 if ok else 503, json.dumps({"ok": ok, "vix": bool(ESTADO["vix"]),
                                                                  "eventos": len(ESTADO["eventos"])}))
        if ruta.endswith("/api/contexto"):
            return self._enviar(200, json.dumps(estado_publico(), ensure_ascii=False))
        if ruta.endswith("/api/resumen"):
            return self._enviar(200, json.dumps({"texto": texto_resumen()}, ensure_ascii=False))
        if ruta.endswith("/api/vix_historia"):
            with db() as c:
                filas = c.execute("SELECT ts,vix,vix9d,vix3m,vvix FROM vix WHERE ts>=? ORDER BY ts",
                                  (int(time.time()) - 86400 * 2,)).fetchall()
            return self._enviar(200, json.dumps(filas))
        pagina = os.path.join(os.path.dirname(__file__), "index.html")
        if os.path.exists(pagina):
            with open(pagina, "rb") as f:
                return self._enviar(200, f.read(), "text/html; charset=utf-8")
        self._enviar(404, '{"error":"no existe"}')

    def log_message(self, *a):
        pass


def main():
    iniciar_db()
    log(f"contexto v1 iniciando · datos={DATOS_URL} · telegram={'sí' if TG_TOKEN and TG_CHAT else 'no'}")
    threading.Thread(target=bucle, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", int(CFG["general"]["puerto"])), Manejador).serve_forever()


if __name__ == "__main__":
    main()
