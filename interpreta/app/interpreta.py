#!/usr/bin/env python3
"""interpreta v1 — lectura GEX a pedido (/gex TICKER en Vigía).

Vigía recibe /gex y hace POST /pedido aquí. Este servicio:
  1) lee cadena (/api/patas, /api/gex, /api/cinta) y contexto (/api/contexto),
  2) envía el mensaje 1 (niveles y gatillos por código) a Telegram,
  3) pide la interpretación a Claude y la envía como mensaje 2.
Solo LEE y avisa. Nunca opera. Solo usa sendMessage (Vigía es el único que lee Telegram).

API (puerto 8302, red interna):
  GET  /salud
  GET  /api/analisis?ticker=QQQ&ia=0|1   (devuelve el texto, no envía nada)
  POST /pedido {"ticker": "QQQ"}         (responde 202 y envía a Telegram)
"""
import html
import json
import os
import re
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import niveles as N  # noqa: E402
import texto as T  # noqa: E402

VERSION = "interpreta v1"
ET = ZoneInfo("America/New_York")
CONFIG = os.environ.get("INTERPRETA_CONFIG", "/config/config.toml")
DATOS = os.environ.get("INTERPRETA_DATOS", "/datos")
TG_URL = os.environ.get("TELEGRAM_URL", "https://api.telegram.org")
IA_URL = os.environ.get("ANTHROPIC_URL", "https://api.anthropic.com/v1/messages")
TICKER_RE = re.compile(r"^[A-Z.]{1,8}$")

DEFAULT = {"puerto": 8302, "cadena_url": "http://cadena:8300", "contexto_url": "http://contexto:8300",
           "datos_viejos_min": 10,
           "ia": {"activo": True, "modelo": "claude-sonnet-5-5", "tope_diario_usd": 1.0,
                  "usd_mtok_entrada": 2.0, "usd_mtok_salida": 10.0, "max_tokens": 8000}}
CANDADO_IA = threading.Lock()
CANDADO_GASTO = threading.Lock()
ESTADO = {"inicio": time.time(), "pedidos": 0, "ultimo": None, "errores": []}


def log(*a):
    print(datetime.now(ET).strftime("%H:%M:%S"), *a, flush=True)


def error(msg):
    log("ERROR", msg)
    ESTADO["errores"] = (ESTADO["errores"] + [f"{datetime.now(ET):%H:%M:%S} {msg}"])[-10:]


def cargar_cfg():
    cfg = json.loads(json.dumps(DEFAULT))
    if os.path.exists(CONFIG):
        with open(CONFIG, "rb") as f:
            extra = tomllib.load(f)
        ia = extra.pop("ia", {})
        cfg.update(extra)
        cfg["ia"].update(ia)
    return cfg


class SinRespuesta(Exception):
    pass


def get_json(url, timeout=10):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode())
        except Exception:  # noqa: BLE001
            return {"ok": False, "error": f"HTTP {e.code}"}
    except Exception as e:  # noqa: BLE001
        raise SinRespuesta(f"{url.split('/')[2]}: {type(e).__name__}") from e


# ---------------------------------------------------------------- Telegram (solo sendMessage)
def partir(texto, limite=3900):
    """Parte por líneas, nunca dentro de una etiqueta (las etiquetas no cruzan líneas, salvo <pre>)."""
    partes, cur = [], ""
    for linea in texto.split("\n"):
        while len(linea) > limite:
            partes.append(cur) if cur else None
            cur = ""
            partes.append(linea[:limite]); linea = linea[limite:]
        if len(cur) + len(linea) + 1 > limite and cur:
            partes.append(cur); cur = ""
        cur = f"{cur}\n{linea}" if cur else linea
    if cur:
        partes.append(cur)
    return partes


def _post_tg(token, datos):
    body = urllib.parse.urlencode(datos).encode()
    with urllib.request.urlopen(urllib.request.Request(f"{TG_URL}/bot{token}/sendMessage", data=body),
                                timeout=15) as r:
        return json.loads(r.read().decode()).get("ok", False)


