"""callput-btc v1 (19-dic-2026): Narrador BTC para miembros de CallPut Academy.

Funciones puras que usa servidor.py:
  - transformar_pagina: la página del Narrador sin el enlace al bot, con marca CallPut e instalable.
  - ruta_api: solo deja pasar 2 lecturas del Narrador (estado y velas) con parámetros validados.
  - Cache: guarda respuestas unos segundos para que la carga al Narrador no crezca con los miembros.
Nada aquí toca los bots: el Narrador solo se lee.
"""
import re
import threading
import time

TITULO = "CallPut Academy · Bitcoin"
ACTIVOS = ("BTC",)
TF_OK = re.compile(r"^[A-Za-z0-9]{1,8}$")
ENLACE_BOT = re.compile(r'<a\b[^>]*href="bot/"[^>]*>.*?</a>', re.S | re.I)
ESTATICOS = {
    "manifest.webmanifest": "application/manifest+json",
    "sw.js": "application/javascript; charset=utf-8",
    "icono-192.png": "image/png",
    "icono-512.png": "image/png",
}
CABEZA_APP = ('<link rel="manifest" href="manifest.webmanifest">'
              '<meta name="theme-color" content="#06120f">'
              '<link rel="apple-touch-icon" href="icono-192.png">'
              '<meta name="apple-mobile-web-app-capable" content="yes">')
# 19-dic (Orlando): en la app de BTC se habla de UP / DOWN, como los mercados de Polymarket y Kalshi
UP_DOWN = (("'▲ CALL' : '▼ PUT'", "'▲ UP' : '▼ DOWN'"),
           ("'▲ ALCISTA (CALL)' : '▼ BAJISTA (PUT)'", "'▲ ALCISTA (UP)' : '▼ BAJISTA (DOWN)'"),
           ("para un CALL, que el retesteo aguante", "para UP, que el retesteo aguante"),
           ("para un PUT, que el retesteo falle", "para DOWN, que el retesteo falle"),
           ("'↑ ARRIBA' : '↓ ABAJO'", "'↑ UP' : '↓ DOWN'"))
PIE_APP = ("<script>if('serviceWorker' in navigator)"
           "navigator.serviceWorker.register('sw.js',{scope:'./'}).catch(()=>{});</script>")


def transformar_pagina(html: str) -> str:
    """Quita el enlace al panel del bot, cambia CALL/PUT por UP/DOWN, pone el título de CallPut y la hace instalable."""
    t = ENLACE_BOT.sub("", html)
    for viejo, nuevo in UP_DOWN:
        t = t.replace(viejo, nuevo)
    t = re.sub(r"<title>.*?</title>", f"<title>{TITULO}</title>", t, count=1, flags=re.S)
    t = t.replace("</head>", CABEZA_APP + "</head>", 1)
    return t.replace("</body>", PIE_APP + "</body>", 1)


def _uno(query: dict, clave: str, defecto: str | None = None) -> str | None:
    v = query.get(clave)
    return v[0] if v else defecto


def ruta_api(p: str, query: dict) -> str | None:
    """Ruta relativa al Narrador para /btc/api/estado y /btc/api/velas; None para todo lo demás."""
    activo = (_uno(query, "activo", "BTC") or "").upper()
    if activo not in ACTIVOS:
        return None
    if p == "/btc/api/estado":
        return f"/api/estado?activo={activo}"
    if p == "/btc/api/velas":
        tf = _uno(query, "tf")
        if not tf or not TF_OK.match(tf):
            return None
        return f"/api/velas?tf={tf}&activo={activo}"
    return None


class Cache:
    """Respuestas por clave durante `ttl` segundos; una sola carga a la vez por clave. Los errores no se guardan."""

    def __init__(self):
        self._datos = {}
        self._candados = {}
        self._lock = threading.Lock()

    def get(self, clave, ttl, cargar):
        with self._lock:
            candado = self._candados.setdefault(clave, threading.Lock())
        with candado:
            hit = self._datos.get(clave)
            if hit and time.monotonic() - hit[0] < ttl:
                return hit[1]
            valor = cargar()
            self._datos[clave] = (time.monotonic(), valor)
            return valor
