#!/usr/bin/env python3
"""Oficina de trading · servidor de solo lectura.

Junta en un JSON lo que ya existe en el VPS:
  - estado del motor   (app:3000/interno/estado, con REGISTRO_TOKEN_MOTOR)
  - bot.db             (decisiones de Vigía, IA, costo)
  - registro.db        (gatillos, transiciones, precios)
y sirve la página en /oficina. Nunca escribe en ninguna base ni coloca órdenes.
Única escritura: lab_respuestas.jsonl (tus aprobaciones del Lab, con PIN).
Caddy protege /oficina con el login del panel (forward_auth a /api/yo).
"""
import json
import os
import sqlite3
import threading
import time
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP = os.environ.get("APP_URL", "http://app:3000")
TOKEN = os.environ.get("REGISTRO_TOKEN_MOTOR", "")
BOT = os.environ.get("BOT_DB", "/fuentes/bot/bot.db")
REG = os.environ.get("REG_DB", "/fuentes/registro/registro.db")
PUERTO = int(os.environ.get("PUERTO", "8100"))
AQUI = os.path.dirname(os.path.abspath(__file__))

try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
except Exception:  # imagen sin tzdata
    ET = None

_cache = {"t": 0.0, "d": None}
BOTS_ARCHIVOS = {  # bots-app v1: lo único que sirve /oficina/bots/
    "index.html": "text/html; charset=utf-8", "datos.js": "application/javascript; charset=utf-8",
    "manifest.webmanifest": "application/manifest+json", "sw.js": "application/javascript; charset=utf-8",
    "icono-192.png": "image/png", "icono-512.png": "image/png",
}
CODIGO_ARCHIVOS = {  # codigo v1: lo único que sirve /oficina/codigo/ (el código se muestra como texto, no se ejecuta)
    "index.html": "text/html; charset=utf-8", "aidesing.html": "text/plain; charset=utf-8", "sombra.py": "text/plain; charset=utf-8",
    "bot_operaciones.csv": "text/csv; charset=utf-8", "kalshi_operaciones.csv": "text/csv; charset=utf-8",   # codigo v2
}
_bloqueo = {}
PIN_F = os.environ.get("LAB_PIN_FILE", os.path.join(AQUI, ".lab_pin"))
RESP_F = os.environ.get("LAB_RESP_FILE", os.path.join(AQUI, "lab_respuestas.jsonl"))


def pin_ok(pin):
    """PIN guardado como sal$hash (pbkdf2-sha256) en .lab_pin. Sin archivo, nadie puede aprobar."""
    import hashlib, hmac
    try:
        sal, h = open(PIN_F).read().strip().split("$")
        calc = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(sal), 200_000).hex()
        return bool(pin) and hmac.compare_digest(calc, h)
    except Exception:  # noqa: BLE001
        return False
_lock = threading.Lock()


def hoy_et():
    if ET:
        return datetime.now(ET).strftime("%Y-%m-%d")
    return (datetime.now(timezone.utc) - timedelta(hours=5)).strftime("%Y-%m-%d")


def q(db, sql, args=()):
    if not os.path.exists(db):
        raise FileNotFoundError(f"no encuentro {db}")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=3)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(sql, args)]
    finally:
        con.close()


def motor():
    req = urllib.request.Request(APP + "/interno/estado", headers={"authorization": "Bearer " + TOKEN})
    with urllib.request.urlopen(req, timeout=5) as r:
        cuerpo = r.read().decode().strip()
    return json.loads(cuerpo) if cuerpo else None


def recortar(v, n=12):
    if isinstance(v, list):
        v = v[-n:]
    elif isinstance(v, dict):
        v = dict(list(v.items())[-n:])
    else:
        return v
    txt = json.dumps(v, ensure_ascii=False, default=str)
    return v if len(txt) < 8000 else json.loads(txt[:0] or "[]")


