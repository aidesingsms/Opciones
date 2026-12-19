"""callput-btc v1 — rutas /btc/ del servidor de comunidad contra un Narrador falso.

Correr: cd /opt/opciones/comunidad && python3 -m unittest pruebas/test_btc_rutas.py
Sesión: por el dominio del panel (HOST_PANEL) el servidor ya considera que hay sesión; sin él, no hay.
"""
import importlib.util
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
PEDIDAS = []


class NarradorFalso(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):  # noqa: N802
        PEDIDAS.append(self.path)
        if self.path.startswith("/oficina/narrador/api/"):
            cuerpo, tipo = b'{"ok":true,"px":47000}', "application/json"
        elif self.path == "/oficina/narrador/":
            cuerpo = ('<html><head><title>X</title></head><body><a href="bot/" style="x">🤖 Panel del bot →</a>'
                      '<p>grafico</p></body></html>').encode()
            tipo = "text/html; charset=utf-8"
        else:
            cuerpo, tipo = b"no", "text/plain"
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.end_headers()
        self.wfile.write(cuerpo)


def arrancar(handler):
    s = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


class RutasBTC(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.narr = arrancar(NarradorFalso)
        os.environ["NARRADOR_BTC_URL"] = f"http://127.0.0.1:{cls.narr.server_address[1]}/oficina/narrador"
        os.environ.setdefault("DATOS", tempfile.mkdtemp())
        os.environ["COMUNIDAD_DB"] = os.path.join(tempfile.mkdtemp(), "c.db")
        sys.path.insert(0, str(APP))
        spec = importlib.util.spec_from_file_location("comunidad_rutas", APP / "servidor.py")
        cls.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.m)
        cls.srv = arrancar(cls.m.H)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        for s in (cls.srv, cls.narr):
            s.shutdown()
            s.server_close()

    def pedir(self, ruta, con_sesion):
        h = {"Host": self.m.HOST_PANEL} if con_sesion else {}
        req = urllib.request.Request(self.base + ruta, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")

    def test_sin_sesion_api_401(self):
        self.assertEqual(self.pedir("/btc/api/estado?activo=BTC", False)[0], 401)

    def test_estaticos_publicos(self):
        for f in ("sw.js", "manifest.webmanifest", "icono-192.png"):
            self.assertEqual(self.pedir("/btc/" + f, False)[0], 200, f)

    def test_pagina_sin_bot(self):
        codigo, cuerpo = self.pedir("/btc/", True)
        self.assertEqual(codigo, 200)
        self.assertIn("grafico", cuerpo)
        self.assertNotIn("bot/", cuerpo)
        self.assertIn("CallPut Academy · Bitcoin", cuerpo)

    def test_api_estado_y_velas(self):
        self.assertEqual(self.pedir("/btc/api/estado?activo=BTC", True), (200, '{"ok":true,"px":47000}'))
        self.assertEqual(self.pedir("/btc/api/velas?tf=60&activo=BTC", True)[0], 200)
        self.assertIn("/oficina/narrador/api/velas?tf=60&activo=BTC", PEDIDAS)

    def test_rutas_raras_404(self):
        antes = len(PEDIDAS)
        for p in ("/btc/bot/", "/btc/bot/api", "/btc/api/parar", "/btc/kalshi/api", "/btc/api/velas?tf=../x",
                  "/btc/servidor.py", "/btc/btc.py"):
            self.assertEqual(self.pedir(p, True)[0], 404, p)
        self.assertEqual(len(PEDIDAS), antes)   # nada se reenvió al Narrador


if __name__ == "__main__":
    unittest.main()
