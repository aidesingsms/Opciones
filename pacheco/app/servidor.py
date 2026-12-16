#!/usr/bin/env python3
"""Pacheco · servidor (Fase 1, solo lectura).

Sirve la PWA en /pacheco/, el estado en /pacheco/api/estado y el chat en /pacheco/api/chat.
El login lo exige Caddy (forward_auth al panel). Aquí además: cabecera X-Pacheco obligatoria
en POST (anti-CSRF), límites de uso y registro de auditoría de cada petición.
"""
import io
import json
import os
import re
import threading
import time
import zipfile
from urllib.parse import parse_qs, urlsplit
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import anthropic

import acciones
import cerebro
import pc
import reglas

PUERTO = int(os.environ.get("PUERTO", "8800"))
AQUI = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(AQUI, "web")
DATOS = os.environ.get("DATOS_DIR", "/datos")
AUDITORIA = os.path.join(DATOS, "auditoria.jsonl")
PREFIJO = "/pacheco"
PREFIJO_PC = "/agente-pc"                      # ruta pública: la protege el token del PC, no el login del panel
PAQUETE_PC = ("pacheco_pc.py", "instalar.ps1", "iniciar.bat", "LEEME.txt")
MAX_JSON_UI = 8000
MAX_JSON_LATIDO = 20_000
MAX_JSON_RESULTADO = 3_700_000                 # una captura JPEG (hasta 2,5 MB) en base64
ID_ACCION = re.compile(r"^[0-9a-f]{8}$")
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

    def _ruta_pc(self):
        p = urlsplit(self.path)
        return (p.path[len(PREFIJO_PC):], parse_qs(p.query)) if p.path.startswith(PREFIJO_PC + "/") else (None, {})

    def _paquete_zip(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for n in PAQUETE_PC:
                z.write(os.path.join(AQUI, "paquete_pc", n), n)
        cuerpo = buf.getvalue()
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", 'attachment; filename="pacheco-pc.zip"')
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def _pc_get(self, ruta, consulta):
        """Rutas públicas del PC. Solo 'emparejar/estado' (id secreto) y 'tareas' (token) existen."""
        if ruta == "/paquete.zip":                    # solo código del agente (sin claves): sirve para instalar desde PowerShell sin sesión
            return self._paquete_zip()
        if ruta == "/emparejar/estado":
            return self._json(200, pc.estado_emparejado((consulta.get("id") or [""])[0]))
        if ruta == "/tareas":
            if not pc.autorizado(self.headers.get("Authorization")):
                return self._json(401, {"error": "no autorizado"})
            try:
                espera = float((consulta.get("espera") or ["20"])[0])
            except ValueError:
                espera = 20
            return self._json(200, {"tarea": pc.siguiente(espera)})
        self._json(404, {"error": "no encontrado"})

    def _pc_post(self, ruta):
        if ruta == "/emparejar":
            cuerpo = self._cuerpo_json(1000, exigir_cabecera=False)
            if cuerpo is None:
                return
            e = pc.iniciar_emparejado(cuerpo.get("nombre"))
            if e is None:
                return self._json(429, {"error": "demasiados intentos, espera una hora"})
            auditar({"pc": "emparejamiento pedido", "nombre": cuerpo.get("nombre")})
            return self._json(200, e)
        if ruta in ("/latido", "/resultado"):
            if not pc.autorizado(self.headers.get("Authorization")):
                return self._json(401, {"error": "no autorizado"})
            cuerpo = self._cuerpo_json(MAX_JSON_LATIDO if ruta == "/latido" else MAX_JSON_RESULTADO, exigir_cabecera=False)
            if cuerpo is None:
                return
            if ruta == "/latido":
                pc.latido(cuerpo)
                return self._json(200, {"ok": True})
            ok = pc.resultado(cuerpo.get("id"), cuerpo.get("ok"), cuerpo.get("mensaje"), cuerpo.get("imagen"))
            return self._json(200 if ok else 400, {"ok": ok})
        self._json(404, {"error": "no encontrado"})

    def do_GET(self):
        ruta_pc, consulta = self._ruta_pc()
        if ruta_pc is not None:
            return self._pc_get(ruta_pc, consulta)
        r = self._ruta()
        if r == "/api/pc":
            return self._json(200, {**pc.estado_pc(), "emparejando": pc.pendiente_para_ui()})
        if r == "/pc/paquete.zip":
            return self._paquete_zip()
        if r and r.startswith("/pc/captura/"):
            ruta = pc.ruta_captura(r[len("/pc/captura/"):])
            return self._archivo(ruta, "image/jpeg", "private, max-age=600") if ruta else self._json(404, {"error": "no encontrado"})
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

    def _cuerpo_json(self, maximo=MAX_JSON_UI, exigir_cabecera=True):
        """Lee el JSON del POST; devuelve None (y ya respondió) si algo está mal."""
        if exigir_cabecera and self.headers.get("X-Pacheco") != "1":
            self._json(403, {"error": "petición no permitida"})
            return None
        try:
            largo = int(self.headers.get("Content-Length", "0"))
            if not 0 < largo <= maximo:
                raise ValueError
            cuerpo = json.loads(self.rfile.read(largo))
            if not isinstance(cuerpo, dict):
                raise ValueError
            return cuerpo
        except (ValueError, TypeError):
            self._json(400, {"error": "petición inválida"})
            return None

    def do_POST(self):
        ruta_pc, _ = self._ruta_pc()
        if ruta_pc is not None:
            return self._pc_post(ruta_pc)
        ruta = self._ruta()
        if ruta not in ("/api/chat", "/api/confirmar", "/api/cancelar", "/api/pc/aprobar", "/api/pc/rechazar"):
            return self._json(404, {"error": "no encontrado"})
        cuerpo = self._cuerpo_json()
        if cuerpo is None:
            return
        if ruta in ("/api/pc/aprobar", "/api/pc/rechazar"):
            codigo = cuerpo.get("codigo")
            ok = pc.aprobar(codigo) if ruta.endswith("aprobar") else pc.rechazar(codigo)
            auditar({"pc": ruta[8:], "ok": ok})
            return self._json(200, {"ok": ok})
        if ruta == "/api/chat":
            return self._chat(cuerpo)
        id_ = cuerpo.get("id")
        if not isinstance(id_, str) or not ID_ACCION.match(id_):
            return self._json(400, {"error": "id inválido"})
        if ruta == "/api/cancelar":
            auditar({"cancelada": id_})
            return self._json(200, {"ok": acciones.cancelar(id_)})
        via = cuerpo.get("via")
        resultado = acciones.confirmar(id_, via)
        auditar({"confirmacion": id_, "via": via, "resultado": resultado})
        self._json(200, resultado)

    def _chat(self, cuerpo):
        texto = cuerpo.get("texto")
        if not isinstance(texto, str) or not texto.strip():
            return self._json(400, {"error": "texto inválido"})
        texto = texto.strip()[:MAX_TEXTO]
        if reglas.es_orden_parar(texto):               # «para», «cállate»…: sin modelo y sin respuesta; solo se descarta lo pendiente
            acciones.cancelar_todo()
            auditar({"texto": texto, "parar": True})
            return self._json(200, {"respuesta": "", "pendiente": None})
        if not hay_cupo():
            return self._json(429, {"error": "demasiadas preguntas, espera un momento"})
        try:
            respuesta, usadas, propuesta = cerebro.preguntar(texto, historial_valido(cuerpo.get("historial")))
        except anthropic.APIError as e:
            auditar({"texto": texto, "error": type(e).__name__})
            return self._json(502, {"error": "no pude consultar al cerebro ahora"})
        auditar({"texto": texto, "herramientas": usadas, "respuesta": respuesta[:300],
                 "propuesta": propuesta and {k: propuesta[k] for k in ("id", "accion", "servicio", "nivel")}})
        self._json(200, {"respuesta": respuesta, "pendiente": propuesta})


if __name__ == "__main__":
    print(f"Pacheco escuchando en :{PUERTO}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PUERTO), Manejador).serve_forever()