def resumir(e):
    out = {}
    for tk, lados in (e.get("trades") or {}).items():
        if not isinstance(lados, dict):
            continue
        for lado, t in lados.items():
            if not isinstance(t, dict):
                continue
            p = t.get("plan") or {}
            s = t.get("scoreObj") or {}
            out.setdefault(tk, {})[lado] = {
                "estado": t.get("state"), "desde": t.get("since"), "modo": t.get("mode"),
                "ruta": t.get("path"), "conv": t.get("conv") or s.get("band"), "score": s.get("score"),
                "fill": t.get("fill"), "best": t.get("best"), "stopNow": t.get("stopNow"),
                "entrada": p.get("entry"), "stop": p.get("stop"), "parcial": p.get("partial"),
                "final": p.get("final"), "bloqueo": p.get("block") or p.get("lastWhy"),
                "regimen": t.get("regime"), "ref": p.get("ref"),
            }
    return out


def precios():
    filas = []
    for db, nombre in ((REG, "registro"), (BOT, "bot")):
        try:
            filas = q(db, "select p.ticker, p.precio, p.ts from precios p join "
                          "(select ticker, max(ts) m from precios group by ticker) x "
                          "on x.ticker = p.ticker and x.m = p.ts")
            if filas:
                for f in filas:
                    f["fuente"] = nombre
                return filas
        except Exception:  # noqa: BLE001
            continue
    return filas


def time_machine(detalle):
    """% del Time Machine que Vigía guardó en la decisión (detalle → contexto.time_machine), resumido."""
    if not detalle or "time_machine" not in str(detalle):
        return None
    try:
        tm = ((json.loads(detalle) or {}).get("contexto") or {}).get("time_machine") or {}
    except Exception:  # noqa: BLE001
        return None
    out = {}
    for k in ("parcial", "final"):
        x = tm.get(k)
        if isinstance(x, dict):
            out[k] = {c: x.get(c) for c in ("p_objetivo", "p_stop", "p_ninguno", "r_promedio", "veredicto", "icono")}
    if tm.get("errores"):
        out["errores"] = [str(e)[:120] for e in tm["errores"]][:2]
    return out or None


def armar():
    hoy = hoy_et()
    d = {"hoy": hoy, "ahora": time.time(), "errores": []}
    try:
        e = motor()
        if e:
            d["motor"] = {"at": e.get("at"), "modo": e.get("modo"), "trades": resumir(e),
                          "log": recortar(e.get("log")), "alertas": recortar(e.get("alerts"))}
        else:
            d["motor"] = None
            d["errores"].append("El motor todavía no publica estado")
    except Exception as ex:  # noqa: BLE001
        d["motor"] = None
        d["errores"].append(f"Motor: {ex}")
    try:
        base = ("select id, ts, tipo, gatillo_id, ticker, direccion, etapa, aprobada, "
                "conviccion_motor, conviccion_final, motivo, mensaje, enviado, tokens, costo{} "
                "from decisiones where ts like ? order by id desc limit 80")
        try:
            filas = q(BOT, base.format(", detalle"), (hoy + "%",))
        except sqlite3.OperationalError:  # bot.db sin columna detalle
            filas = q(BOT, base.format(""), (hoy + "%",))
        for f in filas:
            f["tm"] = time_machine(f.pop("detalle", None))
        d["decisiones"] = filas
        d["costo_hoy"] = q(BOT, "select coalesce(sum(costo),0) usd, coalesce(sum(tokens),0) tokens, "
                                "count(case when tokens > 0 then 1 end) llamadas "
                                "from decisiones where ts like ?", (hoy + "%",))[0]
        d["costo_mes"] = q(BOT, "select coalesce(sum(costo),0) usd, count(distinct substr(ts,1,10)) dias "
                                "from decisiones where ts like ?", (hoy[:7] + "%",))[0]
    except Exception as ex:  # noqa: BLE001
        d["errores"].append(f"Bot: {ex}")
    try:
        d["gatillos"] = q(REG, "select id, ts, ticker, direccion, modo, conviccion, regimen, entrada, stop, "
                               "parcial, final, estado, ts_parcial, resultado, r_final, mfe_r, mae_r "
                               "from gatillos order by id desc limit 40")
        d["transiciones"] = q(REG, "select ts, ticker, direccion, de, a, modo from transiciones "
                                   "order by ts desc limit 40")
    except Exception as ex:  # noqa: BLE001
        d["errores"].append(f"Registro: {ex}")
    d["precios"] = precios()
    return d


