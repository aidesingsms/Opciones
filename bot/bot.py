#!/usr/bin/env python3
"""
Vigía · bot de señales CALL/PUT (solo avisa, NUNCA opera).

Lee todo lo que guarda el VPS:
  1. registro.db  (servicio 'registro'): gatillos con entrada/stop/parcial/final,
     convicción, régimen, contrato, prima, resultado y R; noticias del motor.
  2. /interno/estado (motor en vivo): estados por ticker, planes, traza con
     checks y score, noticias, modo, marca de tiempo.
  3. data/registro.json (panel): documentos guardados (footprint, trades abiertos, ...).

Agentes (todos en código; solo el Analista puede usar IA y viene apagado):
  Scanner -> Filtro de riesgo -> Contexto -> Analista -> Redactor -> Telegram
  y el Logger registra cada decisión (también los rechazos) en datos/bot.db.

Uso:
  python bot.py config.toml            # servicio 24/7
  python bot.py config.toml --probar   # lee las fuentes una vez y muestra qué ve
  python bot.py config.toml --analizar # qué habría hecho el filtro con el historial
  python bot.py config.toml --vincular # obtiene el chat_id de Telegram
"""
import json, os, re, sqlite3, sys, time, logging, threading, urllib.request, urllib.error, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

try:
    import tomllib
except ImportError:  # pragma: no cover
    import tomli as tomllib

ET = ZoneInfo("America/New_York")
log = logging.getLogger("vigia")
CONV = {"BAJA": 1, "MEDIA": 2, "ALTA": 3}
CONV_INV = {1: "BAJA", 2: "MEDIA", 3: "ALTA"}


# ----------------------------------------------------------------- utilidades
def ahora_et():
    return datetime.now(ET)

def hm(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)

def minutos(dt):
    return dt.hour * 60 + dt.minute

def parse_ts(s):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d.astimezone(ET) if d.tzinfo else d.replace(tzinfo=ET)
    except ValueError:
        return None

def jload(s, defecto=None):
    if s is None or s == "":
        return defecto
    if isinstance(s, (dict, list)):
        return s
    try:
        return json.loads(s)
    except (ValueError, TypeError):
        return defecto

def f2(x, nd=2):
    return "—" if x is None else f"{x:,.{nd}f}"

