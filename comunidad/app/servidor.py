#!/usr/bin/env python3
"""comunidad v1 — prototipo del Narrador Opciones para la comunidad, con la cuenta de Tradier de cada usuario.

Rutas (prefijo /comunidad):
  GET  /                    página para conectar la cuenta de Tradier
  GET  /narrador/           el Narrador Opciones, con datos de la cuenta Tradier del usuario
  GET  /narrador/tshim.js   conector: traduce lo que el Narrador pide a llamadas de Tradier
  GET  /narrador/api/modelo     modelo calibrado del Narrador (estadística propia)
  GET  /narrador/api/contexto   solo gatillos propios (sin GEX, flujo, VIX ni noticias de tus cuentas)
  GET  /narrador/api/grandes    vacío (la cinta de opciones es de tu cuenta: no se comparte)
  POST /tradier             puente de SOLO LECTURA a Tradier con el token que manda el navegador
  GET  /salud

El token de Tradier vive en el navegador del usuario; este servicio no lo guarda ni lo escribe en logs.
El puente solo permite GET a /v1/markets/* y /v1/user/profile: nunca envía órdenes.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "comunidad v1"
PUERTO = int(os.environ.get("PUERTO", "8700"))
PREFIJO = "/comunidad"
AQUI = os.path.dirname(os.path.abspath(__file__))
NARRADOR_HTML = os.environ.get("NARRADOR_HTML", "/fuentes/narrador/index.html")
NOPC_URL = os.environ.get("NOPC_URL", "http://narrador-opciones:8650")
TRADIER = {"produccion": "https://api.tradier.com", "sandbox": "https://sandbox.tradier.com"}
if os.environ.get("TRADIER_PRUEBA"):  # solo para pruebas con un Tradier simulado
    TRADIER = {k: os.environ["TRADIER_PRUEBA"] for k in TRADIER}
RUTA_OK = re.compile(r"^/v1/(markets/[a-z/]{2,40}|user/profile)$")
LIMITE_MIN = 110  # consultas por minuto por token (Tradier permite ~120)
_uso = {}
_lock = threading.Lock()


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def permitido(token):
    """Límite simple por token (ventana de 60 s) para no pasarnos del límite de Tradier."""
    ahora = time.time()
    clave = hash(token)
    with _lock:
        q = [t for t in _uso.get(clave, []) if ahora - t < 60]
        if len(q) >= LIMITE_MIN:
            _uso[clave] = q
            return False
        q.append(ahora)
        _uso[clave] = q
        if len(_uso) > 5000:
            _uso.clear()
    return True


def tradier(env, ruta, params, token):
    url = TRADIER[env] + ruta + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        cuerpo = e.read()[:300]
        return e.code, json.dumps({"error": f"Tradier {e.code}", "detalle": cuerpo.decode("utf-8", "replace")}).encode()


def nopc(ruta):
    with urllib.request.urlopen(NOPC_URL + ruta, timeout=10) as r:
        return json.loads(r.read())


def pagina_narrador():
    """El mismo index.html del Narrador Opciones, con el conector de Tradier en vez del de Webull."""
    with open(NARRADOR_HTML, encoding="utf-8") as f:
        t = f.read()
    t = t.replace('<script src="/shim.js"></script>', '<script src="tshim.js"></script>', 1)
    t = t.replace("<title>Narrador Opciones", "<title>Comunidad · Narrador Opciones", 1)
    for viejo, nuevo in (("cinta Webull (muestra)", "cinta Tradier (lado estimado)"), ("' · Webull'", "' · Tradier'"),
                         ("'Webull: ' + S.err", "'Tradier: ' + S.err")):
        t = t.replace(viejo, nuevo)
    return t.encode("utf-8")


class H(BaseHTTPRequestHandler):
    def _enviar(self, codigo, cuerpo, tipo):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, d, codigo=200):
        self._enviar(codigo, json.dumps(d, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _archivo(self, nombre, tipo):
        with open(os.path.join(AQUI, nombre), "rb") as f:
            return self._enviar(200, f.read(), tipo)

    def _ruta(self):
        u = urllib.parse.urlparse(self.path)
        p = u.path[len(PREFIJO):] if u.path.startswith(PREFIJO) else u.path
        return p or "/", u.query

    def do_GET(self):  # noqa: N802
        p, q = self._ruta()
        try:
            if p in ("/salud", "/api/salud"):
                return self._json({"ok": True, "version": VERSION})
            if p == "/narrador":
                self.send_response(302)
                self.send_header("Location", PREFIJO + "/narrador/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if p in ("/", "/index.html"):
                return self._archivo("conectar.html", "text/html; charset=utf-8")
            if p in ("/narrador/", "/narrador/index.html"):
                return self._enviar(200, pagina_narrador(), "text/html; charset=utf-8")
            if p == "/narrador/tshim.js":
                return self._archivo("tshim.js", "application/javascript; charset=utf-8")
            if p == "/narrador/api/modelo":
                return self._json(nopc("/api/modelo"))
            if p == "/narrador/api/contexto":
                tk = (urllib.parse.parse_qs(q).get("tk") or ["SPY"])[0].upper()
                if not tk.isalnum() or len(tk) > 8:
                    return self._json({"error": "ticker"}, 400)
                c = nopc("/api/contexto?tk=" + tk)
                # solo lo propio: gatillos del motor y sus estadísticas
                return self._json({"tk": tk, "ts": c.get("ts"), "gex": None, "gex2": None, "flujo": None, "vix": None,
                                   "gatillos": c.get("gatillos") or [], "estado_gatillos": c.get("estado_gatillos") or [],
                                   "stats_gatillos": c.get("stats_gatillos"), "noticias": [], "noticias_mercado": [],
                                   "eventos": [], "sentimiento": None, "cierres": {}})
            if p == "/narrador/api/grandes":
                return self._json([])
            return self._enviar(404, b"no", "text/plain")
        except Exception as e:  # noqa: BLE001
            log("GET", p, type(e).__name__, e)
            return self._json({"error": "error interno"}, 500)

    def do_POST(self):  # noqa: N802
        p, _ = self._ruta()
        if p != "/tradier":
            return self._enviar(404, b"no", "text/plain")
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 4096:
                return self._json({"error": "solicitud muy grande"}, 413)
            d = json.loads(self.rfile.read(n) or b"{}")
            token = (self.headers.get("X-Tradier-Token") or "").strip()
            env = d.get("env") if d.get("env") in TRADIER else "produccion"
            ruta, params = d.get("ruta") or "", d.get("params") or {}
            if not re.fullmatch(r"[A-Za-z0-9]{10,80}", token):
                return self._json({"error": "Falta el token de Tradier (conecta tu cuenta)"}, 401)
            if not RUTA_OK.fullmatch(ruta) or "order" in ruta:
                return self._json({"error": "ruta no permitida (solo lectura de mercado)"}, 403)
            if not isinstance(params, dict) or len(params) > 12:
                return self._json({"error": "parámetros inválidos"}, 400)
            params = {str(k)[:30]: str(v)[:400] for k, v in params.items()}
            if not permitido(token):
                return self._json({"error": "límite de consultas por minuto"}, 429)
            codigo, cuerpo = tradier(env, ruta, params, token)
            return self._enviar(codigo, cuerpo, "application/json; charset=utf-8")
        except Exception as e:  # noqa: BLE001
            log("POST /tradier", type(e).__name__)  # sin token ni cuerpo
            return self._json({"error": "Tradier sin respuesta"}, 502)

    def log_message(self, *a):
        pass


def main():
    log(f"{VERSION} en :{PUERTO}")
    ThreadingHTTPServer(("0.0.0.0", PUERTO), H).serve_forever()


if __name__ == "__main__":
    main()
