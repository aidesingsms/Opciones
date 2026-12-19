#!/opt/herramientas/navegador/bin/python
"""Prueba de la página de la app Bots BTC en un teléfono simulado.

Uso: PLAYWRIGHT_BROWSERS_PATH=/opt/herramientas/navegador/browsers /opt/herramientas/navegador/bin/python oficina/bots/captura.py
Sirve oficina/bots/ en /oficina/bots/ con un servidor local y simula las dos API
(Kalshi OK, Polymarket 401). Guarda oficina/bots/captura.png. Sale con 1 si algo falla.
"""
import json
import os
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright

AQUI = os.path.dirname(os.path.abspath(__file__))
TIPOS = {".html": "text/html", ".js": "application/javascript",
         ".webmanifest": "application/manifest+json", ".png": "image/png"}
AHORA = int(time.time() * 1000)
HOY = datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
KALSHI = {
    "ok": True, "parado": False,
    "estado": {"ts": AHORA - 4000, "parado": False, "en_juego": 0, "ultimo": "vigilando",
               "hoy": {"dia": HOY, "operaciones": 9, "ganadas": 8, "perdidas": 1, "acierto": 0.889, "pnl": 4.59}},
    "ops": [
        {"ts_et": HOY + " 10:13:00", "lado": "UP", "llenado": "22.0", "precio_prom": "0.88", "pnl": "2.47", "venta_q": "", "nota": ""},
        {"ts_et": HOY + " 11:00:00", "lado": "DOWN", "llenado": "22.0", "precio_prom": "0.88", "pnl": "-9.36", "venta_q": "22", "nota": ""},
    ],
}


class Falso(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _resp(self, codigo, cuerpo, tipo):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self):  # noqa: N802
        ruta = self.path.split("?")[0]
        if ruta == "/oficina/narrador/kalshi/api":
            return self._resp(200, json.dumps(KALSHI).encode(), "application/json")
        if ruta == "/oficina/narrador/bot/api":
            return self._resp(401, b'{"error":"no autorizado"}', "application/json")
        if not ruta.startswith("/oficina/bots/"):
            return self._resp(404, b"", "text/plain")
        nombre = os.path.basename(ruta) or "index.html"
        f = os.path.join(AQUI, nombre)
        if not os.path.isfile(f):
            return self._resp(404, b"", "text/plain")
        with open(f, "rb") as fh:
            return self._resp(200, fh.read(), TIPOS.get(os.path.splitext(f)[1], "text/plain"))


def revisar(pag):
    pag.wait_for_selector("#kalshi .pnl", timeout=5000)
    k = pag.text_content("#kalshi")
    p = pag.text_content("#polymarket")
    assert "+4.59" in k, "Kalshi no muestra +4.59: " + k
    assert "9 operaciones" in k, "Kalshi no muestra 9 operaciones: " + k
    assert "Sesión vencida" in p, "Polymarket no dice Sesión vencida: " + p
    assert pag.query_selector('#polymarket a[href="/oficina/"]'), "falta el enlace para entrar de nuevo"
    total = pag.text_content(".total")
    assert "solo Kalshi" in total, "el total no avisa que falta Polymarket: " + total
    assert pag.query_selector('link[rel="manifest"][crossorigin="use-credentials"]'), "falta el manifest con credenciales"


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Falso)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/oficina/bots/"
    errores = []
    with sync_playwright() as p:
        nav = p.chromium.launch()
        pag = nav.new_context(**p.devices["Pixel 7"]).new_page()
        pag.on("pageerror", lambda e: errores.append(str(e)))
        pag.on("console", lambda m: errores.append(m.text) if m.type == "error" and "401" not in m.text else None)
        try:
            pag.goto(url)
            revisar(pag)
            assert not errores, "errores de JS: " + " | ".join(errores)
            pag.screenshot(path=os.path.join(AQUI, "captura.png"), full_page=True)
        except Exception as e:  # noqa: BLE001 — la prueba informa y sale con 1
            print("FALLA:", e)
            return 1
        finally:
            nav.close()
            srv.shutdown()
    print("OK · captura en oficina/bots/captura.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