def datos():
    with _lock:
        if _cache["d"] is None or time.time() - _cache["t"] > 3:
            _cache["d"] = json.dumps(armar(), ensure_ascii=False, default=str).encode()
            _cache["t"] = time.time()
        return _cache["d"]


class H(BaseHTTPRequestHandler):
    def _enviar(self, codigo, cuerpo, tipo):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self):  # noqa: N802
        ruta = self.path.split("?")[0]
        if ruta == "/oficina/longshort" or ruta.startswith("/oficina/longshort/"):  # longshort v1
            return self._longshort()
        if ruta.startswith("/oficina/flujo/"):  # flujo-ruta v1
            return self._flujo()
        if ruta == "/oficina/radar" or ruta.startswith("/oficina/radar/"):  # radar v1
            return self._radar()
        if ruta == "/oficina/kronos" or ruta.startswith("/oficina/kronos/"):  # kronos-pagina v1
            return self._kronos()
        if ruta == "/oficina/investigador" or ruta.startswith("/oficina/investigador/"):  # investigador v1
            return self._investigador()
        if ruta == "/oficina/narrador-opciones" or ruta.startswith("/oficina/narrador-opciones/"):  # narrador-opciones-ruta v1
            return self._nopciones()
        if ruta == "/oficina/narrador" or ruta.startswith("/oficina/narrador/"):  # narrador-oficina v1
            return self._narrador()
        if ruta == "/oficina/noticias" or ruta.startswith("/oficina/noticias/"):  # noticias-agente v1
            return self._noticias()
        if ruta == "/oficina/contexto" or ruta.startswith("/oficina/contexto/"):  # contexto-pagina v1
            return self._contexto()
        if ruta == "/oficina/bots" or ruta.startswith("/oficina/bots/"):  # bots-app v1
            return self._bots(ruta)
        if ruta == "/oficina/codigo" or ruta.startswith("/oficina/codigo/"):  # codigo v1
            return self._codigo(ruta)
        if ruta in ("/oficina/tarjeta", "/oficina/tarjeta/"):  # tarjeta v1: prototipo de tarjeta de gatillo (archivo fijo, solo lectura)
            with open(os.path.join(AQUI, "tarjeta", "index.html"), "rb") as f:
                return self._enviar(200, f.read(), "text/html; charset=utf-8")
        if ruta in ("/oficina/porque", "/oficina/porque/"):  # porque v1: maqueta "por qué este gatillo" (archivo fijo, solo lectura)
            with open(os.path.join(AQUI, "porque", "index.html"), "rb") as f:
                return self._enviar(200, f.read(), "text/html; charset=utf-8")
        if ruta in ("/oficina/rueda", "/oficina/rueda/"):  # rueda v1: rueda en papel (la escribe el servicio rueda, solo lectura)
            with open(os.path.join(AQUI, "rueda", "index.html"), "rb") as f:
                return self._enviar(200, f.read(), "text/html; charset=utf-8")
        if ruta == "/oficina/nav.js":  # nav-js v1
            with open(os.path.join(AQUI, "nav.js"), "rb") as f:
                return self._enviar(200, f.read(), "application/javascript; charset=utf-8")
        if ruta in ("/oficina", "/oficina/", "/oficina/index.html"):
            with open(os.path.join(AQUI, "index.html"), "rb") as f:
                return self._enviar(200, f.read(), "text/html; charset=utf-8")
        if ruta == "/oficina/datos":
            try:
                return self._enviar(200, datos(), "application/json; charset=utf-8")
            except Exception as ex:  # noqa: BLE001
                return self._enviar(500, json.dumps({"error": str(ex)}).encode(), "application/json")
        if ruta == "/oficina/lab":
            f = os.environ.get("LAB_JSON", os.path.join(AQUI, "lab.json"))
            if not os.path.exists(f):
                return self._enviar(200, b'{"vacio":true}', "application/json; charset=utf-8")
            with open(f, "rb") as fh:
                return self._enviar(200, fh.read(), "application/json; charset=utf-8")
        if ruta == "/oficina/salud":
            return self._enviar(200, b'{"ok":true}', "application/json")
        return self._enviar(404, b"no", "text/plain")

    def do_POST(self):  # noqa: N802
        if self.path.split("?")[0] in ("/oficina/narrador/bot/api/parar", "/oficina/narrador/bot/api/reanudar",
                                       "/oficina/narrador/kalshi/api/parar", "/oficina/narrador/kalshi/api/reanudar"):  # panel-bot-oficina v1 · kalshi-panel v1
            return self._bot_post()
        # Única escritura de la oficina: deja tu aprobación/rechazo para que el lab la aplique.
        if self.path.split("?")[0] != "/oficina/lab/decidir":
            return self._enviar(404, b"no", "text/plain")
        org = self.headers.get("Origin")
        if org and org.split("://")[-1] != (self.headers.get("X-Forwarded-Host") or self.headers.get("Host")):
            return self._json(403, {"ok": False, "msg": "Origen no permitido"})
        ip = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()
        with _lock:
            b = _bloqueo.get(ip, [0, 0.0])
            if b[0] >= 5 and time.time() - b[1] < 600:
                return self._json(429, {"ok": False, "msg": "Demasiados PIN incorrectos. Espera 10 minutos."})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 2048:
                raise ValueError
            body = json.loads(self.rfile.read(n) or b"{}")
            dec_id, accion, pin = int(body["id"]), str(body["accion"]), str(body.get("pin", ""))
            nota = str(body.get("nota", ""))[:200]
            assert accion in ("APROBAR", "RECHAZAR")
        except Exception:  # noqa: BLE001
            return self._json(400, {"ok": False, "msg": "Solicitud inválida"})
        if not pin_ok(pin):
            with _lock:
                b = _bloqueo.get(ip, [0, 0.0])
                _bloqueo[ip] = [b[0] + 1 if time.time() - b[1] < 600 else 1, time.time()]
            return self._json(403, {"ok": False, "msg": "PIN incorrecto" if os.path.exists(PIN_F) else "No hay PIN configurado en la VPS"})
        with _lock:
            _bloqueo.pop(ip, None)
            linea = json.dumps({"id": dec_id, "accion": accion, "nota": nota, "ip": ip,
                                "ts": datetime.now(ET).isoformat(timespec="seconds") if ET else time.time()}, ensure_ascii=False)
            with open(RESP_F, "a") as f:
                f.write(linea + "\n")
        return self._json(200, {"ok": True, "msg": "Recibido. El lab lo aplica en menos de 30 s."})

    def _noticias(self):
        """Pasa la página y la API del agente de noticias (servicio 'noticias', solo lectura)."""
        if self.path.split("?")[0] == "/oficina/noticias":
            self.send_response(302)
            self.send_header("Location", "/oficina/noticias/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        url = os.environ.get("NOTICIAS_URL", "http://noticias:8200") + self.path
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                return self._enviar(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            return self._enviar(e.code, e.read(), "application/json")
        except Exception as ex:  # noqa: BLE001
            return self._enviar(502, json.dumps({"error": f"Agente de noticias sin respuesta: {ex}"}).encode(),
                                "application/json")

    # investigador v1
    def _investigador(self):
        """Pasa la página y la API del investigador SEC (servicio 'investigador', solo lectura)."""
        if self.path.split("?")[0] == "/oficina/investigador":
            self.send_response(302)
            self.send_header("Location", "/oficina/investigador/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        url = os.environ.get("INVESTIGADOR_URL", "http://investigador:8300") + self.path
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                return self._enviar(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            return self._enviar(e.code, e.read(), "application/json")
        except Exception as ex:  # noqa: BLE001
            return self._enviar(502, json.dumps({"error": f"Investigador SEC sin respuesta: {ex}"}).encode(),
                                "application/json")

    def _kronos(self):
        """Pasa la página y la API de simulación Kronos (servicio 'kronos', solo lectura). kronos-pagina v1"""
        if self.path.split("?")[0] == "/oficina/kronos":
            self.send_response(302)
            self.send_header("Location", "/oficina/kronos/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        url = os.environ.get("KRONOS_URL", "http://kronos:8400") + self.path
        try:
            with urllib.request.urlopen(url, timeout=180) as r:
                return self._enviar(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            return self._enviar(e.code, e.read(), "application/json")
        except Exception as ex:  # noqa: BLE001
            return self._enviar(502, json.dumps({"error": f"Servicio Kronos sin respuesta: {ex}"}).encode(),
                                "application/json")

    def _contexto(self):
        """Pasa la página y la API de contexto (VIX + calendario; servicio 'contexto', solo lectura). contexto-pagina v1"""
        if self.path.split("?")[0] == "/oficina/contexto":
            self.send_response(302)
            self.send_header("Location", "/oficina/contexto/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        url = os.environ.get("CONTEXTO_URL", "http://contexto:8300") + self.path
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                return self._enviar(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            return self._enviar(e.code, e.read(), "application/json")
        except Exception as ex:  # noqa: BLE001
            return self._enviar(502, json.dumps({"error": f"Servicio contexto sin respuesta: {ex}"}).encode(),
                                "application/json")

    def _bot_post(self):
        """Parar / reanudar el bot de Polymarket (VPS nuevo). panel-bot-oficina v1"""
        org = self.headers.get("Origin")
        if org and org.split("://")[-1] != (self.headers.get("X-Forwarded-Host") or self.headers.get("Host")):
            return self._json(403, {"ok": False, "msg": "Origen no permitido"})
        ruta = self.path.split("?")[0]
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(n, 2048)) or b"{}") if n else {}
        except Exception:  # noqa: BLE001
            body = {}
        if ruta.endswith("/reanudar"):
            ip = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()
            with _lock:
                b = _bloqueo.get(ip, [0, 0.0])
                if b[0] >= 5 and time.time() - b[1] < 600:
                    return self._json(429, {"ok": False, "msg": "Demasiados PIN incorrectos. Espera 10 minutos."})
            if not pin_ok(str(body.get("pin", ""))):
                with _lock:
                    b = _bloqueo.get(ip, [0, 0.0])
                    _bloqueo[ip] = [b[0] + 1 if time.time() - b[1] < 600 else 1, time.time()]
                return self._json(403, {"ok": False, "msg": "PIN incorrecto" if os.path.exists(PIN_F) else "No hay PIN configurado en la VPS"})
            with _lock:
                _bloqueo.pop(ip, None)
        url = os.environ.get("NARRADOR_URL", "http://2.25.89.216:8500") + ruta
        try:
            req = urllib.request.Request(url, data=b"{}", method="POST", headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=8) as r:
                return self._enviar(r.status, r.read(), "application/json")
        except Exception as ex:  # noqa: BLE001
            return self._json(502, {"ok": False, "msg": f"El VPS del bot no respondió: {ex}"})

    def _longshort(self):
        """Pasa la página y la API de Long Short BTC (servicio 'longshort', solo lectura). longshort v1"""
        if self.path.split("?")[0] == "/oficina/longshort":
            self.send_response(302)
            self.send_header("Location", "/oficina/longshort/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        url = os.environ.get("LONGSHORT_URL", "http://longshort:8750") + self.path
        try:
            with urllib.request.urlopen(url, timeout=15) as r:
                return self._enviar(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            return self._enviar(e.code, e.read(), "application/json")
        except Exception as ex:  # noqa: BLE001
            return self._enviar(502, json.dumps({"error": f"Long Short BTC sin respuesta: {ex}"}).encode(),
                                "application/json")

    def _flujo(self):
        """Pasa la API del servicio flujo (operaciones con lado de Webull, solo lectura). flujo-ruta v1"""
        url = os.environ.get("FLUJO_URL", "http://flujo:8770") + self.path
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                return self._enviar(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            return self._enviar(e.code, e.read(), "application/json")
        except Exception:  # noqa: BLE001
            return self._enviar(502, json.dumps({"error": "flujo sin respuesta"}).encode(), "application/json")

    def _radar(self):
        """Pasa la página y la API del Radar de rupturas de 3 min (servicio 'radar', solo lectura). radar v1"""
        if self.path.split("?")[0] == "/oficina/radar":
            self.send_response(302)
            self.send_header("Location", "/oficina/radar/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        url = os.environ.get("RADAR_URL", "http://radar:8760") + self.path
        try:
            with urllib.request.urlopen(url, timeout=15) as r:
                return self._enviar(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            return self._enviar(e.code, e.read(), "application/json")
        except Exception as ex:  # noqa: BLE001
            return self._enviar(502, json.dumps({"error": f"Radar sin respuesta: {ex}"}).encode(), "application/json")

    def _nopciones(self):
        """Pasa la página y la API de Narrador Opciones (servicio 'narrador-opciones', solo lectura). narrador-opciones-ruta v1"""
        if self.path.split("?")[0] == "/oficina/narrador-opciones":
            self.send_response(302)
            self.send_header("Location", "/oficina/narrador-opciones/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        url = os.environ.get("NOPC_URL", "http://narrador-opciones:8650") + self.path
        try:
            with urllib.request.urlopen(url, timeout=15) as r:
                return self._enviar(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            return self._enviar(e.code, e.read(), "application/json")
        except Exception as ex:  # noqa: BLE001
            return self._enviar(502, json.dumps({"error": f"Narrador Opciones sin respuesta: {ex}"}).encode(),
                                "application/json")

    def _narrador(self):
        """Pasa la página y la API de Narrador (VPS nuevo, modo sombra, solo lectura). narrador-oficina v1"""
        if self.path.split("?")[0] == "/oficina/narrador":
            self.send_response(302)
            self.send_header("Location", "/oficina/narrador/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        url = os.environ.get("NARRADOR_URL", "http://2.25.89.216:8500") + self.path
        try:
            with urllib.request.urlopen(url, timeout=8) as r:
                return self._enviar(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            return self._enviar(e.code, e.read(), "application/json")
        except Exception as ex:  # noqa: BLE001
            return self._enviar(502, json.dumps({"error": f"Narrador sin respuesta: {ex}"}).encode(),
                                "application/json")

    def _bots(self, ruta):
        """App Bots BTC (solo lectura): archivos de oficina/bots/ de una lista fija, leídos en cada petición. bots-app v1"""
        if ruta == "/oficina/bots":
            self.send_response(302)
            self.send_header("Location", "/oficina/bots/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        nombre = ruta[len("/oficina/bots/"):] or "index.html"
        tipo = BOTS_ARCHIVOS.get(nombre)
        if tipo is None:
            return self._enviar(404, b'{"error":"no existe"}', "application/json")
        with open(os.path.join(AQUI, "bots", nombre), "rb") as f:
            cuerpo = f.read()
        if nombre != "sw.js":
            return self._enviar(200, cuerpo, tipo)
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Service-Worker-Allowed", "/oficina/bots/")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def _codigo(self, ruta):
        """Código de Aidesing Bitcoin Predictions (solo lectura): lista fija de oficina/codigo/. codigo v1"""
        if ruta == "/oficina/codigo":
            self.send_response(302)
            self.send_header("Location", "/oficina/codigo/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        nombre = ruta[len("/oficina/codigo/"):] or "index.html"
        tipo = CODIGO_ARCHIVOS.get(nombre)
        if tipo is None:
            return self._enviar(404, b'{"error":"no existe"}', "application/json")
        with open(os.path.join(AQUI, "codigo", nombre), "rb") as f:
            return self._enviar(200, f.read(), tipo)

    def _json(self, codigo, d):
        return self._enviar(codigo, json.dumps(d, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def log_message(self, *a):  # silencio: solo errores
        pass


if __name__ == "__main__":
    print(f"Oficina lista en :{PUERTO} · bot={BOT} · registro={REG}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PUERTO), H).serve_forever()
