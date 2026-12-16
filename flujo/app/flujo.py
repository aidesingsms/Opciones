#!/usr/bin/env python3
"""flujo v1 — graba el flujo de órdenes (operaciones con lado) de Webull para el Narrador del panel.

Solo lee get_stock_tick del servicio datos (9:30–16:00 ET, lun–vie), agrega por minuto y nivel de precio,
detecta GRANDE / RAFAGA / ABSORCION / DESEQUILIBRIO y lo sirve por HTTP. No envía órdenes ni avisa por Telegram.
  GET /salud
  GET /api/flujo?tk=SPY&desde=ms     velas de 1 min con delta y volumen por nivel
  GET /api/eventos?tk=SPY&desde=ms   eventos
(también con el prefijo /oficina/flujo, por donde lo reenvía la oficina)
"""
import json
import os
import sqlite3
import threading
import time
import tomllib
import urllib.request
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

from agregador import Agregador

VERSION = "flujo v1"
ET = ZoneInfo("America/New_York")
PUERTO = int(os.environ.get("PUERTO", "8770"))
DATOS_URL = os.environ.get("DATOS_URL", "http://datos:8000/tool")
DB_RUTA = os.environ.get("FLUJO_DB", "/datos/flujo.db")
CONFIG_RUTA = os.environ.get("FLUJO_CONFIG", "/datos/config.toml")
PREFIJO = "/oficina/flujo"
ETF = {"SPY", "QQQ", "IWM", "DIA"}
DEFECTO = {"tickers": ["SPY", "QQQ", "IWM"], "intervalo_seg": 4, "dias_guardar": 10,
           "umbral_grande_usd": {"SPY": 1_000_000, "QQQ": 1_000_000, "IWM": 500_000}, "umbral_grande_otros": 250_000,
           "lados": {}}


def leer_config() -> dict:
    cfg = json.loads(json.dumps(DEFECTO))
    try:
        with open(CONFIG_RUTA, "rb") as f:
            cfg.update(tomllib.load(f))
    except FileNotFoundError:
        pass
    cfg["tickers"] = [t.upper() for t in cfg["tickers"] if str(t).isalnum() and len(t) <= 8]
    return cfg


CFG = leer_config()
AG = {tk: Agregador(tk, CFG["umbral_grande_usd"].get(tk, CFG["umbral_grande_otros"]), CFG.get("lados")) for tk in CFG["tickers"]}
ESTADO = {"ultimo_dato": {}, "error": None, "error_ts": None, "consultas": []}
LOCK = threading.Lock()
DESDE_SEGURO: dict[str, int] = {}   # por ticker: desde qué minuto lo grabado en memoria está completo
ARRANQUE_EN_HORARIO = None


def marcar_arranque(tk: str, ticks: list[dict], en_horario: bool) -> None:
    """Si el servicio arrancó con el mercado abierto, el primer minuto leído está incompleto: no se guarda encima."""
    if tk in DESDE_SEGURO:
        return
    if not en_horario or not ticks:
        DESDE_SEGURO[tk] = 0
        return
    viejo = min(int(x["time"]) for x in ticks)
    DESDE_SEGURO[tk] = viejo - viejo % 60000 + 60000


def en_horario(ahora: datetime) -> bool:
    a = ahora.astimezone(ET)
    hm = a.hour * 60 + a.minute
    return a.weekday() < 5 and 9 * 60 + 30 <= hm < 16 * 60