def enviar(texto):
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat:
        log("[sin Telegram]", texto.replace("\n", " | ")[:300])
        return False
    ok = True
    for p in partir(texto):
        try:
            ok = _post_tg(token, {"chat_id": chat, "text": p, "parse_mode": "HTML",
                                  "disable_web_page_preview": "true"}) and ok
        except urllib.error.HTTPError as e:
            error(f"Telegram HTTP {e.code}; reintento en texto plano")
            plano = html.unescape(re.sub(r"<[^>]+>", "", p))
            try:
                ok = _post_tg(token, {"chat_id": chat, "text": plano[:4000]}) and ok
            except Exception as e2:  # noqa: BLE001
                error(f"Telegram: {type(e2).__name__}"); ok = False
        except Exception as e:  # noqa: BLE001
            error(f"Telegram: {type(e).__name__}"); ok = False
    return ok


# ---------------------------------------------------------------- gasto de IA (tope diario)
def _ruta_gasto():
    return os.path.join(DATOS, "gasto.json")


def gasto_hoy():
    try:
        with open(_ruta_gasto()) as f:
            return float(json.load(f).get(datetime.now(ET).strftime("%Y-%m-%d"), 0.0))
    except (OSError, ValueError):
        return 0.0


def sumar_gasto(usd):
    with CANDADO_GASTO:
        dia = datetime.now(ET).strftime("%Y-%m-%d")
        try:
            with open(_ruta_gasto()) as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        d = {k: v for k, v in d.items() if k >= dia[:8]}  # guarda solo este mes
        d[dia] = round(d.get(dia, 0.0) + usd, 4)
        os.makedirs(DATOS, exist_ok=True)
        with open(_ruta_gasto(), "w") as f:
            json.dump(d, f)


