#!/usr/bin/env python3
"""Pacheco · servidor (Fase 1, solo lectura).

Sirve la PWA en /pacheco/, el estado en /pacheco/api/estado y el chat en /pacheco/api/chat.
El login lo exige Caddy (forward_auth al panel). Aquí además: cabecera X-Pacheco obligatoria
en POST (anti-CSRF), límites de uso y registro de auditoría de cada petición.
"""
import json
import os
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import anthropic

import cerebro

PUERTO = int(os.environ.get("PUERTO", "8800"))
AQUI = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(AQUI, "web")
DATOS = os.environ.get("DATOS_DIR", "/datos")
AUDITORIA = os.path.join(DATOS, "auditoria.jsonl")
PREFIJO = "/pacheco"
MAX_TEXTO = 500
MAX_HISTORIAL = 6
TOPE_DIARIO = int(os.environ.get("PACHECO_TOPE_DIARIO", "300"))
TOPE_POR_MINUTO = 15
ESTATICOS = {"/": ("index.html", "text/html; charset=utf-8", "no-store"),
             "/manifest.json": ("manifest.json", "application/manifest+json", "no-cache"),
             "/sw.js": ("sw.js", "text/javascript", "no-cache")}
PRIVADOS = {"/cara.jpg": ("cara.jpg", "image/jpeg"), "/icono.png": ("icono.png", "image/png")}

_lock = threading.Lock()
_uso = {"dia": date.today(), "n": 0, "minuto": []}


def hay_cupo():
    with _lock:
        hoy, ahora = date.today(), time.time()
        if _uso["dia"] != hoy:
            _uso.update(dia=hoy, n=0)
        _uso["minuto"] = [t for t in _uso["minuto"] if ahora - t < 60]
        if _uso["n"] >= TOPE_DIARIO or len(_uso["minuto"]) >= TOPE_POR_MINUTO:
            return False
        _uso["n"] += 1
        _uso["minuto"].append(ahora)
        return True


def auditar(registro):
    registro["t"] = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        with _lock, open(AUDITORIA, "a") as f:
            f.write(json.dumps(registro, ensure_ascii=False) + "\n")
    except OSError as e:
        print("auditoria: no se pudo escribir:", e, flush=True)


def historial_valido(crudo):
    if not isinstance(crudo, list):
        return []
    limpio = []
    for h in crudo[-MAX_HISTORIAL:]:
        if isinstance(h, dict) and h.get("rol") in ("user", "assistant") and isinstance(h.get("texto"), str) and h["texto"].strip():
            limpio.append({"rol": h["rol"], "texto": h["texto"][:MAX_TEXTO]})
    while limpio and limpio[0]["rol"] != "user":  # la API exige empezar por el usuario
        limpio.pop(0)
    return limpio


class Manejador(BaseHTTPRequestHandler):
    def log_message(self, *a):  # sin ruido en consola
        pass

    def _enviar(self, codigo, cuerpo, tipo, cache="no-store"):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, codigo, obj):
        self._enviar(codigo, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _archivo(self, ruta, tipo, cache):
        try:
            with open(ruta, "rb") as f:
                self._enviar(200, f.read(), tipo, cache)
        except OSError:
            self._json(404, {"error": "no encontrado"})

    def _ruta(self):
        p = self.path.split("?")[0]
        if p == "/salud":
            return "/salud"
        if p == PREFIJO:
            return "/"
        return p[len(PREFIJO):] if p.startswith(PREFIJO + "/") else None

    def do_GET(self):
        r = self._ruta()
        if r == "/salud":
            return self._json(200, {"ok": True})
        if r in ESTATICOS:
            nombre, tipo, cache = ESTATICOS[r]
            return self._archivo(os.path.join(WEB, nombre), tipo, cache)
        if r in PRIVADOS:
            nombre, tipo = PRIVADOS[r]
            return self._archivo(os.path.join(DATOS, nombre), tipo, "private, max-age=3600")
        if r == "/api/estado":
            est = cerebro.leer_estado()
            if est is None:
                return self._json(503, {"error": "sin estado todavía"})
            for c in est["contenedores"]:  # la pantalla no necesita los logs
                c.pop("logs", None)
            return self._json(200, est)
        self._json(404, {"error": "no encontrado"})

    def do_POST(self):
        if self._ruta() != "/api/chat":
            return self._json(404, {"error": "no encontrado"})
        if self.headers.get("X-Pacheco") != "1":
            return self._json(403, {"error": "petición no permitida"})
        try:
            largo = int(self.headers.get("Content-Length", "0"))
            if not 0 < largo <= 8000:
                raise ValueError
            cuerpo = json.loads(self.rfile.read(largo))
            texto = cuerpo["texto"].strip()[:MAX_TEXTO]
            if not texto:
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError):
            return self._json(400, {"error": "texto inválido"})
        if not hay_cupo():
            return self._json(429, {"error": "demasiadas preguntas, espera un momento"})
        try:
            respuesta, usadas = cerebro.preguntar(texto, historial_valido(cuerpo.get("historial")))
        except anthropic.APIError as e:
            auditar({"texto": texto, "error": type(e).__name__})
            return self._json(502, {"error": "no pude consultar al cerebro ahora"})
        auditar({"texto": texto, "herramientas": usadas, "respuesta": respuesta[:300]})
        self._json(200, {"respuesta": respuesta})


if __name__ == "__main__":
    print(f"Pacheco escuchando en :{PUERTO}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PUERTO), Manejador).serve_forever()