# ---------------------------------------------------------------- base propia
def crear_tablas(db) -> None:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS velas (tk TEXT, t INTEGER, compra REAL, venta REAL, neutro REAL, delta REAL,
            hueco INTEGER, niveles_json TEXT, PRIMARY KEY (tk, t));
        CREATE TABLE IF NOT EXISTS eventos (tk TEXT, t INTEGER, tipo TEXT, precio REAL, lado INTEGER, valor REAL,
            PRIMARY KEY (tk, t, tipo, precio));""")


def guardar(db, tk: str, velas: list[dict], eventos: list[dict]) -> None:
    with db:
        db.executemany("INSERT OR REPLACE INTO velas VALUES (?,?,?,?,?,?,?,?)",
                       [(tk, v["t"], v["compra"], v["venta"], v["neutro"], v["delta"], int(v["hueco"]),
                         json.dumps({str(p): cv for p, cv in v["niveles"].items()})) for v in velas])
        db.executemany("INSERT OR REPLACE INTO eventos VALUES (?,?,?,?,?,?)",
                       [(tk, e["t"], e["tipo"], e["precio"], e["lado"], e["valor"]) for e in eventos])


def leer_velas(db, tk: str, desde_ms: int) -> list[dict]:
    rows = db.execute("SELECT t, compra, venta, neutro, delta, hueco, niveles_json FROM velas WHERE tk=? AND t>=? ORDER BY t",
                      (tk, desde_ms)).fetchall()
    return [{"t": t, "compra": c, "venta": v, "neutro": n, "delta": d, "hueco": bool(h), "niveles": json.loads(nj)}
            for t, c, v, n, d, h, nj in rows]


def leer_eventos(db, tk: str, desde_ms: int) -> list[dict]:
    rows = db.execute("SELECT t, tipo, precio, lado, valor FROM eventos WHERE tk=? AND t>=? ORDER BY t, tipo", (tk, desde_ms)).fetchall()
    return [{"t": t, "tipo": ti, "precio": p, "lado": ld, "valor": v} for t, ti, p, ld, v in rows]


def borrar_viejo(db, dias: int) -> None:
    lim = int((time.time() - dias * 86400) * 1000)
    with db:
        db.execute("DELETE FROM velas WHERE t<?", (lim,))
        db.execute("DELETE FROM eventos WHERE t<?", (lim,))


def desde_defecto(db, tk: str) -> int:
    """9:30 ET de hoy; si hoy no hay nada, 9:30 ET del último día con datos."""
    ultimo = db.execute("SELECT MAX(t) FROM velas WHERE tk=?", (tk,)).fetchone()[0]
    hoy = datetime.now(ET)
    dia = hoy if not ultimo or datetime.fromtimestamp(ultimo / 1000, ET).date() == hoy.date() else datetime.fromtimestamp(ultimo / 1000, ET)
    return int(dia.replace(hour=9, minute=30, second=0, microsecond=0).timestamp() * 1000)


# ---------------------------------------------------------------- lectura de Webull
def consultar(tk: str) -> list[dict]:
    args = {"symbol": tk, "category": "US_ETF" if tk in ETF else "US_STOCK", "count": "1000", "trading_sessions": "RTH"}
    req = urllib.request.Request(DATOS_URL, data=json.dumps({"tool": "get_stock_tick", "args": args}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        d = json.loads(r.read())
    if not d.get("ok"):
        raise RuntimeError(f"{d.get('code')}: {str(d.get('message'))[:120]}")
    data = d.get("data") or {}
    return (data.get("result") or []) if isinstance(data, dict) else []


def una_vuelta(leer=consultar) -> None:
    for tk in CFG["tickers"]:
        try:
            ticks = leer(tk)
            marcar_arranque(tk, ticks, bool(ARRANQUE_EN_HORARIO))
            with LOCK:
                ESTADO["consultas"].append(time.time())
                if AG[tk].agregar(ticks):
                    ESTADO["ultimo_dato"][tk] = AG[tk].ultimo
        except Exception as e:  # noqa: BLE001 — se informa en /salud y se sigue con el próximo ticker
            with LOCK:
                ESTADO["error"], ESTADO["error_ts"] = f"{tk}: {type(e).__name__}: {str(e)[:150]}", int(time.time() * 1000)


def persistir(db) -> None:
    desde = int((time.time() - 3 * 3600) * 1000)
    for tk, ag in AG.items():
        seguro = max(desde, DESDE_SEGURO.get(tk, 0))
        with LOCK:
            v, e = ag.velas(seguro), ag.eventos(seguro)
        guardar(db, tk, v, e)


def ciclo() -> None:
    global ARRANQUE_EN_HORARIO
    ARRANQUE_EN_HORARIO = en_horario(datetime.now(ET))
    db = sqlite3.connect(DB_RUTA, timeout=30)
    db.execute("PRAGMA journal_mode=WAL")
    crear_tablas(db)
    ult_guardado, ult_limpieza = 0.0, ""
    while True:
        t0 = time.time()
        if en_horario(datetime.now(ET)):
            una_vuelta()
            if t0 - ult_guardado >= 15:
                persistir(db)
                ult_guardado = t0
        elif ult_guardado and t0 - ult_guardado < 120:
            persistir(db)   # guarda el último minuto al cerrar
        hoy = datetime.now(ET).strftime("%Y-%m-%d")
        if hoy != ult_limpieza:
            borrar_viejo(db, CFG["dias_guardar"])
            ult_limpieza = hoy
        time.sleep(max(0.5, CFG["intervalo_seg"] - (time.time() - t0)))


# ---------------------------------------------------------------- http
def ruta(db, p: str, q: dict) -> tuple[int, dict]:
    if p.startswith(PREFIJO):
        p = p[len(PREFIJO):] or "/"
    if p in ("/salud", "/api/salud"):
        with LOCK:
            hace = time.time() - 60
            ESTADO["consultas"] = [x for x in ESTADO["consultas"] if x >= hace]
            return 200, {"ok": True, "version": VERSION, "tickers": CFG["tickers"], "ultimo_dato": dict(ESTADO["ultimo_dato"]),
                         "error": ESTADO["error"], "error_ts": ESTADO["error_ts"], "consultas_min": len(ESTADO["consultas"]),
                         "en_horario": en_horario(datetime.now(ET))}
    if p not in ("/api/flujo", "/api/eventos"):
        return 404, {"error": "no existe"}
    tk = ((q.get("tk") or [""])[0] or "").upper()
    if tk not in CFG["tickers"]:
        return 404, {"error": "ticker no grabado"}
    try:
        desde = int((q.get("desde") or [""])[0])
    except ValueError:
        desde = desde_defecto(db, tk)
    if p == "/api/flujo":
        return 200, {"tk": tk, "velas": leer_velas(db, tk, desde)}
    return 200, {"tk": tk, "eventos": leer_eventos(db, tk, desde)}


class H(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        u = urlparse(self.path)
        db = sqlite3.connect(f"file:{DB_RUTA}?mode=ro", uri=True, timeout=10)
        try:
            codigo, d = ruta(db, u.path, parse_qs(u.query))
        except Exception as e:  # noqa: BLE001
            codigo, d = 500, {"error": type(e).__name__}
        finally:
            db.close()
        cuerpo = json.dumps(d, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *a):
        pass


def main() -> None:
    os.makedirs(os.path.dirname(DB_RUTA), exist_ok=True)
    db = sqlite3.connect(DB_RUTA)
    crear_tablas(db)
    db.close()
    threading.Thread(target=ciclo, daemon=True).start()
    print(f"{VERSION} en :{PUERTO} · {', '.join(CFG['tickers'])}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PUERTO), H).serve_forever()


if __name__ == "__main__":
    main()