def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ----------------------------------------------------------------- fuentes de datos
class Fuentes:
    """Lectura de las tres fuentes del VPS. Nunca escribe en ellas."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.db_path = cfg["fuentes"]["registro_db"]
        self.panel_path = cfg["fuentes"].get("panel_json", "")
        self.url = cfg["fuentes"]["estado_url"]
        self.token = os.environ.get("REGISTRO_TOKEN_MOTOR", "")

    def reg(self):
        con = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True, timeout=5)
        con.row_factory = sqlite3.Row
        return con

    def estado(self):
        req = urllib.request.Request(self.url, headers={"Authorization": "Bearer " + self.token})
        with urllib.request.urlopen(req, timeout=10) as r:
            cuerpo = r.read().decode().strip()
        if not cuerpo:
            raise ValueError("el motor todavía no publica estado (respuesta vacía)")
        return json.loads(cuerpo)

    def precios(self):
        """Últimos precios del streaming de Webull del servicio 'datos' -> {ticker: (precio, ms)}."""
        url = self.cfg["fuentes"].get("datos_url")
        if not url:
            return {}
        out, ahora_ms = {}, time.time() * 1000
        try:
            with urllib.request.urlopen(url.rstrip("/") + "/stream", timeout=5) as r:
                j = json.loads(r.read().decode())
            for q in j.get("data") or []:
                if ahora_ms - (q.get("stream_at") or 0) < 120000:
                    self._q(out, q)
        except Exception as e:  # noqa: BLE001
            log.debug("stream: %s", e)
        self.fuente_precios = "stream" if out else "http"
        if not out:
            out = self.precios_http(url)
        return out

    @staticmethod
    def _q(out, q):
        try:
            out[q["symbol"]] = (float(q.get("price") or q.get("close")), q.get("stream_at") or q.get("last_trade_time"),
                                float(q.get("change_ratio") or 0))
        except (KeyError, TypeError, ValueError):
            pass

    def precios_http(self, url):
        """Plan B: snapshot HTTP de Webull vía el servicio datos (máx. 1 vez cada 15 s, 2 llamadas)."""
        if time.time() - getattr(self, "_http_ts", 0) < 15 and getattr(self, "_http_cache", None):
            return self._http_cache
        tks = self.cfg["fuentes"].get("tickers", ["SPY", "QQQ", "IWM", "TSLA", "NVDA", "SPCX", "AAPL", "AMZN", "GOOGL",
                                                   "MSFT", "META", "AMD", "MRVL", "MSTR", "PLTR", "MU"])
        etf = [t for t in tks if t in ("SPY", "QQQ", "IWM")]
        stk = [t for t in tks if t not in etf]
        out = {}
        for cat, syms in (("US_ETF", etf), ("US_STOCK", stk)):
            if not syms:
                continue
            body = json.dumps({"tool": "get_stock_snapshot", "args": {"symbols": ",".join(syms), "category": cat,
                                                                       "extend_hour_required": True}}).encode()
            req = urllib.request.Request(url.rstrip("/") + "/tool", data=body, headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    j = json.loads(r.read().decode())
            except Exception as e:  # noqa: BLE001
                log.debug("snapshot http: %s", e); continue
            d = j.get("data")
            filas = d if isinstance(d, list) else (d or {}).get("result") or (d or {}).get("data") or []
            for q in filas if isinstance(filas, list) else []:
                if isinstance(q, dict):
                    self._q(out, q)
        self._http_ts, self._http_cache = time.time(), out
        return out

    def panel(self):
        if not self.panel_path or not os.path.exists(self.panel_path):
            return {}
        with open(self.panel_path, encoding="utf-8") as fh:
            return json.load(fh)


# ----------------------------------------------------------------- logger (bot.db)
ESQUEMA = """
CREATE TABLE IF NOT EXISTS decisiones (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  tipo TEXT NOT NULL,          -- SENAL / PARCIAL / CIERRE / SALUD / RESUMEN / NOTICIA
  gatillo_id INTEGER,
  ticker TEXT, direccion TEXT,
  etapa TEXT,                  -- scanner / riesgo / contexto / analista / redactor
  aprobada INTEGER,
  conviccion_motor TEXT, conviccion_final TEXT,
  motivo TEXT,
  detalle TEXT,                -- JSON con todo lo que se evaluó
  mensaje TEXT,
  enviado INTEGER DEFAULT 0,
  tokens INTEGER DEFAULT 0, costo REAL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_dec_ts ON decisiones(ts);
CREATE TABLE IF NOT EXISTS visto (
  gatillo_id INTEGER PRIMARY KEY,
  parcial INTEGER DEFAULT 0,
  cerrado INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS precios (ticker TEXT, ts INTEGER, precio REAL, PRIMARY KEY (ticker, ts));
CREATE TABLE IF NOT EXISTS seguimiento (
  gatillo_id INTEGER PRIMARY KEY,
  ticker TEXT, direccion TEXT, t_act INTEGER,      -- activación (ms)
  entrada REAL, riesgo REAL,
  mfe_r REAL, mae_r REAL,
  r5 REAL, r15 REAL, r30 REAL, r60 REAL,           -- R del precio a +5/15/30/60 min
  ultimo_ts INTEGER, terminado INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS corredor (
  gatillo_id INTEGER PRIMARY KEY,
  ticker TEXT, direccion TEXT, t_act INTEGER,
  entrada REAL, stop REAL, riesgo REAL,
  mejor REAL, mfe_r REAL, trail REAL,
  estado TEXT DEFAULT 'ESPERA',                    -- ESPERA (antes de +1R) / TRAIL / FIN
  vela_aviso TEXT, r_aviso REAL,
  r_salida REAL, motivo TEXT, ts_fin TEXT
);
"""

class Logger:
    def __init__(self, ruta):
        os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
        self.con = sqlite3.connect(ruta, timeout=10, check_same_thread=False)  # el Trabajador lo usa bajo lock
        self.con.row_factory = sqlite3.Row
        self.con.executescript(ESQUEMA)
        self.con.commit()

    def get(self, k, d=None):
        r = self.con.execute("select v from kv where k=?", (k,)).fetchone()
        return r[0] if r else d

    def set(self, k, v):
        self.con.execute("insert into kv(k,v) values(?,?) on conflict(k) do update set v=excluded.v", (k, str(v)))
        self.con.commit()

    def decision(self, **kw):
        kw.setdefault("ts", ahora_et().isoformat(timespec="seconds"))
        if isinstance(kw.get("detalle"), (dict, list)):
            kw["detalle"] = json.dumps(kw["detalle"], ensure_ascii=False, default=str)
        cols = ",".join(kw)
        cur = self.con.execute(f"insert into decisiones({cols}) values({','.join('?' * len(kw))})", list(kw.values()))
        self.con.commit()
        return cur.lastrowid

    def marcar_enviado(self, did):
        self.con.execute("update decisiones set enviado=1 where id=?", (did,))
        self.con.commit()

    def visto(self, gid):
        r = self.con.execute("select parcial, cerrado from visto where gatillo_id=?", (gid,)).fetchone()
        return (r[0], r[1]) if r else None

    def set_visto(self, gid, parcial=0, cerrado=0):
        self.con.execute(
            "insert into visto(gatillo_id,parcial,cerrado) values(?,?,?) on conflict(gatillo_id) do update set "
            "parcial=max(parcial,excluded.parcial), cerrado=max(cerrado,excluded.cerrado)", (gid, parcial, cerrado))
        self.con.commit()

    def enviadas_hoy(self, dia):
        return self.con.execute("select count(*) from decisiones where tipo='SENAL' and enviado=1 and ts like ?",
                                (dia + "%",)).fetchone()[0]

    def ultima_senal(self, ticker, direccion):
        r = self.con.execute("select ts from decisiones where tipo='SENAL' and enviado=1 and ticker=? and direccion=? "
                             "order by id desc limit 1", (ticker, direccion)).fetchone()
        return parse_ts(r[0]) if r else None

    def gasto_ia_hoy(self, dia):
        return self.con.execute("select coalesce(sum(costo),0) from decisiones where ts like ?", (dia + "%",)).fetchone()[0]


# ----------------------------------------------------------------- Telegram
class Telegram:
    def __init__(self, cfg):
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.chat = os.environ.get("TELEGRAM_CHAT_ID", "")
        self.offset = 0
        self.salida = []  # para pruebas

    @property
    def listo(self):
        return bool(self.token and self.chat)

    def _api(self, metodo, datos, timeout=15):
        url = f"https://api.telegram.org/bot{self.token}/{metodo}"
        body = urllib.parse.urlencode(datos).encode()
        with urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=timeout) as r:
            return json.loads(r.read().decode())

    def enviar(self, texto):
        if len(texto) > 4000:
            from revision import partir
            return all([self.enviar(t) for t in partir(texto)])
        self.salida.append(texto)
        if not self.listo:
            log.info("[sin Telegram] %s", texto.replace("\n", " | ")[:300])
            return False
        try:
            self._api("sendMessage", {"chat_id": self.chat, "text": texto, "parse_mode": "HTML",
                                      "disable_web_page_preview": "true"})
            return True
        except Exception as e:  # noqa: BLE001
            log.warning("Telegram falló: %s", e)
            return False

    def comandos(self):
        """Devuelve los comandos nuevos que mandó TU chat (los demás se ignoran)."""
        if not self.token:
            return []
        try:
            r = self._api("getUpdates", {"offset": self.offset, "timeout": 0}, timeout=10)
        except Exception as e:  # noqa: BLE001
            log.debug("getUpdates: %s", e)
            return []
        out = []
        for u in r.get("result", []):
            self.offset = u["update_id"] + 1
            m = u.get("message") or {}
            if str((m.get("chat") or {}).get("id")) == str(self.chat) and m.get("text", "").startswith("/"):
                out.append(m["text"].strip())
        return out


# ----------------------------------------------------------------- agentes
class Scanner:
    """Detecta gatillos nuevos, parciales y cierres en registro.db."""

    def __init__(self, fuentes, logger):
        self.f, self.L = fuentes, logger

    def inicializar(self):
        """Primer arranque: todo lo que ya existe se marca como visto (sin avalancha)."""
        if self.L.get("ultimo_id") is not None:
            return
        with self.f.reg() as con:
            filas = con.execute("select id, ts_parcial, estado from gatillos").fetchall()
        for r in filas:
            self.L.set_visto(r["id"], 1 if r["ts_parcial"] else 0, 1 if r["estado"] == "CERRADO" else 0)
        self.L.set("ultimo_id", max([r["id"] for r in filas], default=0))
        log.info("Scanner: %d gatillos previos marcados como vistos", len(filas))

    def eventos(self):
        ultimo = int(self.L.get("ultimo_id", 0))
        ev = []
        with self.f.reg() as con:
            nuevos = con.execute("select * from gatillos where id > ? order by id", (ultimo,)).fetchall()
            abiertos = con.execute("select * from gatillos where id <= ? and (estado='ABIERTO' or ts >= ?)",
                                   (ultimo, (ahora_et() - timedelta(days=2)).isoformat())).fetchall()
        for r in nuevos:
            ev.append(("SENAL", dict(r)))
            self.L.set_visto(r["id"])
            ultimo = max(ultimo, r["id"])
        for r in list(nuevos) + list(abiertos):
            v = self.L.visto(r["id"]) or (0, 0)
            if r["ts_parcial"] and not v[0]:
                ev.append(("PARCIAL", dict(r)))
                self.L.set_visto(r["id"], parcial=1)
            if r["estado"] == "CERRADO" and not v[1]:
                ev.append(("CIERRE", dict(r)))
                self.L.set_visto(r["id"], cerrado=1)
        self.L.set("ultimo_id", ultimo)
        return ev


class Seguidor:
    """Mide con precios en vivo lo que hizo cada gatillo: MFE/MAE en R y R a +5/15/30/60 min."""
    HORIZ = (5, 15, 30, 60)

    def __init__(self, cfg, fuentes, logger):
        self.c, self.f, self.L = cfg, fuentes, logger
        self.px = {}
        self._ult_grabado = {}

    def actualizar(self):
        try:
            self.px = self.f.precios()
        except Exception as e:  # noqa: BLE001
            log.debug("stream de precios: %s", e)
            return
        ahora_ms = int(time.time() * 1000)
        # 1. grabar precios cada 15 s por ticker (base de horizontes y revisión)
        for tk, (p, _, _) in self.px.items():
            if ahora_ms - self._ult_grabado.get(tk, 0) >= 15000:
                self.L.con.execute("insert or ignore into precios values(?,?,?)", (tk, ahora_ms, p))
                self._ult_grabado[tk] = ahora_ms
        # 2. dar de alta gatillos nuevos de hoy
        dia = ahora_et().strftime("%Y-%m-%d")
        vela = self.c["riesgo"].get("vela_min", 3)
        with self.f.reg() as con:
            nuevos = con.execute("select id,ticker,direccion,ts,entrada,stop from gatillos where ts like ?",
                                 (dia + "%",)).fetchall()
        for g in nuevos:
            t = parse_ts(g["ts"])
            if not t or g["entrada"] is None or g["stop"] is None or g["entrada"] == g["stop"]:
                continue
            self.L.con.execute("insert or ignore into seguimiento(gatillo_id,ticker,direccion,t_act,entrada,riesgo) "
                               "values(?,?,?,?,?,?)", (g["id"], g["ticker"], g["direccion"],
                                                      int((t + timedelta(minutes=vela)).timestamp() * 1000),
                                                      g["entrada"], abs(g["entrada"] - g["stop"])))
        # 3. actualizar los que siguen dentro de la ventana de 60 min
        for s in self.L.con.execute("select * from seguimiento where terminado=0").fetchall():
            q = self.px.get(s["ticker"])
            if not q:
                continue
            p = q[0]
            r = (p - s["entrada"]) / s["riesgo"] * (1 if s["direccion"] == "CALL" else -1)
            mfe = max(r, s["mfe_r"] if s["mfe_r"] is not None else r)
            mae = min(r, s["mae_r"] if s["mae_r"] is not None else r)
            minu = (ahora_ms - s["t_act"]) / 60000
            sets = {"mfe_r": round(mfe, 3), "mae_r": round(mae, 3), "ultimo_ts": ahora_ms}
            for h in self.HORIZ:
                if s[f"r{h}"] is None and minu >= h:
                    sets[f"r{h}"] = round(r, 3)
            if minu >= self.HORIZ[-1] or (minu > 0 and not self._en_sesion()):
                sets["terminado"] = 1
            self.L.con.execute("update seguimiento set " + ",".join(f"{k}=?" for k in sets) + " where gatillo_id=?",
                               list(sets.values()) + [s["gatillo_id"]])
        # 4. limpieza
        lim = ahora_ms - self.c.get("seguimiento", {}).get("retencion_precios_dias", 10) * 86400000
        self.L.con.execute("delete from precios where ts < ?", (lim,))
        self.L.con.commit()

    def _en_sesion(self):
        a = ahora_et()
        return a.weekday() < 5 and hm("09:30") <= minutos(a) < hm("16:00")

    def mercado(self, ticker, indices):
        out = {}
        for tk in [ticker] + [i for i in indices if i != ticker]:
            q = self.px.get(tk)
            if q:
                out[tk] = {"precio": q[0], "dia_pct": round(q[2] * 100, 2)}
        return out


class Corredor:
    """Deja correr las señales enviadas: stop del plan hasta +activar_r; luego trailing a distancia_r del mejor precio.
    Solo avisa por Telegram. Nunca opera."""

    def __init__(self, cfg, logger, tg, silenciado):
        self.c = cfg.get("corredor") or {}
        self.tks24 = (cfg.get("riesgo") or {}).get("tickers_24h", [])
        self.L, self.tg, self.silenciado = logger, tg, silenciado

    @property
    def activo(self):
        return bool(self.c.get("activo"))

    def _lado(self, d):
        return 1 if d == "CALL" else -1

    def linea_senal(self, g):
        if not self.activo or g.get("entrada") is None or g.get("stop") is None:
            return ""
        rg = abs(g["entrada"] - g["stop"])
        return (f"\n🏃 <b>Dejar correr</b>: stop del plan {f2(g['stop'])} (sin FALLIDA) · trailing desde "
                f"+{self.c.get('activar_r', 1.0):g}R a {self.c.get('distancia_r', 1.0):g}R del mejor precio (1R = {f2(rg)})")

    def alta(self, g):
        if not self.activo or g.get("entrada") is None or g.get("stop") is None or g["entrada"] == g["stop"]:
            return
        t = parse_ts(g.get("ts")) or ahora_et()
        vela = (self.c.get("vela_min") or 3)
        self.L.con.execute("insert or ignore into corredor(gatillo_id,ticker,direccion,t_act,entrada,stop,riesgo,mejor,mfe_r) "
                           "values(?,?,?,?,?,?,?,?,0)", (g["id"], g["ticker"], g["direccion"],
                                                         int((t + timedelta(minutes=vela)).timestamp() * 1000),
                                                         g["entrada"], g["stop"], abs(g["entrada"] - g["stop"]), g["entrada"]))
        self.L.con.commit()

    def _avisar(self, s, texto):
        self.L.decision(tipo="CORREDOR", gatillo_id=s["gatillo_id"], ticker=s["ticker"], direccion=s["direccion"],
                        etapa="corredor", aprobada=1, mensaje=texto)
        if not self.silenciado():
            self.tg.enviar(texto)

    def _fin(self, s, r, motivo, icono, precio):
        self.L.con.execute("update corredor set estado='FIN', r_salida=?, motivo=?, ts_fin=? where gatillo_id=?",
                           (round(r, 3), motivo, ahora_et().isoformat(timespec="seconds"), s["gatillo_id"]))
        self._avisar(s, f"{icono} <b>{esc(s['ticker'])} {s['direccion']}</b> · {motivo} en {f2(precio)} · "
                        f"<b>{r:+.2f}R</b> · MFE {s['mfe_r'] or 0:+.2f}R")

    def actualizar(self, px, ahora=None):
        if not self.activo:
            return
        a = ahora or ahora_et()
        act, dist = float(self.c.get("activar_r", 1.0)), float(self.c.get("distancia_r", 1.0))
        paso, hc = float(self.c.get("paso_r", 0.25)), self.c.get("hora_cierre", "15:55")
        vela_min = int(self.c.get("vela_min") or 3)
        en_sesion = a.weekday() < 5 and hm("09:30") <= minutos(a) < hm("16:00")
        for s in [dict(r) for r in self.L.con.execute("select * from corredor where estado<>'FIN'").fetchall()]:
            q = px.get(s["ticker"])
            es24 = s["ticker"] in self.tks24
            if not q or (not es24 and not en_sesion and minutos(a) < hm("16:00")):
                continue
            if a.timestamp() * 1000 < s["t_act"]:
                continue                                  # la vela de activación todavía no cerró
            p, lado, e, rg = float(q[0]), self._lado(s["direccion"]), s["entrada"], s["riesgo"]
            r = lado * (p - e) / rg
            mejor = p if lado * (p - s["mejor"]) > 0 else s["mejor"]
            mfe = lado * (mejor - e) / rg
            s["mfe_r"] = round(max(mfe, s["mfe_r"] or 0), 3)
            sets = {"mejor": mejor, "mfe_r": s["mfe_r"]}
            if not es24 and minutos(a) >= hm(hc):
                self.L.con.execute("update corredor set mejor=?, mfe_r=? where gatillo_id=?", (mejor, s["mfe_r"], s["gatillo_id"]))
                self._fin(s, r, "cierre del día", "🔔", p); continue
            if s["estado"] == "ESPERA":
                if r <= -1:
                    self._fin(s, -1.0, "tocó el stop del plan", "⛔", p); continue
                if mfe >= act:
                    trail = mejor - lado * dist * rg
                    sets.update(estado="TRAIL", trail=trail, r_aviso=round(mfe - dist, 2))
                    self._avisar(s, f"🔒 <b>{esc(s['ticker'])} {s['direccion']}</b> llegó a {mfe:+.2f}R · "
                                    f"trailing activo: stop en <b>{f2(trail)}</b> (asegura {mfe - dist:+.2f}R)")
            else:
                trail = s["trail"]
                nuevo = mejor - lado * dist * rg
                if lado * (nuevo - trail) > 0:
                    trail = nuevo; sets["trail"] = trail
                if lado * (p - trail) <= 0:
                    self.L.con.execute("update corredor set mejor=?, mfe_r=?, trail=? where gatillo_id=?",
                                       (mejor, s["mfe_r"], trail, s["gatillo_id"]))
                    self._fin(s, lado * (trail - e) / rg, "salida por trailing", "🏁", trail); continue
                asegura = lado * (trail - e) / rg
                vela = f"{a:%Y-%m-%d}-{(minutos(a) - 570) // vela_min}"
                if asegura - (s["r_aviso"] or 0) >= paso and vela != s["vela_aviso"]:
                    sets.update(r_aviso=round(asegura, 2), vela_aviso=vela)
                    self._avisar(s, f"⬆️ <b>{esc(s['ticker'])} {s['direccion']}</b> trailing sube a <b>{f2(trail)}</b> · "
                                    f"asegura {asegura:+.2f}R (máx {mfe:+.2f}R)")
            self.L.con.execute("update corredor set " + ",".join(f"{k}=?" for k in sets) + " where gatillo_id=?",
                               list(sets.values()) + [s["gatillo_id"]])
        self.L.con.commit()

    def nota_cierre(self, gid):
        if not self.activo or not self.c.get("avisar_cierre_motor", True):
            return ""
        s = self.L.con.execute("select * from corredor where gatillo_id=?", (gid,)).fetchone()
        if not s or s["estado"] == "FIN":
            return ""
        nivel = s["trail"] if s["estado"] == "TRAIL" else s["stop"]
        return (f"\n🏃 Es la salida del motor (referencia). El corredor sigue: stop en <b>{f2(nivel)}</b>"
                + (" (trailing)" if s["estado"] == "TRAIL" else " (stop del plan)"))

    def texto(self):
        filas = self.L.con.execute("select * from corredor order by gatillo_id desc limit 12").fetchall()
        if not filas:
            return "🏃 Corredor: sin trades seguidos todavía."
        L = ["<b>🏃 Corredor</b> (últimos)"]
        for s in filas:
            if s["estado"] == "FIN":
                L.append(f"{esc(s['ticker'])} {s['direccion']} · {esc(s['motivo'] or '')} · {s['r_salida']:+.2f}R · MFE {s['mfe_r'] or 0:+.2f}R")
            else:
                nivel = s["trail"] if s["estado"] == "TRAIL" else s["stop"]
                L.append(f"{esc(s['ticker'])} {s['direccion']} · {s['estado']} · stop {f2(nivel)} · MFE {s['mfe_r'] or 0:+.2f}R")
        return "\n".join(L)


class FiltroRiesgo:
    """Reglas duras, gratis y repetibles. Corre ANTES de cualquier IA."""

    def __init__(self, cfg, logger):
        self.c, self.L = cfg["riesgo"], logger

    def evaluar(self, g, ahora=None):
        c = self.c
        ahora = ahora or ahora_et()
        motivos, avisos = [], []
        t = parse_ts(g.get("ts")) or ahora
        e, s, p, fin = g.get("entrada"), g.get("stop"), g.get("parcial"), g.get("final")
        tk, d = g.get("ticker"), g.get("direccion")

        # 1. Antigüedad: si el registro lo vio tarde, ya no sirve como señal
        # el ts del motor es la APERTURA de la vela de 3 min; se activa al cierre
        edad = (ahora - t).total_seconds() / 60 - c.get("vela_min", 3)
        if edad > c["max_minutos_retraso"]:
            motivos.append(f"llegó {edad:.0f} min tarde")

        # 2. Horario (acciones; BTC y 24h se saltan)
        if tk not in c.get("tickers_24h", []):
            m = minutos(t)
            if not (hm(c["inicio"]) <= m < hm(c["fin"])):
                motivos.append(f"fuera de horario ({t:%H:%M} ET)")
            zi, zf = c.get("zona_muerta", ["12:00", "13:30"])
            if hm(zi) <= m < hm(zf):
                (motivos if c.get("bloquear_zona_muerta") else avisos).append("zona muerta 12:00–13:30")

        # 3. Geometría del plan
        rr_p = rr_f = stop_atr = None
        if None not in (e, s) and e != s:
            riesgo = abs(e - s)
            if p is not None:
                rr_p = abs(p - e) / riesgo
            if fin is not None:
                rr_f = abs(fin - e) / riesgo
            if g.get("atr"):
                stop_atr = riesgo / g["atr"]
            # el stop tiene que estar del lado correcto
            if (d == "CALL" and s >= e) or (d == "PUT" and s <= e):
                motivos.append("stop del lado equivocado")
        else:
            motivos.append("sin entrada/stop")
        if rr_f is not None and rr_f < c["rr_final_min"]:
            motivos.append(f"R:R al final {rr_f:.2f} < {c['rr_final_min']}")
        if rr_p is not None and rr_p < c["rr_parcial_min"]:
            motivos.append(f"R:R a la parcial {rr_p:.2f} < {c['rr_parcial_min']}")
        if stop_atr is not None and stop_atr > c["stop_atr_max"]:
            motivos.append(f"stop a {stop_atr:.1f} ATR (> {c['stop_atr_max']})")

        # 3b. RUPTURA solo en la apertura (registro 30 días: después de 10:30 pierde)
        rh = c.get("ruptura_hasta")
        if rh and str(g.get("modo") or "").upper() == "RUPTURA" and tk not in c.get("tickers_24h", []) \
                and minutos(t) >= hm(rh):
            motivos.append(f"RUPTURA después de {rh} (solo apertura)")

        # 4. Datos viejos
        if g.get("gex_viejo"):
            (motivos if c.get("bloquear_gex_viejo") else avisos).append("GEX desactualizado")

        # 5. Cooldown y tope diario
        ult = self.L.ultima_senal(tk, d)
        if ult and (ahora - ult).total_seconds() < c["cooldown_min"] * 60:
            motivos.append(f"cooldown {c['cooldown_min']} min ({tk} {d})")
        if self.L.enviadas_hoy(ahora.strftime("%Y-%m-%d")) >= c["max_senales_dia"]:
            motivos.append(f"tope de {c['max_senales_dia']} señales/día")

        return {"aprobada": not motivos, "motivos": motivos, "avisos": avisos,
                "rr_parcial": rr_p, "rr_final": rr_f, "stop_atr": stop_atr, "edad_min": round(edad, 1)}


class Contexto:
    """Junta el contexto de mercado con los datos guardados (no llama a la IA)."""

    def __init__(self, cfg, fuentes):
        self.c, self.f = cfg["contexto"], fuentes

    def armar(self, g, estado):
        tk, d = g["ticker"], g["direccion"]
        dia = (g.get("ts") or "")[:10]
        snap = jload(g.get("snapshot"), {}) or {}
        ctx = {}

        # Score y checks del motor (snapshot del trade + traza en vivo)
        so = snap.get("scoreObj") or {}
        ctx["score"] = so.get("score")
        ctx["banda"] = so.get("band")
        partes = [f"{p.get('k')} {p.get('pts')}/{p.get('max')}" for p in (so.get("parts") or []) if isinstance(p, dict)]
        ctx["score_partes"] = partes
        traza = ((estado or {}).get("traza") or {}).get(tk + d) or []
        ult_chk = next((x for x in reversed(traza) if isinstance(x, dict) and x.get("checks")), None)
        if ult_chk:
            ctx["checks_fallan"] = [c.get("n") + (f" ({c.get('d')})" if c.get("d") not in (None, "ok") else "")
                                    for c in ult_chk["checks"] if not c.get("ok")]
            ctx["checks_ok"] = sum(1 for c in ult_chk["checks"] if c.get("ok"))
            ctx["checks_total"] = len(ult_chk["checks"])

        # Mercado: SPY/QQQ en vivo y amplitud del día (cuántos CALL vs PUT activó el motor hoy)
        trades = (estado or {}).get("trades") or {}
        idx = {}
        for i in self.c["indices"]:
            if i == tk:
                continue
            st = {lado: (trades.get(i, {}).get(lado) or {}).get("state") for lado in ("CALL", "PUT")}
            idx[i] = st
        ctx["indices"] = idx
        with self.f.reg() as con:
            amp = dict(con.execute("select direccion, count(*) from gatillos where ts like ? group by direccion",
                                   (dia + "%",)).fetchall())
            # Noticias del motor para el ticker en la última hora
            desde = ((parse_ts(g.get("ts")) or ahora_et()) - timedelta(minutes=self.c["noticias_min"]))
            nots = con.execute("select t, txt from log_motor where ticker=? and ts_visto >= ? and txt like 'Noticia%' "
                               "order by ts_visto desc limit 3", (tk, desde.isoformat())).fetchall()
            # Historial de setups parecidos
            hasta = (ahora_et() - timedelta(days=self.c["historial_dias"])).isoformat()
            hist = con.execute(
                "select count(*) n, sum(r_final>0) g, avg(r_final) r from gatillos where estado='CERRADO' "
                "and r_final is not null and modo=? and conviccion=? and ts >= ? and id <> ?",
                (g.get("modo"), g.get("conviccion"), hasta, g.get("id"))).fetchone()
            ent_src = (jload(g.get("fuentes"), {}) or {}).get("entrada")
            hsrc = con.execute(
                "select count(*) n, sum(r_final>0) g, avg(r_final) r from gatillos where estado='CERRADO' "
                "and r_final is not null and json_extract(fuentes,'$.entrada')=? and ts >= ? and id <> ?",
                (ent_src, hasta, g.get("id"))).fetchone() if ent_src else None
            hoy = con.execute("select count(*) n, coalesce(sum(r_final),0) r from gatillos where estado='CERRADO' "
                              "and ts like ?", (dia + "%",)).fetchone()
        ctx["amplitud"] = {"CALL": amp.get("CALL", 0), "PUT": amp.get("PUT", 0)}
        ctx["noticias"] = [f"{n['t']} {n['txt']}" for n in nots]
        ctx["hist_modo"] = {"n": hist["n"], "acierto": (hist["g"] or 0) / hist["n"] * 100 if hist["n"] else None,
                            "r": hist["r"], "grupo": f"{g.get('modo')}·{g.get('conviccion')}"}
        if hsrc:
            ctx["hist_entrada"] = {"n": hsrc["n"], "acierto": (hsrc["g"] or 0) / hsrc["n"] * 100 if hsrc["n"] else None,
                                   "r": hsrc["r"], "grupo": ent_src}
        ctx["hoy"] = {"cerrados": hoy["n"], "r": hoy["r"]}
        ctx["gex"] = jload(g.get("gex"), {}) or {}
        ctx["fuentes_niveles"] = jload(g.get("fuentes"), {}) or {}
        return ctx


class Analista:
    """Convicción final. Base por reglas; IA opcional (apagada por defecto)."""

    def __init__(self, cfg, logger):
        self.c, self.ia, self.L = cfg["analista"], cfg.get("ia", {}), logger

    def reglas(self, g, ctx, riesgo):
        pts = CONV.get((g.get("conviccion") or "").upper(), 2)
        notas = []
        d = g["direccion"]
        contra = "PUT" if d == "CALL" else "CALL"
        # historial del mismo modo+convicción
        for clave in ("hist_modo", "hist_entrada"):
            h = ctx.get(clave)
            if h and h["n"] and h["n"] >= self.c["historial_min_n"] and h["r"] is not None:
                if h["r"] <= self.c["historial_r_malo"]:
                    pts -= 1; notas.append(f"historial flojo en {h['grupo']} (R medio {h['r']:+.2f}, n={h['n']})")
                elif h["r"] >= self.c["historial_r_bueno"]:
                    pts += 1; notas.append(f"historial bueno en {h['grupo']} (R medio {h['r']:+.2f}, n={h['n']})")
        # índices activados en contra
        en_contra = [i for i, st in (ctx.get("indices") or {}).items()
                     if st.get(contra) in ("ACTIVADO", "PARCIAL")]
        a_favor = [i for i, st in (ctx.get("indices") or {}).items() if st.get(d) in ("ACTIVADO", "PARCIAL")]
        if en_contra:
            pts -= 1; notas.append(f"{'/'.join(en_contra)} activado en {contra}")
        elif a_favor:
            notas.append(f"{'/'.join(a_favor)} también en {d}")
        # amplitud del día
        amp = ctx.get("amplitud") or {}
        if amp.get(contra, 0) >= 3 and amp.get(contra, 0) >= 2 * max(1, amp.get(d, 0)):
            pts -= 1; notas.append(f"el día va a {contra} ({amp.get(contra)} vs {amp.get(d, 0)})")
        # precio en vivo: ¿ya se alejó de la entrada? ¿índices fuertes en contra?
        m = ctx.get("mercado") or {}
        q = m.get(g["ticker"])
        if q and g.get("atr") and g.get("entrada"):
            avance = (q["precio"] - g["entrada"]) / g["atr"] * (1 if d == "CALL" else -1)
            ctx["avance_atr"] = round(avance, 2)
            if avance > self.c.get("perseguir_atr", 1.0):
                pts -= 1; notas.append(f"el precio ya avanzó {avance:.1f} ATR desde la entrada")
            if avance < -self.c.get("perseguir_atr", 1.0):
                pts -= 1; notas.append(f"el precio ya está {abs(avance):.1f} ATR en contra")
        fuertes = [i for i, v in m.items() if i != g["ticker"] and
                   ((d == "CALL" and v["dia_pct"] <= -self.c.get("indice_dia_pct", 0.8)) or
                    (d == "PUT" and v["dia_pct"] >= self.c.get("indice_dia_pct", 0.8)))]
        if fuertes:
            pts -= 1; notas.append(f"{'/'.join(fuertes)} {m[fuertes[0]]['dia_pct']:+.1f}% hoy en contra")
        # noticias contrarias
        malo = "NEGATIVA" if d == "CALL" else "POSITIVA"
        if any(malo in n for n in ctx.get("noticias", [])):
            pts -= 1; notas.append(f"noticia {malo.lower()} reciente")
        # score del motor
        sc = ctx.get("score")
        if sc is not None and sc < self.c["score_min"]:
            pts -= 1; notas.append(f"score {sc} < {self.c['score_min']}")
        for a in riesgo.get("avisos", []):
            pts -= 1; notas.append(a)
        pts = max(1, min(3, pts))
        return CONV_INV[pts], notas

    def ia_activa(self, dia):
        return (self.ia.get("activo") and os.environ.get("ANTHROPIC_API_KEY")
                and self.L.gasto_ia_hoy(dia) < self.ia.get("tope_diario_usd", 1.0))

    def llamar(self, sistema, usuario, max_tokens=8000):
        max_tokens = max(int(max_tokens or 0), 8000)  # el modelo razona antes de escribir: espacio para ambos
        """Llamada genérica a Claude. Devuelve (texto, tokens, costo) o (None, 0, 0.0) si falla."""
        body = json.dumps({"model": self.ia.get("modelo", "claude-sonnet-5-5"), "max_tokens": max_tokens,
                           "system": [{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
                           "messages": [{"role": "user", "content": usuario}]})
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body.encode(), headers={
            "x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
            "content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                resp = json.loads(r.read().decode())
        except Exception as e:  # noqa: BLE001
            log.warning("IA falló: %s", e)
            return None, 0, 0.0
        txt = "".join(b.get("text", "") for b in resp.get("content", []))
        if not txt.strip():
            log.warning("IA sin texto: stop_reason=%s bloques=%s", resp.get("stop_reason"),
                        [x.get("type") for x in resp.get("content", [])])
        u = resp.get("usage", {})
        tin = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
        tout = u.get("output_tokens", 0)
        costo = tin / 1e6 * self.ia.get("usd_mtok_entrada", 2.0) + tout / 1e6 * self.ia.get("usd_mtok_salida", 10.0)
        return txt, tin + tout, costo

    def con_ia(self, g, ctx, riesgo, conv_reglas, notas):
        """Pide a Claude una segunda opinión breve. Devuelve (conv, motivo, tokens, costo) o None."""
        datos = {k: g.get(k) for k in ("ticker", "direccion", "modo", "ruta", "conviccion", "regimen", "entrada",
                                       "stop", "parcial", "final", "atr", "contrato", "prima", "prima_stop")}
        datos.update({"contexto": ctx, "riesgo": riesgo, "conviccion_reglas": conv_reglas, "notas_reglas": notas})
        sistema = ("Eres el analista de opciones 0DTE/1DTE de Orlando. Reglas: GEX + VWAP + EMA 9/21/50 + QQQ/SPY + "
                   "order blocks. Recibes un gatillo ya filtrado por reglas. Juzga si las noticias del contexto "
                   "afectan de verdad a este ticker en esta dirección (hora, tema, magnitud); ignora titulares genéricos. "
                   "Responde SOLO JSON: "
                   '{"conviccion":"ALTA|MEDIA|BAJA","motivo":"máx 25 palabras en español"}. '
                   "Usa CALL/PUT, nunca comprar/vender. No inventes niveles.")
        txt, tok, costo = self.llamar(sistema, json.dumps(datos, ensure_ascii=False, default=str), 200)
        if not txt:
            return None
        try:
            j = json.loads(re.search(r"\{.*\}", txt, re.S).group(0))
        except (AttributeError, ValueError):
            log.warning("IA respondió sin JSON: %s", txt[:200])
            return None
        conv = str(j.get("conviccion", conv_reglas)).upper()
        return (conv if conv in CONV else conv_reglas), j.get("motivo", ""), tok, costo


class Redactor:
    def senal(self, g, ctx, riesgo, conv, notas, motivo_ia=None):
        d = g["direccion"]
        icono = "🟢" if d == "CALL" else "🔴"
        t = parse_ts(g.get("ts"))
        fn = ctx.get("fuentes_niveles", {})
        def niv(nombre, valor, clave):
            src = fn.get(clave)
            return f"{nombre}: <b>{f2(valor)}</b>" + (f" <i>({esc(src)})</i>" if src else "")
        L = [f"{icono} <b>SEÑAL {d} — {esc(g['ticker'])}</b>  ·  convicción <b>{conv}</b>",
             f"{esc(g.get('modo') or '')} · {esc(g.get('ruta') or '')} · GEX {esc(g.get('regimen') or '?')}",
             "────────────────",
             niv("Entrada", g.get("entrada"), "entrada"),
             niv("Stop", g.get("stop"), "stop"),
             niv("Parcial", g.get("parcial"), "parcial"),
             niv("Final", g.get("final"), "final")]
        rr = []
        if riesgo.get("rr_parcial") is not None:
            rr.append(f"R:R parcial {riesgo['rr_parcial']:.2f}")
        if riesgo.get("rr_final") is not None:
            rr.append(f"final {riesgo['rr_final']:.2f}")
        if riesgo.get("stop_atr") is not None:
            rr.append(f"stop {riesgo['stop_atr']:.1f} ATR")
        if rr:
            L.append(" · ".join(rr))
        if g.get("contrato"):
            L.append(f"Opción: <code>{esc(g['contrato'])}</code>  prima {f2(g.get('prima'))} · stop prima {f2(g.get('prima_stop'))}")
        gx = ctx.get("gex") or {}
        if gx:
            L.append(f"GEX: muro CALL {gx.get('call', '—')} · muro PUT {gx.get('put', '—')} · flip {gx.get('flip') or '—'}")
        if ctx.get("score") is not None:
            chk = (f" · checks {ctx['checks_ok']}/{ctx['checks_total']}" if ctx.get("checks_total") else "")
            L.append(f"Score motor: {ctx['score']} ({ctx.get('banda') or '—'}){chk} · conv. motor {g.get('conviccion')}")
        h = ctx.get("hist_modo") or {}
        if h.get("n"):
            L.append(f"Historial {esc(h['grupo'])}: n={h['n']} · acierto {h['acierto']:.0f}% · R medio {h['r']:+.2f}")
        tmr = ctx.get("time_machine") or {}
        if tmr.get("parcial") or tmr.get("final"):
            tp, tf = tmr.get("parcial"), tmr.get("final")
            ref = tp or tf
            partes = []
            if tp:
                partes.append(f"parcial {tp['p_objetivo'] * 100:.0f}% vs stop {tp['p_stop'] * 100:.0f}%")
            if tf:
                partes.append(f"final {tf['p_objetivo'] * 100:.0f}%")
            L.append(f"🎲 Time Machine {ref['icono']}: " + " · ".join(partes)
                     + f" · R prom {ref['r_promedio']:+.2f} · {esc(ref['veredicto'])}")
        mk = ctx.get("mercado") or {}
        if mk:
            L.append("Ahora: " + " · ".join(f"{esc(k)} {v['precio']:,.2f} ({v['dia_pct']:+.1f}%)" for k, v in mk.items()))
        amp = ctx.get("amplitud") or {}
        L.append(f"Hoy el motor activó {amp.get('CALL', 0)} CALL / {amp.get('PUT', 0)} PUT")
        if notas:
            L.append("⚠️ " + esc("; ".join(notas)))
        for n in ctx.get("noticias", [])[:2]:
            L.append("📰 " + esc(n[:140]))
        if motivo_ia:
            L.append("🤖 " + esc(motivo_ia))
        L.append(f"🕒 vela {t:%H:%M} · activada {t + timedelta(minutes=3):%H:%M} ET" if t else "")
        L.append("<i>Solo señal. No se envió ninguna orden.</i>")
        return "\n".join(x for x in L if x)

    def parcial(self, g):
        return (f"✅ <b>{esc(g['ticker'])} {g['direccion']}</b> tocó la parcial {f2(g.get('parcial'))}"
                f" · siguiente objetivo {f2(g.get('final'))}")

    def cierre(self, g):
        r = g.get("r_final")
        icono = "🏁" if (r or 0) > 0 else "⛔"
        return (f"{icono} <b>{esc(g['ticker'])} {g['direccion']}</b> cerrado: {esc(g.get('resultado') or '?')}"
                f" · {('%+.2fR' % r) if r is not None else '—'} · MFE {f2(g.get('mfe_r'))}R")


# ----------------------------------------------------------------- trabajos largos (IA) fuera del bucle
class Trabajador:
    """Corre /analiza, /plan y las peticiones del panel en su propio hilo y conexión, sin frenar las señales."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.lock = threading.Lock()
        self.v = None

    def ejecutar(self, tipo, *args):
        import analista as A
        with self.lock:
            if self.v is None:
                self.v = Vigia(self.cfg, trabajador=False)
            v = self.v
            try:
                if tipo == "ANALIZA":
                    texto, tok, costo = A.analiza(v, *args)
                else:
                    texto, tok, costo = A.plan(v)
            except Exception as e:  # noqa: BLE001
                log.exception("%s falló", tipo)
                texto, tok, costo = f"⚠️ {tipo.lower()} falló: {esc(e)}", 0, 0.0
            v.L.decision(tipo=tipo, etapa="analista_ia", aprobada=1, ticker=(args[0].upper() if args else None),
                         motivo=(args[1] if len(args) > 1 else None), mensaje=texto, tokens=tok, costo=costo)
            return texto

    def en_hilo(self, tg, tipo, *args):
        def run():
            tg.enviar(self.ejecutar(tipo, *args))
        threading.Thread(target=run, daemon=True).start()

    def servir(self, puerto):
        """HTTP interno para el panel: POST /analiza {ticker, pregunta} con el token interno."""
        trab, token = self, os.environ.get("REGISTRO_TOKEN_MOTOR", "")

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                b = json.dumps(obj, ensure_ascii=False).encode()
                self.send_response(code); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

            def do_POST(self):
                if not token or self.headers.get("Authorization") != "Bearer " + token:
                    return self._send(404, {"ok": False})
                try:
                    req = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                except ValueError:
                    return self._send(400, {"ok": False, "error": "json"})
                if self.path == "/analiza":
                    tk = str(req.get("ticker") or "").upper()
                    if not re.match(r"^[A-Z.]{1,8}$", tk):
                        return self._send(400, {"ok": False, "error": "ticker"})
                    html = trab.ejecutar("ANALIZA", tk, str(req.get("pregunta") or "")[:500])
                elif self.path == "/plan":
                    html = trab.ejecutar("PLAN")
                else:
                    return self._send(404, {"ok": False})
                texto = re.sub(r"<[^>]+>", "", html).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
                self._send(200, {"ok": True, "texto": texto})

        srv = ThreadingHTTPServer(("0.0.0.0", puerto), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        log.info("Analista HTTP escuchando en :%d (solo red interna)", puerto)
        return srv


# ----------------------------------------------------------------- orquestador
# interpreta v1 — /gex TICKER: lectura GEX a pedido (servicio interpreta; solo lee, nunca opera)
INTERPRETA_URL = os.environ.get("INTERPRETA_URL", "http://interpreta:8302")


def gex_cmd(partes):
    _e = globals().get("esc") or (lambda s: s)
    tk = (partes[1] if len(partes) > 1 else "QQQ").upper().lstrip("$")
    if not re.match(r"^[A-Z.]{1,8}$", tk):
        return "Uso: /gex QQQ"
    try:
        req = urllib.request.Request(INTERPRETA_URL + "/pedido", data=json.dumps({"ticker": tk}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=8) as r:
            r.read()
        return f"⏳ Leyendo GEX de {_e(tk)}… (niveles en segundos, Claude en 15–40 s)"
    except Exception as ex:  # noqa: BLE001
        return f"⚠️ /gex: el servicio interpreta no respondió ({type(ex).__name__})."


# etrade v1 — /etrade en Vigía: login diario de E*TRADE para el conector de Claude (solo lectura, nunca opera)
ETRADE_URL = os.environ.get("ETRADE_URL", "http://etrade:8081")


def etrade_cmd(partes):
    """/etrade → link de login · /etrade CODIGO → termina el login · /etrade estado."""
    _e = globals().get("esc") or (lambda s: s)

    def llamar(ruta, cuerpo=None):
        datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
        req = urllib.request.Request(ETRADE_URL + ruta, data=datos, method="POST" if datos is not None else "GET",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.loads(r.read().decode())

    try:
        arg = partes[1].strip() if len(partes) > 1 else ""
        if arg.lower() == "estado":
            r = llamar("/estado")
            t = r.get("token") or {}
            if t.get("valido"):
                return f"✅ E*TRADE ({_e(r.get('entorno', '?'))}) conectado. Vence: {_e(str(t.get('vence', 'medianoche ET')))}"
            return f"🔐 E*TRADE ({_e(r.get('entorno', '?'))}) sin sesión activa. Escribe /etrade para entrar."
        if arg:
            r = llamar("/auth/finish", {"verificador": arg})
            if r.get("ok"):
                return "✅ E*TRADE conectado hasta medianoche ET. El conector de Claude ya puede leer tu cuenta (solo lectura)."
            return f"❌ E*TRADE: {_e(str(r.get('error', 'no se pudo')))}"
        r = llamar("/auth/start", {})
        if not r.get("ok"):
            return f"❌ E*TRADE: {_e(str(r.get('error', 'no se pudo')))}"
        return (f"🔐 E*TRADE ({_e(r.get('entorno', '?'))}): abre este link, inicia sesión y acepta.\n"
                f"{_e(r['url'])}\n\nLuego responde: /etrade CÓDIGO (el de 5 caracteres que te muestra E*TRADE).")
    except Exception as ex:  # noqa: BLE001
        return f"⚠️ E*TRADE: el servicio no respondió ({type(ex).__name__})."


# etrade v2 — cierre del día con la cuenta real de E*TRADE (solo lectura, nunca opera)
def _usd(x):
    return ("−" if x < 0 else "+") + f"${abs(x):,.2f}"


def etrade_resumen_texto(dia, sin_trades=True):
    try:
        req = urllib.request.Request(ETRADE_URL + "/resumen?" + urllib.parse.urlencode({"fecha": dia}))
        with urllib.request.urlopen(req, timeout=90) as r:
            d = json.loads(r.read().decode())
    except Exception as ex:  # noqa: BLE001
        return f"⚠️ E*TRADE: no pude armar el cierre del {esc(dia)} ({type(ex).__name__})."
    if not d.get("ok"):
        if d.get("sin_sesion"):
            return (f"🔐 <b>E*TRADE · cierre {esc(dia)}</b>\nNo hay sesión activa. "
                    "Escribe /etrade para entrar y luego /etrade hoy.")
        return f"⚠️ E*TRADE: {esc(str(d.get('error', 'sin datos')))}"
    abiertas = [a for c in d.get("cuentas", []) for a in c.get("abiertas", [])]
    if not d.get("n") and not abiertas and not sin_trades:
        return None
    n, gan = d.get("n", 0), d.get("ganadores", 0)
    L = [f"<b>💼 E*TRADE · cierre {esc(dia)}</b>"]
    if n:
        icono = "🟢" if d["pnl"] > 0 else ("🔴" if d["pnl"] < 0 else "⚪")
        L.append(f"{icono} Resultado: <b>{_usd(d['pnl'])}</b> neto · {n} trades · {gan} ganadores "
                 f"({100 * gan / n:.0f}%) · comisiones ${d.get('comisiones', 0):,.2f}")
    else:
        L.append("Sin operaciones cerradas hoy.")
    for c in d.get("cuentas", []):
        if c.get("error") and ((c.get("saldo") or {}).get("valor") is None or (c.get("saldo") or {}).get("valor") > 0):  # etrade v2.1
            L.append(f"\n⚠️ Cuenta ••{esc(c.get('cuenta', ''))}: E*TRADE no respondió sus movimientos; puede faltar algún trade.")
        if not c.get("trades") and not c.get("abiertas"):
            continue
        L.append(f"\n<b>Cuenta ••{esc(c.get('cuenta', ''))}</b> · {_usd(c.get('pnl', 0))}")
        for t in c.get("trades", []):
            h = parse_ts(t.get("desde"))
            dur = t.get("segundos") or 0
            dur_txt = f"{dur // 60}m{dur % 60:02d}s" if dur >= 60 else f"{dur}s"
            px = (f"{t['entrada']:.2f}→{t['salida']:.2f}" if t.get("entrada") is not None and t.get("salida") is not None else "")
            pct = f" ({t['pct']:+.1f}%)" if t.get("pct") is not None else ""
            L.append(f"{h.strftime('%H:%M') if h else '--:--'} {esc(t.get('contrato', ''))} ×{t.get('cantidad', 0):g} · "
                     f"{px} · {dur_txt} · <b>{_usd(t.get('pnl', 0))}</b>{pct}")
        for a in c.get("abiertas", []):
            L.append(f"⚠️ Abierta: {esc(a.get('contrato', ''))} ×{a.get('cantidad', 0):g}")
    saldos = [c for c in d.get("cuentas", []) if (c.get("saldo") or {}).get("valor")]
    if saldos:
        L.append("\n" + " · ".join(f"••{esc(c['cuenta'])}: valor ${c['saldo']['valor']:,.2f}"
                                    + (f" (efectivo ${c['saldo']['efectivo']:,.2f})" if c['saldo'].get('efectivo') is not None else "")
                                    for c in saldos))
    return "\n".join(L)


# etrade v3 — /etrade semana: la semana completa con la cuenta real de E*TRADE (solo lectura, nunca opera)
DIAS_ES = ("Lun", "Mar", "Mié", "Jue", "Vie")


def etrade_dia_json(dia):
    req = urllib.request.Request(ETRADE_URL + "/resumen?" + urllib.parse.urlencode({"fecha": dia}))
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read().decode())


def etrade_semana_texto(lunes, hoy=None, dia_json=etrade_dia_json):
    """lunes: date del lunes de la semana. Junta los cierres diarios (solo días hábiles ya ocurridos)."""
    hoy = hoy or ahora_et().strftime("%Y-%m-%d")
    dias = [d for d in ((lunes + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(5)) if d <= hoy]
    if not dias:
        return f"📅 La semana del {esc(lunes.strftime('%Y-%m-%d'))} todavía no empieza."
    filas, trades, avisos, saldos = [], [], [], []
    tot = {"pnl": 0.0, "n": 0, "gan": 0, "com": 0.0}
    for i, d in enumerate(dias):
        etiqueta = f"{DIAS_ES[i]} {d[8:]}/{d[5:7]}"
        try:
            r = dia_json(d)
        except Exception as ex:  # noqa: BLE001 — se informa el día que faltó y se sigue con los demás
            filas.append(f"{etiqueta}: ⚠️ sin respuesta"); avisos.append(f"{etiqueta}: E*TRADE no respondió ({type(ex).__name__})"); continue
        if not r.get("ok"):
            if r.get("sin_sesion"):
                return ("🔐 <b>E*TRADE · semana</b>\nNo hay sesión activa. Escribe /etrade para entrar y luego /etrade semana.")
            filas.append(f"{etiqueta}: ⚠️ {esc(str(r.get('error', 'sin datos')))}"); continue
        n, pnl = r.get("n", 0), float(r.get("pnl", 0) or 0)
        tot["pnl"] += pnl; tot["n"] += n; tot["gan"] += r.get("ganadores", 0); tot["com"] += float(r.get("comisiones", 0) or 0)
        filas.append(f"{etiqueta}: " + (f"<b>{_usd(pnl)}</b> · {n} trade{'s' if n != 1 else ''}" if n else "sin trades"))
        for c in r.get("cuentas", []):
            if c.get("error") and ((c.get("saldo") or {}).get("valor") is None or (c.get("saldo") or {}).get("valor") > 0):
                avisos.append(f"{etiqueta}: la cuenta ••{esc(c.get('cuenta', ''))} no devolvió todos sus movimientos")
            for tr in c.get("trades", []):
                trades.append(dict(tr, _dia=etiqueta))
            if (c.get("saldo") or {}).get("valor"):
                saldos.append(c)
    L = [f"<b>💼 E*TRADE · semana {esc(dias[0][8:])}/{esc(dias[0][5:7])} – {esc(dias[-1][8:])}/{esc(dias[-1][5:7])}</b>"]
    if tot["n"]:
        icono = "🟢" if tot["pnl"] > 0 else ("🔴" if tot["pnl"] < 0 else "⚪")
        L.append(f"{icono} Resultado: <b>{_usd(tot['pnl'])}</b> neto · {tot['n']} trades · {tot['gan']} ganadores "
                 f"({100 * tot['gan'] / tot['n']:.0f}%) · comisiones ${tot['com']:,.2f}")
    else:
        L.append("Sin operaciones cerradas en la semana.")
    L.append("\n" + "\n".join(filas))
    if trades:
        por = {}
        for tr in trades:
            tk = (str(tr.get("contrato", "")).split() or ["?"])[0]
            a = por.setdefault(tk, [0.0, 0]); a[0] += float(tr.get("pnl", 0) or 0); a[1] += 1
        L.append("\n<b>Por ticker:</b> " + " · ".join(f"{esc(tk)} {_usd(v[0])} ({v[1]})" for tk, v in sorted(por.items(), key=lambda kv: -kv[1][0])))
        mejor = max(trades, key=lambda x: float(x.get("pnl", 0) or 0)); peor = min(trades, key=lambda x: float(x.get("pnl", 0) or 0))
        L.append(f"🏆 Mejor: {esc(mejor.get('contrato', ''))} ({esc(mejor['_dia'])}) <b>{_usd(float(mejor.get('pnl', 0) or 0))}</b>")
        if peor is not mejor:
            L.append(f"💀 Peor: {esc(peor.get('contrato', ''))} ({esc(peor['_dia'])}) <b>{_usd(float(peor.get('pnl', 0) or 0))}</b>")
    if saldos:
        ult = {c.get("cuenta"): c for c in saldos}
        L.append("\nSaldo al cierre: " + " · ".join(f"••{esc(c['cuenta'])} ${c['saldo']['valor']:,.2f}" for c in ult.values()))
    if avisos:
        L.append("\n" + "\n".join("⚠️ " + a for a in avisos))
    return "\n".join(L)


# etrade v4 — /etrade mes: lo que va del mes, hoy incluido (solo lectura, nunca opera)
def _etrade_dias_del_mes(hoy):
    """Días hábiles (date) desde el 1 del mes hasta hoy, los dos incluidos."""
    dias = [hoy.replace(day=i) for i in range(1, hoy.day + 1)]
    return [d for d in dias if d.weekday() < 5]


def _unir_abiertas(pendientes, cuenta, abiertas):
    """Une las posiciones que pasan la noche. Cambia `pendientes`; devuelve los trades que se cerraron este día."""
    cerrados = []
    for a in abiertas:
        clave = (cuenta, a.get("contrato", ""))
        previo = pendientes.pop(clave, {"cantidad": 0.0, "pnl": 0.0, "comisiones": 0.0, "completo": True})
        x = {"contrato": clave[1],
             "cantidad": previo["cantidad"] + float(a.get("cantidad") or 0),
             "pnl": previo["pnl"] + float(a.get("monto") or 0),
             "comisiones": previo["comisiones"] + float(a.get("comisiones") or 0),
             "completo": previo["completo"] and a.get("monto") is not None}
        if abs(x["cantidad"]) < 1e-9 and x["completo"]:
            cerrados.append(x)
        else:
            pendientes[clave] = x
    return cerrados


def etrade_mes_texto(hoy=None, dia_json=etrade_dia_json):
    """hoy: date. Junta los cierres diarios del mes; un trade que pasa la noche cuenta el día en que se cierra."""
    hoy = hoy or ahora_et().date()
    filas, trades, avisos, pendientes, saldos, resultados = [], [], [], {}, {}, []
    for dia in _etrade_dias_del_mes(hoy):
        etiqueta = f"{DIAS_ES[dia.weekday()]} {dia:%d/%m}"
        try:
            r = dia_json(dia.isoformat())
        except Exception as ex:  # noqa: BLE001 — se informa el día que faltó y se sigue con los demás
            avisos.append(f"{etiqueta}: E*TRADE no respondió ({type(ex).__name__}); ese día no está sumado")
            continue
        if not r.get("ok"):
            if r.get("sin_sesion"):
                return "🔐 <b>E*TRADE · mes</b>\nNo hay sesión activa. Escribe /etrade para entrar y luego /etrade mes."
            avisos.append(f"{etiqueta}: {esc(str(r.get('error', 'sin datos')))}; ese día no está sumado")
            continue
        del_dia = []
        for c in r.get("cuentas", []):
            cuenta, valor = c.get("cuenta", ""), (c.get("saldo") or {}).get("valor")
            if c.get("error") and (valor is None or valor > 0):
                avisos.append(f"{etiqueta}: la cuenta ••{esc(cuenta)} no devolvió todos sus movimientos")
            if valor:
                saldos[cuenta] = valor
            del_dia += c.get("trades", []) + _unir_abiertas(pendientes, cuenta, c.get("abiertas", []))
        if del_dia:
            pnl = sum(float(t.get("pnl") or 0) for t in del_dia)
            resultados.append(pnl)
            filas.append(f"{etiqueta}: <b>{_usd(pnl)}</b> · {len(del_dia)} trade{'s' if len(del_dia) != 1 else ''}")
            trades += [dict(t, _dia=etiqueta) for t in del_dia]
        elif dia == hoy:
            filas.append(f"{etiqueta}: sin trades cerrados")
    L = [f"<b>💼 E*TRADE · mes 01/{hoy:%m} – {hoy:%d/%m} (hoy incluido)</b>"]
    if trades:
        L += _etrade_mes_totales(trades, resultados)
    else:
        L.append("Sin operaciones cerradas en el mes.")
    if filas:
        L.append("\n" + "\n".join(filas))
    if trades:
        L += _etrade_mes_detalle(trades)
    if saldos:
        L.append("\nSaldo ahora: " + " · ".join(f"••{esc(c)} ${v:,.2f}" for c, v in saldos.items()))
    avisos += [f"Sin cerrar dentro del mes: {esc(x['contrato'])} ×{x['cantidad']:g} (no está sumado)" for x in pendientes.values()]
    if avisos:
        L.append("\n" + "\n".join("⚠️ " + a for a in avisos))
    return "\n".join(L)


def _etrade_mes_totales(trades, resultados):
    pnl = sum(resultados)
    gan = sum(1 for t in trades if float(t.get("pnl") or 0) > 0)
    com = sum(float(t.get("comisiones") or 0) for t in trades)
    icono = "🟢" if pnl > 0 else ("🔴" if pnl < 0 else "⚪")
    return [f"{icono} Resultado: <b>{_usd(pnl)}</b> neto · {len(trades)} trades · {gan} ganadores "
            f"({100 * gan / len(trades):.0f}%) · comisiones ${com:,.2f}",
            f"Días: {sum(1 for x in resultados if x > 0)} en verde · {sum(1 for x in resultados if x < 0)} en rojo"]


def _etrade_mes_detalle(trades):
    por = {}
    for t in trades:
        tk = (str(t.get("contrato", "")).split() or ["?"])[0]
        suma, n = por.get(tk, (0.0, 0))
        por[tk] = (suma + float(t.get("pnl") or 0), n + 1)
    orden = sorted(trades, key=lambda t: float(t.get("pnl") or 0))
    L = ["\n<b>Por ticker:</b> " + " · ".join(f"{esc(tk)} {_usd(v)} ({n})" for tk, (v, n) in sorted(por.items(), key=lambda kv: -kv[1][0]))]
    mejor, peor = orden[-1], orden[0]
    L.append(f"🏆 Mejor: {esc(mejor.get('contrato', ''))} ({mejor['_dia']}) <b>{_usd(float(mejor.get('pnl') or 0))}</b>")
    if peor is not mejor:
        L.append(f"💀 Peor: {esc(peor.get('contrato', ''))} ({peor['_dia']}) <b>{_usd(float(peor.get('pnl') or 0))}</b>")
    return L


class Vigia:
    def __init__(self, cfg, trabajador=True):
        self.cfg = cfg
        self.trab = Trabajador(cfg) if trabajador else None
        self.f = Fuentes(cfg)
        self.L = Logger(cfg["bot"]["db"])
        self.tg = Telegram(cfg)
        self.scanner = Scanner(self.f, self.L)
        self.riesgo = FiltroRiesgo(cfg, self.L)
        self.contexto = Contexto(cfg, self.f)
        self.analista = Analista(cfg, self.L)
        self.redactor = Redactor()
        self.seguidor = Seguidor(cfg, self.f, self.L)
        self.corredor = Corredor(cfg, self.L, self.tg, self.silenciado)
        self.estado = None
        self.estado_ok_ts = None
        self.salud_alerta = False

    # --- lectura del motor
    def leer_estado(self):
        try:
            self.estado = self.f.estado()
            self.estado_ok_ts = time.time()
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            if msg != getattr(self, "_ult_error", None):
                log.warning("No pude leer el estado del motor: %s", msg)
                self._ult_error = msg
            return self.estado
        if getattr(self, "_ult_error", None):
            log.info("Motor leído de nuevo")
            self._ult_error = None
        return self.estado

    def silenciado(self):
        hasta = self.L.get("silencio_hasta")
        return bool(hasta and time.time() < float(hasta))

    # --- un ciclo
    def ciclo(self):
        self.leer_estado()
        self.chequear_salud()
        self.seguidor.actualizar()
        try:
            self.corredor.actualizar(self.seguidor.px)
        except Exception as e:  # noqa: BLE001
            log.exception("Corredor falló: %s", e)
        for tipo, g in self.scanner.eventos():
            try:
                if tipo == "SENAL":
                    self.procesar_senal(g)
                elif tipo == "PARCIAL" and self.cfg["avisos"]["parcial"]:
                    self.avisar("PARCIAL", g, self.redactor.parcial(g))
                elif tipo == "CIERRE" and self.cfg["avisos"]["cierre"]:
                    self.avisar("CIERRE", g, self.redactor.cierre(g) + self.corredor.nota_cierre(g["id"]))
            except Exception as e:  # noqa: BLE001
                log.exception("Error procesando %s #%s: %s", tipo, g.get("id"), e)
                self.L.decision(tipo=tipo, gatillo_id=g.get("id"), ticker=g.get("ticker"),
                                direccion=g.get("direccion"), etapa="error", aprobada=0, motivo=str(e)[:300])
        self.resumen_diario()
        self.cierre_etrade()  # etrade v2
        self.agenda_revision()
        for cmd in self.tg.comandos():
            self.tg.enviar(self.comando(cmd))

    def avisar(self, tipo, g, texto):
        did = self.L.decision(tipo=tipo, gatillo_id=g["id"], ticker=g["ticker"], direccion=g["direccion"],
                              etapa="redactor", aprobada=1, mensaje=texto)
        if self.solo_avisa_enviadas(g) and not self.silenciado() and self.tg.enviar(texto):
            self.L.marcar_enviado(did)

    def solo_avisa_enviadas(self, g):
        """Parciales y cierres solo de señales que sí te llegaron (salvo que pidas todas)."""
        if self.cfg["avisos"].get("seguimiento_de_todas"):
            return True
        r = self.L.con.execute("select 1 from decisiones where tipo='SENAL' and enviado=1 and gatillo_id=?",
                               (g["id"],)).fetchone()
        return bool(r)

    def time_machine(self, g):
        """🎲 Probabilidad (subyacente) de tocar parcial / final antes del stop. Nunca frena la señal."""
        if not (self.cfg.get("time_machine") or {}).get("activo", True):
            return None
        try:
            import probabilidad as pb
        except Exception as e:  # noqa: BLE001
            log.warning("Time Machine no disponible: %s", e)
            return None
        hora = fecha = None
        try:
            t = parse_ts(g.get("ts"))
            if t:
                hora, fecha = t.strftime("%H:%M"), t.strftime("%Y-%m-%d")
        except Exception:  # noqa: BLE001
            pass
        out = {}
        for nombre in ("parcial", "final"):
            if g.get("stop") is None or g.get(nombre) is None or g.get("entrada") is None:
                continue
            try:
                r = pb.calcular(g["ticker"], g["direccion"], g["entrada"], g["stop"], g[nombre],
                                hora=hora, fecha=fecha)
                out[nombre] = {k: r[k] for k in ("p_objetivo", "p_stop", "p_ninguno", "r_objetivo",
                                                 "r_promedio", "veredicto", "icono", "vela_usada",
                                                 "velas_atraso", "sesiones")}
            except Exception as e:  # noqa: BLE001
                out.setdefault("errores", []).append(f"{nombre}: {e}")
        if out.get("errores"):
            log.info("Time Machine #%s: %s", g.get("id"), "; ".join(out["errores"]))
        return out or None

    def procesar_senal(self, g):
        base = dict(tipo="SENAL", gatillo_id=g["id"], ticker=g["ticker"], direccion=g["direccion"],
                    conviccion_motor=g.get("conviccion"))
        riesgo = self.riesgo.evaluar(g)
        if not riesgo["aprobada"]:
            self.L.decision(**base, etapa="riesgo", aprobada=0, motivo="; ".join(riesgo["motivos"]), detalle=riesgo)
            log.info("RECHAZADA #%s %s %s: %s", g["id"], g["ticker"], g["direccion"], "; ".join(riesgo["motivos"]))
            return
        ctx = self.contexto.armar(g, self.estado)
        ctx["mercado"] = self.seguidor.mercado(g["ticker"], self.cfg["contexto"]["indices"])
        ctx["time_machine"] = self.time_machine(g)
        conv, notas = self.analista.reglas(g, ctx, riesgo)
        dia = ahora_et().strftime("%Y-%m-%d")
        detalle = {"riesgo": riesgo, "contexto": ctx, "notas": notas}
        # Pausa por desempeño del registro (se reactiva con [pausas] retesteo_call = false en config.toml)
        pz = self.cfg.get("pausas") or {}
        if pz.get("retesteo_call", True) and str(g.get("modo") or "").upper() == "RETESTEO" and g.get("direccion") == "CALL":
            self.L.decision(**base, etapa="pausa", aprobada=0, conviccion_final=conv,
                            motivo="RETESTEO CALL en pausa por su desempeño en el registro", detalle=detalle)
            log.info("PAUSA #%s %s RETESTEO CALL", g["id"], g["ticker"])
            return
        if CONV[conv] < CONV[self.cfg["analista"]["enviar_desde"]]:
            self.L.decision(**base, etapa="analista", aprobada=0, conviccion_final=conv,
                            motivo=f"convicción {conv} < {self.cfg['analista']['enviar_desde']}: " + "; ".join(notas),
                            detalle=detalle)
            return
        # Ráfaga: varios gatillos en la misma vela de 3 min son la misma apuesta de mercado
        mpv = int((self.cfg.get("riesgo") or {}).get("max_por_vela", 0) or 0)
        if mpv:
            vela = str(g.get("ts") or "")[:16]
            rf = self.__dict__.setdefault("_rafaga", {})
            if len(rf) > 500:
                rf.clear()
            if vela and rf.get(vela, 0) >= mpv:
                self.L.decision(**base, etapa="rafaga", aprobada=0, conviccion_final=conv,
                                motivo=f"ráfaga: ya salió {rf[vela]} señal en la vela {vela[11:16]}", detalle=detalle)
                log.info("RAFAGA #%s %s %s", g["id"], g["ticker"], g["direccion"])
                return
            if vela:
                rf[vela] = rf.get(vela, 0) + 1
        # La señal sale YA con la convicción de reglas; la IA no frena el envío.
        texto = self.redactor.senal(g, ctx, riesgo, conv, notas, None) + self.corredor.linea_senal(g)
        did = self.L.decision(**base, etapa="redactor", aprobada=1, conviccion_final=conv,
                              motivo="; ".join(notas) or "pasa filtros", detalle=detalle, mensaje=texto)
        enviado = False
        if self.silenciado():
            log.info("Silenciado: no envío #%s", g["id"])
        elif self.tg.enviar(texto):
            self.L.marcar_enviado(did); enviado = True
            try:
                self.corredor.alta(g)
            except Exception as e:  # noqa: BLE001
                log.warning("Corredor no pudo dar de alta #%s: %s", g["id"], e)
        log.info("SEÑAL #%s %s %s conv=%s", g["id"], g["ticker"], g["direccion"], conv)
        # IA después de la señal: segundo mensaje con su opinión (no cambia la señal ya enviada)
        if self.analista.ia_activa(dia) and CONV[conv] >= CONV[self.cfg["ia"].get("solo_desde", "MEDIA")]:
            r = None
            try:
                r = self.analista.con_ia(g, ctx, riesgo, conv, notas)
            except Exception as e:  # noqa: BLE001
                log.warning("IA después de la señal #%s: %s", g["id"], e)
            if r:
                conv_ia, motivo_ia, tokens, costo = r
                msg = (f"🤖 <b>IA · {esc(g['ticker'])} {g['direccion']}</b>: convicción <b>{conv_ia}</b>"
                       + (f" (reglas: {conv})" if conv_ia != conv else "")
                       + (f"\n{esc(str(motivo_ia))[:700]}" if motivo_ia else ""))
                did2 = None
                try:
                    did2 = self.L.decision(**dict(base, tipo="IA"), etapa="ia_post", aprobada=1, conviccion_final=conv_ia,
                                           motivo=str(motivo_ia or "")[:500], detalle={"conv_reglas": conv},
                                           mensaje=msg, tokens=tokens, costo=costo)
                except Exception as e:  # noqa: BLE001
                    log.warning("No pude registrar la IA de #%s: %s", g["id"], e)
                if enviado and self.tg.enviar(msg) and did2:
                    try:
                        self.L.marcar_enviado(did2)
                    except Exception:  # noqa: BLE001
                        pass

    # --- salud del motor
    def en_mercado(self, ahora=None):
        a = ahora or ahora_et()
        return a.weekday() < 5 and hm("09:31") <= minutos(a) < hm("16:00")

    def chequear_salud(self):
        if not self.en_mercado():
            return
        lim = self.cfg["salud"]["max_segundos_sin_publicar"]
        at = (self.estado or {}).get("at")
        edad = (time.time() - at / 1000) if at else None
        mal = edad is None or edad > lim
        if mal and not self.salud_alerta:
            msg = (f"🚨 <b>Motor sin publicar</b> hace {int(edad)} s" if edad else "🚨 <b>No puedo leer el motor</b>")
            msg += "\nRevisa: <code>docker compose ps</code> y <code>docker compose logs --tail 30 motor</code>"
            self.L.decision(tipo="SALUD", etapa="salud", aprobada=1, motivo=msg)
            self.tg.enviar(msg)
            self.salud_alerta = True
        elif not mal and self.salud_alerta:
            self.tg.enviar("✅ El motor volvió a publicar.")
            self.salud_alerta = False

    # --- resumen
    def resumen_diario(self):
        a = ahora_et()
        dia = a.strftime("%Y-%m-%d")
        if a.weekday() >= 5 or minutos(a) < hm(self.cfg["avisos"]["resumen_hora"]) or self.L.get("resumen_dia") == dia:
            return
        self.L.set("resumen_dia", dia)
        if self.cfg["avisos"]["resumen"]:
            txt = self.texto_hoy(dia, titulo="📊 Resumen del día")
            self.L.decision(tipo="RESUMEN", etapa="redactor", aprobada=1, mensaje=txt)
            self.tg.enviar(txt)

    # --- etrade v2: cierre del día con la cuenta real de E*TRADE (solo lectura)
    def cierre_etrade(self):
        c = self.cfg.get("etrade") or {}
        if not c.get("cierre", True):
            return
        a = ahora_et()
        dia = a.strftime("%Y-%m-%d")
        if a.weekday() >= 5 or minutos(a) < hm(c.get("hora_cierre", "16:10")) or self.L.get("etrade_cierre_dia") == dia:
            return
        self.L.set("etrade_cierre_dia", dia)
        self._cierre_etrade_hilo(dia, forzar=bool(c.get("sin_trades", True)))

    def _cierre_etrade_hilo(self, dia, forzar=True):
        def run():
            try:
                texto = etrade_resumen_texto(dia, sin_trades=forzar)
            except Exception as e:  # noqa: BLE001
                log.exception("Cierre E*TRADE falló: %s", e)
                texto = f"⚠️ Cierre E*TRADE falló: {esc(e)}"
            if texto:
                log.info("Cierre E*TRADE %s enviado", dia)
                self.tg.enviar(texto)
        threading.Thread(target=run, daemon=True).start()

    def _semana_etrade_hilo(self, lunes):  # etrade v3
        def run():
            try:
                texto = etrade_semana_texto(lunes)
            except Exception as e:  # noqa: BLE001
                log.exception("Semana E*TRADE falló: %s", e)
                texto = f"⚠️ Semana E*TRADE falló: {esc(e)}"
            log.info("Semana E*TRADE %s enviada", lunes)
            self.tg.enviar(texto)
        threading.Thread(target=run, daemon=True).start()

    def _mes_etrade_hilo(self):  # etrade v4
        def run():
            try:
                texto = etrade_mes_texto()
            except Exception as e:  # noqa: BLE001
                log.exception("Mes E*TRADE falló: %s", e)
                texto = f"⚠️ Mes E*TRADE falló: {esc(e)}"
            if self.tg.enviar(texto):
                log.info("Mes E*TRADE enviado")
        threading.Thread(target=run, daemon=True).start()

    def agenda_revision(self):
        rc = self.cfg.get("revision", {})
        a = ahora_et()
        dia = a.strftime("%Y-%m-%d")
        if rc.get("diaria", True) and a.weekday() < 5 and minutos(a) >= hm(rc.get("hora_diaria", "16:20")) \
                and self.L.get("revision_dia") != dia:
            self.L.set("revision_dia", dia)
            self.publicar_revision("REVISION", dia)
        ai = self.cfg.get("analista_ia", {})
        if self.trab and ai.get("plan", True) and a.weekday() < 5 and \
                hm(ai.get("hora_plan", "09:00")) <= minutos(a) < hm("09:30") and self.L.get("plan_dia") != dia:
            self.L.set("plan_dia", dia)
            self.trab.en_hilo(self.tg, "PLAN")
        sem = a.strftime("%G-W%V")
        if rc.get("semanal", True) and a.weekday() == rc.get("dia_semanal", 6) \
                and minutos(a) >= hm(rc.get("hora_semanal", "18:00")) and self.L.get("aprendizaje_sem") != sem:
            self.L.set("aprendizaje_sem", sem)
            self.publicar_revision("APRENDIZAJE")

    def publicar_revision(self, tipo, dia=None, dias=None, enviar=True):
        import revision as R
        try:
            texto, tok, costo = (R.revision_dia(self, dia) if tipo == "REVISION" else R.aprendizaje(self, dias))
        except Exception as e:  # noqa: BLE001
            log.exception("%s falló: %s", tipo, e)
            texto, tok, costo = f"⚠️ {tipo.lower()} falló: {esc(e)}", 0, 0.0
        self.L.decision(tipo=tipo, etapa="revision", aprobada=1, mensaje=texto, tokens=tok, costo=costo,
                        motivo=dia or f"{dias or self.cfg.get('revision', {}).get('dias_aprendizaje', 60)} días")
        if enviar:
            self.tg.enviar(texto)
        return texto

    def texto_hoy(self, dia, titulo="📅 Hoy"):
        with self.f.reg() as con:
            filas = con.execute("select ticker, direccion, modo, conviccion, estado, resultado, r_final, ts from gatillos "
                                "where ts like ? order by id", (dia + "%",)).fetchall()
        dec = self.L.con.execute("select tipo, aprobada, enviado, etapa, motivo from decisiones where tipo='SENAL' and ts like ?",
                                 (dia + "%",)).fetchall()
        cerr = [f for f in filas if f["estado"] == "CERRADO" and f["r_final"] is not None]
        rt = sum(f["r_final"] for f in cerr)
        gan = sum(1 for f in cerr if f["r_final"] > 0)
        env = sum(1 for d in dec if d["enviado"])
        rech = [d for d in dec if not d["aprobada"]]
        L = [f"<b>{titulo} {dia}</b>",
             f"Gatillos del motor: {len(filas)} · cerrados {len(cerr)} · ganadores {gan} · R total {rt:+.2f}",
             f"Señales enviadas: {env} · rechazadas: {len(rech)}"]
        motivos = {}
        for d in rech:
            for m in (d["motivo"] or "").split("; "):
                k = re.sub(r"[\d.:]+", "#", m)[:50]
                motivos[k] = motivos.get(k, 0) + 1
        if motivos:
            L.append("Rechazos: " + ", ".join(f"{k} ×{v}" for k, v in sorted(motivos.items(), key=lambda x: -x[1])[:4]))
        for f in filas[-12:]:
            r = f"{f['r_final']:+.2f}R" if f["r_final"] is not None else f["estado"]
            L.append(f"{f['ts'][11:16]} {f['ticker']} {f['direccion']} {f['modo'] or ''} → {f['resultado'] or ''} {r}")
        return "\n".join(esc(x) if not x.startswith("<b>") else x for x in L)

    # --- comandos de Telegram
    def comando(self, cmd):
        partes = cmd.split()
        c = partes[0].split("@")[0].lower()
        dia = ahora_et().strftime("%Y-%m-%d")
        if c in ("/hoy", "/resumen"):
            return self.texto_hoy(dia)
        if c == "/estado":
            return self.texto_estado()
        if c == "/datos":
            return self.texto_datos()
        if c == "/stats":
            return self.texto_stats()
        if c == "/analiza":
            if len(partes) < 2:
                return "Uso: /analiza NVDA  ·  o con pregunta: /analiza NVDA ¿por qué cayó en la tarde?"
            if not self.trab:
                return "No disponible aquí."
            self.trab.en_hilo(self.tg, "ANALIZA", partes[1], " ".join(partes[2:]))
            return f"⏳ Analizando {esc(partes[1].upper())}… (10–30 s)"
        if c == "/plan":
            self.trab.en_hilo(self.tg, "PLAN")
            return "⏳ Armando el plan… (20–40 s)"
        if c == "/revision":
            d = partes[1] if len(partes) > 1 and re.match(r"\d{4}-\d{2}-\d{2}$", partes[1]) else dia
            return self.publicar_revision("REVISION", d, enviar=False)
        if c == "/aprendizaje":
            n = int(partes[1]) if len(partes) > 1 and partes[1].isdigit() else None
            return self.publicar_revision("APRENDIZAJE", dias=n, enviar=False)
        if c == "/etrade" and len(partes) > 1 and partes[1].lower() == "semana":  # etrade v3
            ref = datetime.strptime(partes[2], "%Y-%m-%d").date() if len(partes) > 2 and re.match(r"\d{4}-\d{2}-\d{2}$", partes[2]) else ahora_et().date()
            self._semana_etrade_hilo(ref - timedelta(days=ref.weekday()))
            return "⏳ Consultando E*TRADE día por día… (30–90 s)"
        if c == "/etrade" and len(partes) > 1 and partes[1].lower() == "mes":  # etrade v4
            self._mes_etrade_hilo()
            return "⏳ Sumando el mes en E*TRADE día por día… (20–60 s)"
        if c == "/etrade" and len(partes) > 1 and partes[1].lower() == "hoy":  # etrade v2
            d = partes[2] if len(partes) > 2 and re.match(r"\d{4}-\d{2}-\d{2}$", partes[2]) else dia
            self._cierre_etrade_hilo(d, forzar=True)
            return "⏳ Consultando E*TRADE… (10–30 s)"
        if c == "/etrade":  # etrade v1
            return etrade_cmd(partes)
        if c == "/gex":  # interpreta v1
            return gex_cmd(partes)
        if c == "/corredor":
            return self.corredor.texto()
        if c == "/silencio":
            mins = int(partes[1]) if len(partes) > 1 and partes[1].isdigit() else 60
            self.L.set("silencio_hasta", time.time() + mins * 60)
            return f"🔕 Silencio por {mins} min. Usa /reanudar para volver."
        if c == "/reanudar":
            self.L.set("silencio_hasta", 0)
            return "🔔 Avisos reanudados."
        return ("Comandos: /analiza NVDA [pregunta] · /plan · /estado · /hoy · /stats · /datos · "
                "/revision [AAAA-MM-DD] · /aprendizaje [días] · "
                "/gex QQQ · /corredor · /silencio 30 · /reanudar · /etrade · /etrade hoy · /etrade semana · /etrade mes\n"
                "Solo envío señales. Nunca opero.")

    def texto_estado(self):
        e = self.leer_estado() or {}
        at = e.get("at")
        edad = f"{time.time() - at / 1000:.0f} s" if at else "?"
        activos = [f"{tk} {lado} {st.get('state')}" for tk, lados in (e.get("trades") or {}).items()
                   for lado, st in (lados or {}).items() if (st or {}).get("state") not in (None, "VIGILANDO")]
        return (f"<b>Estado</b>\nMotor publicó hace {edad} · modo {esc(e.get('modo', '?'))}\n"
                f"Tickers: {len(e.get('trades') or {})} · planes: {len(e.get('plans') or {})}\n"
                f"Activos ahora: {esc(', '.join(activos) or 'ninguno')}\n"
                f"Precios en vivo: {len(self.seguidor.px)} tickers ({getattr(self.f, 'fuente_precios', '?')}) · seguimiento: "
                f"{self.L.con.execute('select count(*) from seguimiento').fetchone()[0]} gatillos\n"
                f"Silencio: {'sí' if self.silenciado() else 'no'} · IA: {'sí' if self.analista.ia_activa(ahora_et().strftime('%Y-%m-%d')) else 'no'}")

    def texto_stats(self):
        dias = self.cfg["contexto"]["historial_dias"]
        desde = (ahora_et() - timedelta(days=dias)).isoformat()
        with self.f.reg() as con:
            g = con.execute("select modo, conviccion, count(*) n, sum(r_final>0) w, avg(r_final) r, sum(r_final) t "
                            "from gatillos where estado='CERRADO' and r_final is not null and ts>=? "
                            "group by modo, conviccion order by n desc", (desde,)).fetchall()
            p = con.execute("select ts_parcial is not null tp, count(*) n, avg(r_final) r from gatillos "
                            "where estado='CERRADO' and r_final is not null and ts>=? group by tp", (desde,)).fetchall()
        L = [f"<b>Últimos {dias} días</b> (modo·convicción: n · acierto · R medio · R total)"]
        for r in g:
            L.append(f"{r['modo']}·{r['conviccion']}: {r['n']} · {100 * (r['w'] or 0) / r['n']:.0f}% · {r['r']:+.2f} · {r['t']:+.2f}")
        for r in p:
            L.append(f"{'Tocó' if r['tp'] else 'No tocó'} la parcial: n={r['n']} · R medio {r['r']:+.2f}")
        env = self.L.con.execute("select count(*) from decisiones where tipo='SENAL' and enviado=1 and ts>=?", (desde,)).fetchone()[0]
        L.append(f"Señales enviadas por el bot: {env}")
        return "\n".join(esc(x) if not x.startswith("<b>") else x for x in L)

    def texto_datos(self):
        L = ["<b>Datos que leo</b>"]
        try:
            with self.f.reg() as con:
                for (t,) in con.execute("select name from sqlite_master where type='table'"):
                    n = con.execute(f'select count(*) from "{t}"').fetchone()[0]
                    L.append(f"registro.db · {t}: {n}")
        except Exception as e:  # noqa: BLE001
            L.append(f"registro.db: ERROR {e}")
        try:
            p = self.f.panel()
            kinds = {}
            for v in p.values():
                k = v.get("kind", "?") if isinstance(v, dict) else "?"
                kinds[k] = kinds.get(k, 0) + 1
            L.append("registro.json (panel): " + (", ".join(f"{k} {v}" for k, v in sorted(kinds.items())) or "vacío"))
        except Exception as e:  # noqa: BLE001
            L.append(f"registro.json: ERROR {e}")
        e = self.estado or {}
        L.append("motor en vivo: " + (", ".join(f"{k}" for k in e.keys()) or "sin leer"))
        n = self.L.con.execute("select count(*) from decisiones").fetchone()[0]
        L.append(f"bot.db · decisiones: {n}")
        return "\n".join(esc(x) if not x.startswith("<b>") else x for x in L)

    # --- bucle
    def correr(self):
        self.scanner.inicializar()
        puerto = self.cfg.get("analista_ia", {}).get("puerto_http", 8080)
        if self.trab and puerto:
            try:
                self.trab.servir(puerto)
            except OSError as e:
                log.warning("No pude abrir el puerto %s: %s", puerto, e)
        log.info("Vigía arrancó. Telegram %s. IA %s.", "listo" if self.tg.listo else "SIN CONFIGURAR",
                 "activa" if self.cfg.get("ia", {}).get("activo") else "apagada")
        if self.tg.listo and self.L.get("saludo") != "1":
            self.tg.enviar("👋 Vigía conectado. Te aviso CALL/PUT del motor. Nunca opero. /ayuda")
            self.L.set("saludo", "1")
        intervalo = self.cfg["bot"]["intervalo_seg"]
        while True:
            t0 = time.time()
            try:
                self.ciclo()
            except Exception as e:  # noqa: BLE001
                log.exception("Ciclo falló: %s", e)
            time.sleep(max(1, intervalo - (time.time() - t0)))


# ----------------------------------------------------------------- herramientas de línea de comandos
def probar(v):
    print("== registro.db ==")
    with v.f.reg() as con:
        for (t,) in con.execute("select name from sqlite_master where type='table'"):
            print(f"  {t}: {con.execute(f'select count(*) from {t}').fetchone()[0]} filas")
        g = con.execute("select * from gatillos order by id desc limit 1").fetchone()
    print("== motor en vivo ==")
    e = v.leer_estado()
    print("  llaves:", list((e or {}).keys()), "· publicó hace",
          f"{time.time() - e['at'] / 1000:.0f} s" if e and e.get("at") else "?")
    print("== panel (registro.json) ==")
    print(" ", v.texto_datos().split("\n")[-3])
    if g:
        g = dict(g)
        r = v.riesgo.evaluar(g, ahora=parse_ts(g["ts"]) + timedelta(minutes=3, seconds=20))
        ctx = v.contexto.armar(g, e)
        conv, notas = v.analista.reglas(g, ctx, r)
        print("== último gatillo como señal (ejemplo, NO se envía) ==")
        print("  filtro:", "APROBADA" if r["aprobada"] else "RECHAZADA " + "; ".join(r["motivos"]))
        print(re.sub(r"<[^>]+>", "", v.redactor.senal(g, ctx, r, conv, notas)))
    print("== Telegram ==", "listo" if v.tg.listo else "falta TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID")


def analizar(v):
    """Pasa el historial por el filtro (como si llegara a tiempo) y compara R."""
    with v.f.reg() as con:
        filas = [dict(r) for r in con.execute("select * from gatillos where estado='CERRADO' and r_final is not null order by id")]
    ok, no = [], []
    motivos = {}
    for g in filas:
        cfg_riesgo = dict(v.riesgo.c)
        r = FiltroRiesgo({"riesgo": {**cfg_riesgo, "cooldown_min": 0, "max_senales_dia": 999}}, v.L).evaluar(
            g, ahora=parse_ts(g["ts"]) + timedelta(minutes=3, seconds=20))
        (ok if r["aprobada"] else no).append(g["r_final"])
        for m in r["motivos"]:
            k = re.sub(r"[\d.]+", "#", m)
            motivos[k] = motivos.get(k, 0) + 1
    def lin(nombre, xs):
        if not xs:
            return f"{nombre:<12} n=0"
        return (f"{nombre:<12} n={len(xs):<3} acierto={100 * sum(x > 0 for x in xs) / len(xs):5.1f}%  "
                f"R medio={sum(xs) / len(xs):+.2f}  R total={sum(xs):+.2f}")
    print(f"Historial cerrado: {len(filas)} gatillos")
    print(lin("TODOS", ok + no)); print(lin("APROBADOS", ok)); print(lin("RECHAZADOS", no))
    print("Motivos de rechazo:")
    for k, n in sorted(motivos.items(), key=lambda x: -x[1]):
        print(f"  {n:>3}  {k}")


def vincular(v):
    tok = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not tok:
        print("Falta TELEGRAM_BOT_TOKEN en /opt/opciones/.env"); return
    print("Escríbele /start a tu bot en Telegram. Espero 60 s...")
    fin = time.time() + 60
    while time.time() < fin:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/getUpdates?timeout=10", timeout=20) as r:
            for u in json.loads(r.read().decode()).get("result", []):
                ch = (u.get("message") or {}).get("chat") or {}
                if ch.get("id"):
                    print(f"CHAT_ID={ch['id']}  ({ch.get('first_name') or ch.get('title') or ''})")
                    return
    print("No llegó ningún mensaje. Repite y escríbele /start al bot.")


def cargar_cfg(ruta):
    with open(ruta, "rb") as fh:
        return tomllib.load(fh)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(1)
    cfg = cargar_cfg(sys.argv[1])
    v = Vigia(cfg)
    op = sys.argv[2] if len(sys.argv) > 2 else ""
    if op == "--probar":
        probar(v)
    elif op == "--analizar":
        analizar(v)
    elif op in ("--revision", "--aprendizaje"):
        arg = sys.argv[3] if len(sys.argv) > 3 else None
        if op == "--revision":
            t = v.publicar_revision("REVISION", arg or ahora_et().strftime("%Y-%m-%d"), enviar=False)
        else:
            t = v.publicar_revision("APRENDIZAJE", dias=int(arg) if arg else None, enviar=False)
        print(re.sub(r"<[^>]+>", "", t))
    elif op in ("--analiza", "--plan"):
        t = v.trab.ejecutar("ANALIZA", sys.argv[3], " ".join(sys.argv[4:])) if op == "--analiza" else v.trab.ejecutar("PLAN")
        print(re.sub(r"<[^>]+>", "", t))
    elif op == "--vincular":
        vincular(v)
    else:
        v.correr()


if __name__ == "__main__":
    main()