def llamar_ia(cfg, sistema, usuario):
    """Devuelve (texto, None) o (None, motivo)."""
    ia = cfg["ia"]
    if not ia.get("activo"):
        return None, "IA apagada en config.toml"
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None, "falta ANTHROPIC_API_KEY"
    if gasto_hoy() >= ia["tope_diario_usd"]:
        return None, f"tope diario de IA alcanzado (${ia['tope_diario_usd']:.2f})"
    body = json.dumps({"model": ia["modelo"], "max_tokens": max(int(ia.get("max_tokens", 8000)), 8000),
                       "system": [{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
                       "messages": [{"role": "user", "content": usuario}]}).encode()
    req = urllib.request.Request(IA_URL, data=body, headers={
        "x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
        "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            resp = json.loads(r.read().decode())
    except Exception as e:  # noqa: BLE001
        error(f"IA: {type(e).__name__}")
        return None, "la IA no respondió"
    u = resp.get("usage", {})
    tin = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
    sumar_gasto(tin / 1e6 * ia["usd_mtok_entrada"] + u.get("output_tokens", 0) / 1e6 * ia["usd_mtok_salida"])
    txt = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
    if not txt.strip():
        return None, f"la IA respondió vacío ({resp.get('stop_reason')})"
    return txt, None


# ---------------------------------------------------------------- análisis
def leer(cfg, tk):
    """Devuelve (niveles, contexto, aviso) o lanza N.SinDatos / SinRespuesta."""
    base = cfg["cadena_url"].rstrip("/")
    patas = get_json(f"{base}/api/patas?ticker={tk}")
    if not patas.get("ok"):
        try:
            disp = ", ".join(get_json(f"{base}/salud").get("tickers") or []) or "—"
        except SinRespuesta:
            disp = "—"
        raise N.SinDatos(f"sin datos de {tk} en cadena (lee: {disp}; se agregan en cadena/config.toml)")
    opc = {}
    for clave, ruta in (("gex", "/api/gex"), ("cinta", "/api/cinta")):
        try:
            j = get_json(f"{base}{ruta}?ticker={tk}")
            opc[clave] = j if j.get("ok") else None
        except SinRespuesta:
            opc[clave] = None
    try:
        ctx = get_json(cfg["contexto_url"].rstrip("/") + "/api/contexto")
    except SinRespuesta:
        ctx = None
    ahora = datetime.now(ET)
    n = N.calcular(patas, opc["gex"], opc["cinta"], ahora)
    aviso = None
    ts = patas.get("ts")
    if ts and (time.time() - ts) / 60 > cfg["datos_viejos_min"]:
        aviso = f"⚠️ Datos de cadena de hace {int((time.time() - ts) / 60)} min."
    return n, ctx, aviso


def analizar(cfg, tk, con_ia=True):
    n, ctx, aviso = leer(cfg, tk)
    b = T.mensaje_b(n, ctx, ia=con_ia) + (f"\n{aviso}" if aviso else "")
    a, motivo = None, None
    if con_ia:
        with CANDADO_IA:
            txt, motivo = llamar_ia(cfg, *T.prompt_a(n, ctx))
        if txt:
            a = f"🧠 <b>Claude · {T.esc(tk)}</b>\n" + T.limpiar_ia(txt)
    return n, b, a, motivo


def procesar_pedido(cfg, tk):
    ESTADO["pedidos"] += 1
    ESTADO["ultimo"] = f"{datetime.now(ET):%H:%M:%S} {tk}"
    try:
        n, ctx, aviso = leer(cfg, tk)
    except N.SinDatos as e:
        return enviar(f"⚠️ /gex: {T.esc(e)}")
    except SinRespuesta as e:
        error(str(e))
        return enviar(f"⚠️ /gex {T.esc(tk)}: cadena no responde ({T.esc(e)}).")
    except Exception as e:  # noqa: BLE001
        error(f"{tk}: {e!r}")
        return enviar(f"⚠️ /gex {T.esc(tk)} falló: {T.esc(type(e).__name__)}")
    ia_ok = bool(cfg["ia"].get("activo") and os.environ.get("ANTHROPIC_API_KEY")
                 and gasto_hoy() < cfg["ia"]["tope_diario_usd"])
    enviar(T.mensaje_b(n, ctx, ia=ia_ok) + (f"\n{aviso}" if aviso else ""))
    with CANDADO_IA:
        txt, motivo = llamar_ia(cfg, *T.prompt_a(n, ctx))
    if txt:
        return enviar(f"🧠 <b>Claude · {T.esc(tk)}</b>\n" + T.limpiar_ia(txt))
    return enviar(f"🧠 Sin interpretación de Claude: {T.esc(motivo)}. Usa los niveles de arriba.")


# ---------------------------------------------------------------- HTTP
def crear_servidor(cfg, puerto):
    class Api(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, obj):
            b = json.dumps(obj, ensure_ascii=False, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(u.query)
            if u.path == "/salud":
                return self._send(200, {"ok": True, "version": VERSION, "pedidos": ESTADO["pedidos"],
                                        "ultimo": ESTADO["ultimo"], "gasto_ia_hoy": round(gasto_hoy(), 4),
                                        "errores": ESTADO["errores"][-5:]})
            if u.path == "/api/analisis":
                tk = (q.get("ticker", [""])[0] or "").upper()
                if not TICKER_RE.match(tk):
                    return self._send(400, {"ok": False, "error": "ticker"})
                try:
                    n, b, a, motivo = analizar(cfg, tk, q.get("ia", ["0"])[0] == "1")
                except (N.SinDatos, SinRespuesta) as e:
                    return self._send(404, {"ok": False, "error": str(e)})
                return self._send(200, {"ok": True, "niveles": n, "mensaje_1": b, "mensaje_2": a,
                                        "ia_motivo": motivo})
            self._send(404, {"ok": False, "error": "ruta no encontrada"})

        def do_POST(self):
            if self.path != "/pedido":
                return self._send(404, {"ok": False})
            try:
                req = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            except ValueError:
                return self._send(400, {"ok": False, "error": "json"})
            tk = str(req.get("ticker") or "").upper().lstrip("$")
            if not TICKER_RE.match(tk):
                return self._send(400, {"ok": False, "error": "ticker"})
            threading.Thread(target=procesar_pedido, args=(cfg, tk), daemon=True).start()
            self._send(202, {"ok": True, "ticker": tk})

    return ThreadingHTTPServer(("0.0.0.0", puerto), Api)


def main():
    cfg = cargar_cfg()
    srv = crear_servidor(cfg, int(cfg["puerto"]))
    log(f"{VERSION} escuchando en :{cfg['puerto']} · IA {'activa' if cfg['ia']['activo'] else 'apagada'}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
