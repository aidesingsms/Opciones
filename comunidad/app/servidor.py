#!/usr/bin/env python3
"""comunidad v2 — CallPut Academy by Aidesing: el Narrador para la comunidad, con la cuenta de Tradier de cada usuario.

Funciona en dos lugares:
  - https://opciones.aidesing.com/comunidad/   detrás del login del panel (prototipo)
  - https://callput.aidesing.com/               dominio propio: entra con Discord y necesita el rol de miembro

Rutas (con o sin el prefijo /comunidad):
  GET  /                      entrar / conectar la cuenta de Tradier
  GET  /discord/entrar        manda a Discord a iniciar sesión
  GET  /discord/regreso       vuelve de Discord, revisa el rol y abre la sesión
  GET  /salir                 cierra la sesión
  GET  /yo                    estado de la sesión (para la página)
  GET  /narrador/             el Narrador, con datos de la cuenta Tradier del usuario
  GET  /narrador/tshim.js     conector Narrador → Tradier
  GET  /vendor/d3.min.js      d3 (para no depender del panel)
  GET  /narrador/api/modelo | contexto | grandes | radar | radar-hoy
  POST /tradier               puente de SOLO LECTURA a Tradier con el token que manda el navegador
  GET  /salud

El token de Tradier vive en el navegador del usuario; este servicio no lo guarda ni lo escribe en logs.
El puente solo permite GET a /v1/markets/* y /v1/user/profile: nunca envía órdenes.
Las claves de Discord salen del .env (DISCORD_CLIENT_ID, DISCORD_CLIENT_SECRET, DISCORD_GUILD_ID, DISCORD_ROL_ID,
COMUNIDAD_SECRETO). Sin ellas, fuera del panel la página muestra "Próximamente" y no da acceso.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import btc   # callput-btc v1: Narrador BTC para miembros (sin nada de los bots)

VERSION = "comunidad v4"
PUERTO = int(os.environ.get("PUERTO", "8700"))
PREFIJO = "/comunidad"
AQUI = os.path.dirname(os.path.abspath(__file__))
NARRADOR_HTML = os.environ.get("NARRADOR_HTML", "/fuentes/narrador/index.html")
NOPC_URL = os.environ.get("NOPC_URL", "http://narrador-opciones:8650")
RADAR_URL = os.environ.get("RADAR_URL", "http://radar:8760")   # radar v1
NARRADOR_BTC_URL = os.environ.get("NARRADOR_BTC_URL", "http://2.25.89.216:8500/oficina/narrador")   # callput-btc v1
HOST_PANEL = os.environ.get("HOST_PANEL", "opciones.aidesing.com")    # ahí entra el login del panel (Caddy)
TRADIER = {"produccion": "https://api.tradier.com", "sandbox": "https://sandbox.tradier.com"}
if os.environ.get("TRADIER_PRUEBA"):  # solo para pruebas con un Tradier simulado
    TRADIER = {k: os.environ["TRADIER_PRUEBA"] for k in TRADIER}
RUTA_OK = re.compile(r"^/v1/(markets/[a-z/]{2,40}|user/profile)$")
LIMITE_MIN = 110  # consultas por minuto por token (Tradier permite ~120)

DC = {k: os.environ.get(k, "").strip().strip("<>\"' ").strip() for k in ("DISCORD_CLIENT_ID", "DISCORD_CLIENT_SECRET", "DISCORD_GUILD_ID", "DISCORD_ROL_ID")}  # limpia < > o comillas pegadas por error
SECRETO = os.environ.get("COMUNIDAD_SECRETO", "").encode()
DISCORD_LISTO = all(DC.values()) and len(SECRETO) >= 32
WHOP_URL = os.environ.get("WHOP_URL", "").strip() if os.environ.get("WHOP_URL", "").strip().startswith("https://whop.com/") else ""
DISCORD_API = "https://discord.com/api/v10"
SESION_H = 12            # horas que dura la sesión antes de volver a revisar el rol en Discord
COOKIE = "cp_ses"

# whop-login v1: "Entrar con Whop" (OAuth con PKCE) y revisión de la membresía con la API de Whop
WH = {k: os.environ.get(k, "").strip().strip("<>\"' ").strip() for k in ("WHOP_CLIENT_ID", "WHOP_CLIENT_SECRET", "WHOP_API_KEY", "WHOP_PRODUCT_ID")}
# si la API key (apik_) quedó en WHOP_CLIENT_SECRET, se usa como API key; el login con PKCE no necesita client secret
if WH["WHOP_CLIENT_SECRET"].startswith("apik_") and not WH["WHOP_API_KEY"].startswith("apik_"):
    WH["WHOP_API_KEY"], WH["WHOP_CLIENT_SECRET"] = WH["WHOP_CLIENT_SECRET"], ""
if WH["WHOP_API_KEY"] and not WH["WHOP_API_KEY"].startswith("apik_"):
    WH["WHOP_API_KEY"] = ""
WHOP_LISTO = bool(WH["WHOP_CLIENT_ID"] and WH["WHOP_PRODUCT_ID"]) and len(SECRETO) >= 32
WHOP_OAUTH = "https://api.whop.com/oauth"
WHOP_API = "https://api.whop.com/api/v1"
RECHEQUEO = 1800          # cada 30 min se vuelve a preguntar a Whop si la membresía sigue activa
_acceso = {}              # uid -> (ts, bool)

# registro-discord v1: quien entra con Discord queda registrado; el admin lo activa por días (pago por PayPal u otro)
DB = os.environ.get("COMUNIDAD_DB", "/datos/comunidad.db")
PAYPAL_URL = os.environ.get("PAYPAL_URL", "").strip() if os.environ.get("PAYPAL_URL", "").strip().startswith("https://") else ""
APP_URL = os.environ.get("APP_URL", "http://app:3000")
_lista = {}               # uid -> (ts, activo_hasta)
_dblock = threading.Lock()


def db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB, timeout=20)
    c.execute("""CREATE TABLE IF NOT EXISTS usuarios(uid TEXT PRIMARY KEY, src TEXT, nombre TEXT, usuario TEXT,
                 creado INTEGER, ultimo INTEGER, activo_hasta INTEGER DEFAULT 0, nota TEXT DEFAULT '', con_rol INTEGER DEFAULT 0)""")
    return c


def registrar(uid, src, nombre, usuario, con_rol):
    ahora = int(time.time())
    with _dblock:
        c = db()
        try:
            c.execute("""INSERT INTO usuarios(uid, src, nombre, usuario, creado, ultimo, con_rol) VALUES(?,?,?,?,?,?,?)
                         ON CONFLICT(uid) DO UPDATE SET nombre=excluded.nombre, usuario=excluded.usuario, ultimo=excluded.ultimo,
                         con_rol=excluded.con_rol""", (uid, src, nombre, usuario, ahora, ahora, int(bool(con_rol))))
            c.commit()
            r = c.execute("SELECT activo_hasta FROM usuarios WHERE uid=?", (uid,)).fetchone()
        finally:
            c.close()
    return int(r[0] or 0) if r else 0


def activo_hasta(uid):
    """Fecha (epoch) hasta la que el admin lo activó; se relee cada 60 s para que desactivar funcione rápido."""
    ts, v = _lista.get(uid, (0, 0))
    if time.time() - ts < 60:
        return v
    with _dblock:
        c = db()
        try:
            r = c.execute("SELECT activo_hasta FROM usuarios WHERE uid=?", (uid,)).fetchone()
        finally:
            c.close()
    v = int(r[0] or 0) if r else 0
    _lista[uid] = (time.time(), v)
    return v

_uso = {}
_lock = threading.Lock()


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---------------------------------------------------------------- sesión (cookie firmada, sin base de datos)
def _b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def firmar(d):
    cuerpo = _b64(json.dumps(d, separators=(",", ":")).encode())
    return cuerpo + "." + _b64(hmac.new(SECRETO, cuerpo.encode(), hashlib.sha256).digest())


def leer_firma(v):
    try:
        cuerpo, firma = v.split(".", 1)
        if not hmac.compare_digest(_b64(hmac.new(SECRETO, cuerpo.encode(), hashlib.sha256).digest()), firma):
            return None
        d = json.loads(_unb64(cuerpo))
        return d if d.get("exp", 0) > time.time() else None
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- Tradier y Narrador
def permitido(token):
    """Límite simple por token (ventana de 60 s) para no pasarnos del límite de Tradier."""
    ahora = time.time()
    clave = hashlib.sha256(token.encode()).hexdigest()[:16]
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


CLAVES_NOTICIAS = ("ts", "titulo", "sesgo")          # quantiva-e1 v1: solo titular en español, hora y sesgo
CLAVES_AGENDA = ("t", "nombre", "impacto", "previo", "pronostico", "real")


def _filtrar(lista, claves):
    if not isinstance(lista, list):
        return []
    return [{k: x.get(k) for k in claves} for x in lista if isinstance(x, dict)]


def filtrar_noticias(lista):
    return _filtrar(lista, CLAVES_NOTICIAS)


def filtrar_agenda(lista):
    return _filtrar(lista, CLAVES_AGENDA)


MARCA_CSS = ("<style>/* comunidad: marca CallPut Academy y sin el cuadro de contexto de las cuentas de Orlando */"
             "#ctxc{display:none!important}</style>")


def pagina_narrador():
    """El mismo index.html del Narrador, con el conector de Tradier, d3 propio y la marca CallPut Academy."""
    with open(NARRADOR_HTML, encoding="utf-8") as f:
        t = f.read()
    for viejo, nuevo in (('<script src="/shim.js"></script>', '<script src="tshim.js"></script>'),
                         ('<script src="/vendor/d3.min.js"></script>', '<script src="../vendor/d3.min.js"></script>'),
                         ("<title>Narrador Opciones", "<title>CallPut Academy · Narrador"),
                         ("<h1>AIDESING · NARRADOR OPCIONES</h1>", "<h1>CALLPUT ACADEMY · NARRADOR</h1>"),
                         ("CALL · PUT · 15M · 1H · 4H · GEX · INFORME EN VIVO", "BY AIDESING · HERRAMIENTA EDUCATIVA · GEX · SEÑALES CALL / PUT"),
                         ("document.title = 'Narrador Opciones · ' + tk", "document.title = 'CallPut Academy · ' + tk"),
                         ("cinta Webull (muestra)", "cinta Tradier (lado estimado)"), ("' · Webull'", "' · Tradier'"),
                         ("'Webull: ' + S.err", "'Tradier: ' + S.err"), ("</head>", MARCA_CSS + "</head>")):
        t = t.replace(viejo, nuevo, 1)
    return t.encode("utf-8")


# ---------------------------------------------------------------- Narrador BTC (callput-btc v1)
_btc_cache = btc.Cache()
BTC_TTL = {"estado": 1.0, "velas": 30.0, "pagina": 60.0}


def narrador_btc(ruta):
    """GET al Narrador BTC (solo lectura). Lanza excepción si no responde bien."""
    with urllib.request.urlopen(NARRADOR_BTC_URL + ruta, timeout=8) as r:
        return r.read()


def pagina_btc():
    html = _btc_cache.get("pagina", BTC_TTL["pagina"], lambda: narrador_btc("/"))
    return btc.transformar_pagina(html.decode("utf-8")).encode("utf-8")


# ---------------------------------------------------------------- motor (gatillos-motor v1)
_motor = {"t": 0, "d": None}


APERTURA_CAMPOS = ("path", "state", "side", "mode", "at", "since", "fill", "best", "stopNow", "conv", "plan")


def solo_apertura(e):
    """academy-radar v1: del motor solo se publican las rupturas de apertura (premercado, 9:30–9:45). Los demás gatillos, planes, alertas
    y traza ya no salen a CallPut Academy."""
    trades = {}
    for tk, lados in (e.get("trades") or {}).items():
        x = {k: {kk: v[kk] for kk in APERTURA_CAMPOS if kk in v} for k, v in (lados or {}).items() if v and v.get("path") == "premercado"}
        if x:
            trades[tk] = x
    return {"trades": trades, "plans": {}, "alerts": [], "traza": {}, "modo": e.get("modo"), "at": e.get("at")}


def gatillos_apertura(lista):
    """Rupturas de apertura del Registro, sin su resultado. academy-radar v1"""
    return [{k: g.get(k) for k in ("id", "ts", "t", "direccion", "modo", "entrada")} for g in lista or [] if g.get("modo") == "PREMERCADO"]


SENAL_CAMPOS = ("tk", "lado", "dia", "t_ign", "precio", "volr", "ext", "estado", "t_conf", "px_conf", "mov", "stop", "resultado", "t_fin", "px_fin")


MOTIVO_ACADEMY = {"GANANCIA": "OBJETIVO", "STOP": "STOP", "TIEMPO": "TIEMPO"}


def senal_academy(s, tk, filas):
    """Una señal del radar con la versión nueva: solo se entra si el día ya recorrió ≥ 50 % de su rango y la salida protege desde +2 ATR.
    Los datos salen del registro en papel; sin ellos (o con rango bajo) la señal se muestra como 'no entrar'."""
    x = {**{k: s.get(k) for k in SENAL_CAMPOS}, "tk": tk, "tipo": s.get("tipo") or "SEÑAL", "resultado": None, "t_fin": None, "px_fin": None}
    if s.get("estado") != "CONFIRMADA" or x["tipo"] != "SEÑAL":
        return x
    f = filas.get(f"{tk}|{s['t_ign']}") or {}
    x.update(rango=f.get("usado"), atr=f.get("atr"))
    if f.get("pasa") != 1:
        return {**x, "estado": "RANGO" if f.get("pasa") == 0 else "SIN_RANGO", "stop": None}
    if f.get("r_nueva") is not None:
        return {**x, "resultado": MOTIVO_ACADEMY.get(f.get("motivo"), "TIEMPO"), "t_fin": f["t_nueva"], "px_fin": f["px_nueva"]}
    return {**x, "nivel": f.get("nivel"), "maximo": f.get("maximo")}


def radar_hoy(estado, papel):
    """Señales CALL/PUT del radar (todos los tickers) con la versión nueva. No publica resultados (R, dólares) ni operaciones en papel:
    eso solo se ve en la página del radar del panel. academy-radar v1"""
    por_id = {f.get("id"): f for f in papel.get("filas") or []}
    return {"hoy": estado.get("hoy"), "abierto": estado.get("abierto"), "act": estado.get("act"), "error": bool(estado.get("error")),
            "senales": [senal_academy(s, s.get("tk"), por_id) for s in estado.get("senales") or [] if (s.get("tipo") or "SEÑAL") == "SEÑAL"]}


_radar_hoy = {"t": 0, "d": None}


def leer_radar_hoy():
    if time.time() - _radar_hoy["t"] < 8 and _radar_hoy["d"] is not None:
        return _radar_hoy["d"]
    try:
        x = []
        for ruta in ("/api/estado", "/api/papel"):
            with urllib.request.urlopen(RADAR_URL + ruta, timeout=8) as r:
                x.append(json.loads(r.read()))
        d = radar_hoy(*x)
    except Exception as ex:  # noqa: BLE001 — la página muestra "sin conexión" y reintenta
        log("radar-hoy", type(ex).__name__)
        d = {"error": True, "senales": []}
    _radar_hoy.update(t=time.time(), d=d)
    return d


def estado_motor():
    """Lee el estado que publica el motor en la app (red interna + token)."""
    if time.time() - _motor["t"] < 8 and _motor["d"] is not None:
        return _motor["d"]
    tok = os.environ.get("REGISTRO_TOKEN_MOTOR", "")
    d = {"error": "motor no disponible"}
    if tok:
        try:
            req = urllib.request.Request(APP_URL + "/interno/estado", headers={"Authorization": "Bearer " + tok})
            with urllib.request.urlopen(req, timeout=8) as r:
                e = json.loads(r.read() or b"{}")
            d = solo_apertura(e)
        except Exception as ex:  # noqa: BLE001
            log("motor", type(ex).__name__)
    _motor.update(t=time.time(), d=d)
    return d


# ---------------------------------------------------------------- Whop
def whop_json(metodo, url, token, cuerpo=None):
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    h = {"Accept": "application/json", "User-Agent": "CallPutAcademy (comunidad, 2)"}
    if datos is not None:
        h["Content-Type"] = "application/json"
    if token:
        h["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=datos, headers=h, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:  # noqa: BLE001
            return e.code, {}


def whop_tiene_acceso(uid, token_usuario=None):
    """True si el usuario (user_...) tiene el producto. Usa la API key de la cuenta; si no hay, el token del usuario."""
    c, d = whop_json("GET", f"{WHOP_API}/users/{urllib.parse.quote(uid)}/access/{urllib.parse.quote(WH['WHOP_PRODUCT_ID'])}",
                     WH["WHOP_API_KEY"] or token_usuario)
    if c != 200:
        log("whop acceso", c)
        return None
    return bool(d.get("has_access")) and d.get("access_level") in ("customer", "admin")


def acceso_vigente(uid):
    """Revisa de nuevo cada 30 min (con la API key). Si Whop no responde, se mantiene el último resultado."""
    if not WH["WHOP_API_KEY"]:
        return True
    ts, ok = _acceso.get(uid, (0, True))
    if time.time() - ts < RECHEQUEO:
        return ok
    r = whop_tiene_acceso(uid)
    ok = ok if r is None else r
    _acceso[uid] = (time.time(), ok)
    return ok


# ---------------------------------------------------------------- Discord
def discord_post(ruta, datos):
    req = urllib.request.Request(DISCORD_API + ruta, data=urllib.parse.urlencode(datos).encode(),
                                 headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "CallPutAcademy (comunidad, 2)"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


def discord_get(ruta, token):
    req = urllib.request.Request(DISCORD_API + ruta, headers={"Authorization": "Bearer " + token, "User-Agent": "CallPutAcademy (comunidad, 2)"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, None


class H(BaseHTTPRequestHandler):
    # ---------- utilidades
    def _enviar(self, codigo, cuerpo, tipo, extra=None):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        for k, v in (extra or []):
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, d, codigo=200, extra=None):
        self._enviar(codigo, json.dumps(d, ensure_ascii=False).encode(), "application/json; charset=utf-8", extra)

    def _ir(self, destino, extra=None):
        self.send_response(302)
        self.send_header("Location", destino)
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or []):
            self.send_header(k, v)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _archivo(self, nombre, tipo, cache=False):
        with open(os.path.join(AQUI, nombre), "rb") as f:
            cuerpo = f.read()
        if cache:
            self.send_response(200)
            self.send_header("Content-Type", tipo)
            self.send_header("Cache-Control", "public, max-age=86400")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)
            return None
        return self._enviar(200, cuerpo, tipo)

    def _ruta(self):
        u = urllib.parse.urlparse(self.path)
        p = u.path[len(PREFIJO):] if u.path.startswith(PREFIJO) else u.path
        return p or "/", u.query

    def _host(self):
        return (self.headers.get("Host") or "").split(":")[0].lower()

    def _en_panel(self):
        """Por el dominio del panel, Caddy ya exigió el login del panel (forward_auth)."""
        return self._host() == HOST_PANEL

    def _base(self):
        return "https://" + self._host() + (PREFIJO if self._en_panel() else "")

    def _cookie(self, nombre):
        for parte in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = parte.strip().partition("=")
            if k == nombre:
                return v
        return None

    def _sesion(self):
        if self._en_panel():
            return {"uid": "panel", "nombre": "Usuario del panel", "panel": True}
        if not (DISCORD_LISTO or WHOP_LISTO):
            return None
        v = self._cookie(COOKIE)
        s = leer_firma(v) if v else None
        if s and s.get("src") == "whop" and not acceso_vigente(s["uid"]):
            return None
        if s and s.get("via") == "lista" and activo_hasta(s["uid"]) < time.time():
            return None
        return s

    def _registrado(self, uid):
        with _dblock:
            c = db()
            try:
                return c.execute("SELECT 1 FROM usuarios WHERE uid=?", (uid,)).fetchone() is not None
            finally:
                c.close()

    def _es_admin(self):
        """Solo por el dominio del panel y con rol admin del panel (se pregunta a la app con la misma cookie)."""
        if not self._en_panel():
            return False
        try:
            req = urllib.request.Request(APP_URL + "/api/yo", headers={"Cookie": self.headers.get("Cookie") or ""})
            with urllib.request.urlopen(req, timeout=8) as r:
                return json.loads(r.read()).get("role") == "admin"
        except Exception:  # noqa: BLE001
            return False

    def _set_cookie(self, valor, segundos):
        return ("Set-Cookie", f"{COOKIE}={valor}; Path=/; Max-Age={segundos}; HttpOnly; Secure; SameSite=Lax")

    # ---------- GET
    def do_GET(self):  # noqa: N802
        p, q = self._ruta()
        try:
            if p in ("/salud", "/api/salud"):
                return self._json({"ok": True, "version": VERSION, "discord": DISCORD_LISTO})
            if p == "/muestra.jpg":
                return self._archivo("muestra.jpg", "image/jpeg", cache=True)
            if p == "/vendor/d3.min.js":
                return self._archivo("d3.min.js", "application/javascript; charset=utf-8", cache=True)
            if p in ("/", "/index.html"):
                return self._archivo("conectar.html", "text/html; charset=utf-8")
            if p in ("/legal", "/terminos", "/privacidad"):
                return self._archivo("legal.html", "text/html; charset=utf-8")
            if p == "/yo":
                s = self._sesion()
                pend = leer_firma(self._cookie("cp_pend") or "") if not s else None
                hasta = s.get("hasta") if s and s.get("via") == "lista" else None
                if hasta:
                    hasta = activo_hasta(s["uid"])
                return self._json({"sesion": bool(s), "nombre": s.get("nombre") if s else None, "panel": self._en_panel(),
                                   "discord": DISCORD_LISTO, "whop": WHOP_URL or None, "whop_login": WHOP_LISTO and bool(WH["WHOP_CLIENT_SECRET"]),
                                   "paypal": PAYPAL_URL or None, "pendiente": pend.get("nombre") if pend else None, "hasta": hasta})
            if p == "/admin":
                return self._ir("admin/")
            if p == "/admin/":
                if not self._es_admin():
                    return self._enviar(403, "Solo administradores del panel".encode(), "text/plain; charset=utf-8")
                return self._archivo("admin.html", "text/html; charset=utf-8")
            if p == "/admin/lista":
                if not self._es_admin():
                    return self._json({"error": "solo admin"}, 403)
                with _dblock:
                    c = db()
                    try:
                        filas = c.execute("SELECT uid, src, nombre, usuario, creado, ultimo, activo_hasta, nota, con_rol FROM usuarios ORDER BY ultimo DESC LIMIT 1000").fetchall()
                    finally:
                        c.close()
                ks = ["uid", "src", "nombre", "usuario", "creado", "ultimo", "activo_hasta", "nota", "con_rol"]
                return self._json({"ahora": int(time.time()), "usuarios": [dict(zip(ks, f)) for f in filas]})
            if p == "/whop/entrar":
                return self._whop_entrar()
            if p == "/whop/regreso":
                return self._whop_regreso(q)
            if p == "/discord/entrar":
                return self._discord_entrar()
            if p == "/discord/regreso":
                return self._discord_regreso(q)
            if p == "/bienvenida":   # primero-whop v1: Whop redirige aquí después del pago; habilita el registro con Discord
                pago = firmar({"pago": 1, "exp": int(time.time()) + 30 * 86400})
                return self._ir("./?bienvenida=1", [("Set-Cookie", f"cp_pago={pago}; Path=/; Max-Age={30 * 86400}; HttpOnly; Secure; SameSite=Lax")])
            if p == "/salir":
                return self._ir("./", [self._set_cookie("", 0)])
            if p.startswith("/btc/") and p[5:] in btc.ESTATICOS:   # callput-btc v1: archivos de la app, públicos
                return self._archivo("btc/" + p[5:], btc.ESTATICOS[p[5:]])
            # todo lo demás necesita sesión
            if not self._sesion():
                if p.startswith("/btc/api/"):   # callput-btc v1
                    return self._json({"error": "Inicia sesión con Discord"}, 401)
                if p == "/btc" or p.startswith("/btc/"):
                    return self._ir(("../" if p.startswith("/btc/") else "./") + "?entrar=1")
                if p.startswith("/narrador/api/"):
                    return self._json({"error": "Inicia sesión con Discord"}, 401)
                return self._ir(("../" if p.startswith("/narrador/") else "./") + "?entrar=1")
            if p == "/btc" or p.startswith("/btc/"):   # callput-btc v1
                return self._btc(p, q)
            if p == "/narrador":
                return self._ir("narrador/")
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
                ap = gatillos_apertura(c.get("gatillos"))   # academy-radar v1: solo rupturas de apertura
                return self._json({"tk": tk, "ts": c.get("ts"), "gex": None, "gex2": None, "flujo": None, "vix": None,
                                   "gatillos": ap, "estado_gatillos": [], "stats_gatillos": None, "noticias": [], "noticias_mercado": [],
                                   "eventos": [], "sentimiento": None, "cierres": {}})
            if p == "/narrador/api/kronos":   # trayectoria de Kronos (modelo propio, se puede compartir)
                tk = (urllib.parse.parse_qs(q).get("tk") or ["SPY"])[0].upper()
                if not tk.isalnum() or len(tk) > 8:
                    return self._json({"error": "ticker"}, 400)
                try:
                    return self._json(nopc("/api/kronos?tk=" + tk))
                except Exception:  # noqa: BLE001
                    return self._json({"error": "sin trayectoria"}, 404)
            if p == "/narrador/api/noticias":   # quantiva-e1 v1: titulares del Narrador, filtrados
                tk = (urllib.parse.parse_qs(q).get("tk") or ["MERCADO"])[0].upper()
                if not tk.isalnum() or len(tk) > 8:
                    return self._json({"error": "ticker"}, 400)
                try:
                    d = nopc("/api/noticias?n=15&tk=" + tk)
                except Exception:  # noqa: BLE001 — sin noticias, la página sigue
                    return self._json({"tk": tk, "noticias": []})
                return self._json({"tk": tk, "noticias": filtrar_noticias(d.get("noticias"))})
            if p == "/narrador/api/agenda":   # quantiva-e1 v1: agenda económica de la semana, filtrada
                dias = (urllib.parse.parse_qs(q).get("dias") or ["5"])[0]
                if not dias.isdigit():
                    return self._json({"error": "dias"}, 400)
                try:
                    d = nopc("/api/agenda?dias=" + dias)
                except Exception:  # noqa: BLE001
                    return self._json({"eventos": []})
                return self._json({"ts": d.get("ts"), "eventos": filtrar_agenda(d.get("eventos"))})
            if p == "/narrador/api/estado":   # gatillos-motor v1: estado del motor (planes y gatillos), sin datos de opciones ni registro
                return self._json(estado_motor())
            if p == "/narrador/api/radar":   # radar v1: rupturas de 3 min del servicio radar (solo lectura)
                tk = (urllib.parse.parse_qs(q).get("tk") or [""])[0].upper()
                if not tk.isalpha() or len(tk) > 6:
                    return self._json({"error": "ticker"}, 400)
                try:
                    with urllib.request.urlopen(RADAR_URL + "/api/senales?dias=3&tk=" + tk, timeout=8) as r:
                        d = json.loads(r.read() or b"{}")
                    with urllib.request.urlopen(RADAR_URL + "/api/papel", timeout=8) as r:   # academy-radar v1: marcas con la versión nueva
                        por_id = {f.get("id"): f for f in json.loads(r.read()).get("filas") or []}
                    return self._json({"tk": tk, "senales": [senal_academy(s, tk, por_id) for s in d.get("senales") or []]})
                except Exception as e:  # noqa: BLE001 — sin radar, el resto de la página sigue funcionando
                    log("radar", type(e).__name__)
                    return self._json({"tk": tk, "senales": []})
            if p == "/narrador/api/radar-hoy":   # academy-radar v1
                return self._json(leer_radar_hoy())
            if p == "/narrador/api/grandes":
                return self._json([])
            return self._enviar(404, b"no", "text/plain")
        except Exception as e:  # noqa: BLE001
            log("GET", p, type(e).__name__, e)
            return self._json({"error": "error interno"}, 500)

    def _btc(self, p, q):
        """Narrador BTC para miembros: la página (sin el enlace al bot) y 2 lecturas del Narrador. callput-btc v1"""
        if p == "/btc":
            return self._ir("btc/")
        try:
            if p in ("/btc/", "/btc/index.html"):
                return self._enviar(200, pagina_btc(), "text/html; charset=utf-8")
            ruta = btc.ruta_api(p, urllib.parse.parse_qs(q))
            if ruta is None:
                return self._json({"error": "no existe"}, 404)
            tipo = "estado" if p.endswith("/estado") else "velas"
            cuerpo = _btc_cache.get(ruta, BTC_TTL[tipo], lambda: narrador_btc(ruta))
            return self._enviar(200, cuerpo, "application/json; charset=utf-8")
        except Exception as e:  # noqa: BLE001 — Narrador caído o lento: la página reintenta sola
            log("btc", type(e).__name__)
            return self._json({"error": "Narrador sin respuesta"}, 502)

    def _whop_entrar(self):
        if not WHOP_LISTO:
            return self._ir("../")
        verif, estado, nonce = secrets.token_urlsafe(48), secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        reto = _b64(hashlib.sha256(verif.encode()).digest())
        url = WHOP_OAUTH + "/authorize?" + urllib.parse.urlencode({
            "response_type": "code", "client_id": WH["WHOP_CLIENT_ID"], "redirect_uri": self._base() + "/whop/regreso",
            "scope": "openid profile email", "state": estado, "nonce": nonce, "code_challenge": reto, "code_challenge_method": "S256"})
        galleta = firmar({"v": verif, "s": estado, "n": nonce, "exp": int(time.time()) + 600})
        return self._ir(url, [("Set-Cookie", f"cp_wh={galleta}; Path=/; Max-Age=600; HttpOnly; Secure; SameSite=Lax")])

    def _whop_regreso(self, q):
        borrar = ("Set-Cookie", "cp_wh=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax")
        if not WHOP_LISTO:
            return self._ir("../")
        a = urllib.parse.parse_qs(q)
        code, estado = (a.get("code") or [""])[0], (a.get("state") or [""])[0]
        g = leer_firma(self._cookie("cp_wh") or "")
        if not code or not g or not hmac.compare_digest(estado, g.get("s", "")):
            return self._ir("../?error=estado", [borrar])
        try:
            c, tok = whop_json("POST", WHOP_OAUTH + "/token", None, {
                "grant_type": "authorization_code", "code": code, "redirect_uri": self._base() + "/whop/regreso",
                "client_id": WH["WHOP_CLIENT_ID"], "code_verifier": g["v"], **({"client_secret": WH["WHOP_CLIENT_SECRET"]} if WH["WHOP_CLIENT_SECRET"] else {})})
            at = tok.get("access_token") if c == 200 else None
            if not at:
                log("whop token", c, tok.get("error"))
                return self._ir("../?error=whop", [borrar])
            idt = tok.get("id_token") or ""
            if idt.count(".") == 2:
                try:
                    if json.loads(_unb64(idt.split(".")[1])).get("nonce") != g["n"]:
                        return self._ir("../?error=estado", [borrar])
                except Exception:  # noqa: BLE001
                    pass
            c2, yo = whop_json("GET", WHOP_OAUTH + "/userinfo", at)
            uid = (yo or {}).get("sub")
            if c2 != 200 or not uid:
                return self._ir("../?error=whop", [borrar])
            ok = whop_tiene_acceso(uid, at)
        except Exception as e:  # noqa: BLE001
            log("whop", type(e).__name__)
            return self._ir("../?error=whop", [borrar])
        if not ok:
            return self._ir("../?error=sin_membresia", [borrar])
        _acceso[uid] = (time.time(), True)
        nombre = ((yo.get("name") or yo.get("preferred_username") or "miembro"))[:40]
        ses = firmar({"uid": uid, "nombre": nombre, "src": "whop", "exp": int(time.time()) + SESION_H * 3600})
        log("entró", "whop:" + uid[-4:])
        return self._ir("../", [borrar, self._set_cookie(ses, SESION_H * 3600)])

    def _discord_entrar(self):
        if not DISCORD_LISTO:
            return self._ir("../?discord=no")
        estado = secrets.token_urlsafe(24)
        url = "https://discord.com/oauth2/authorize?" + urllib.parse.urlencode({
            "client_id": DC["DISCORD_CLIENT_ID"], "response_type": "code", "scope": "identify guilds.members.read",
            "redirect_uri": self._base() + "/discord/regreso", "state": estado, "prompt": "none"})
        return self._ir(url, [("Set-Cookie", f"cp_est={estado}; Path=/; Max-Age=600; HttpOnly; Secure; SameSite=Lax")])

    def _discord_regreso(self, q):
        if not DISCORD_LISTO:
            return self._ir("../?discord=no")
        a = urllib.parse.parse_qs(q)
        code, estado = (a.get("code") or [""])[0], (a.get("state") or [""])[0]
        guardado = self._cookie("cp_est") or ""
        if not code or not estado or not hmac.compare_digest(estado, guardado):
            return self._ir("../?error=estado")
        try:
            tok = discord_post("/oauth2/token", {"client_id": DC["DISCORD_CLIENT_ID"], "client_secret": DC["DISCORD_CLIENT_SECRET"],
                                                 "grant_type": "authorization_code", "code": code,
                                                 "redirect_uri": self._base() + "/discord/regreso"})
            at = tok.get("access_token") or ""
            c1, yo = discord_get("/users/@me", at)
            c2, miembro = discord_get(f"/users/@me/guilds/{DC['DISCORD_GUILD_ID']}/member", at)
        except Exception as e:  # noqa: BLE001
            log("discord", type(e).__name__)
            return self._ir("../?error=discord")
        borrar_est = ("Set-Cookie", "cp_est=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax")
        if c1 != 200 or not yo:
            return self._ir("../?error=discord", [borrar_est])
        uid = str(yo.get("id"))
        con_rol = c2 == 200 and bool(miembro) and DC["DISCORD_ROL_ID"] in (miembro.get("roles") or [])
        nombre = ((miembro or {}).get("nick") or yo.get("global_name") or yo.get("username") or "miembro")[:40]
        if not con_rol and not self._registrado(uid) and not leer_firma(self._cookie("cp_pago") or ""):
            log("sin pago previo", "discord:" + uid[-4:])
            return self._ir("../?error=sin_pago", [borrar_est])
        hasta = registrar(uid, "discord", nombre, (yo.get("username") or "")[:40], con_rol)
        _lista[uid] = (time.time(), hasta)
        if con_rol:
            ses = firmar({"uid": uid, "nombre": nombre, "via": "rol", "exp": int(time.time()) + SESION_H * 3600})
        elif hasta > time.time():
            ses = firmar({"uid": uid, "nombre": nombre, "via": "lista", "hasta": hasta, "exp": int(min(hasta, time.time() + SESION_H * 3600))})
        else:
            log("registrado pendiente", "discord:" + uid[-4:])
            pend = firmar({"uid": uid, "nombre": nombre, "exp": int(time.time()) + 7 * 86400})
            return self._ir("../?pendiente=1", [borrar_est, ("Set-Cookie", f"cp_pend={pend}; Path=/; Max-Age={7 * 86400}; HttpOnly; Secure; SameSite=Lax")])
        log("entró", "discord:" + uid[-4:])
        return self._ir("../", [borrar_est, self._set_cookie(ses, SESION_H * 3600),
                                ("Set-Cookie", "cp_pend=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax")])

    # ---------- POST
    def do_POST(self):  # noqa: N802
        p, _ = self._ruta()
        if p == "/admin/accion":
            return self._admin_accion()
        if p != "/tradier":
            return self._enviar(404, b"no", "text/plain")
        if not self._sesion():
            return self._json({"error": "Inicia sesión con Discord"}, 401)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 4096:
                return self._json({"error": "solicitud muy grande"}, 413)
            d = json.loads(self.rfile.read(n) or b"{}")
            token = (self.headers.get("X-Tradier-Token") or "").strip()
            env = d.get("env") if d.get("env") in TRADIER else "produccion"
            ruta, params = d.get("ruta") or "", d.get("params") or {}
            if not re.fullmatch(r"[A-Za-z0-9]{10,80}", token):
                return self._json({"error": "Falta el token de Tradier (conecta tu cuenta)"}, 400)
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

    def _admin_accion(self):
        if not self._es_admin() or self.headers.get("X-Admin") != "1":
            return self._json({"error": "solo admin"}, 403)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            d = json.loads(self.rfile.read(min(n, 4096)) or b"{}")
            uid, accion = str(d.get("uid") or ""), d.get("accion")
            if not re.fullmatch(r"[0-9]{5,25}|user_[A-Za-z0-9]{4,40}", uid):
                return self._json({"error": "usuario inválido"}, 400)
            ahora = int(time.time())
            with _dblock:
                c = db()
                try:
                    r = c.execute("SELECT activo_hasta FROM usuarios WHERE uid=?", (uid,)).fetchone()
                    if not r:
                        return self._json({"error": "no existe"}, 404)
                    if accion == "activar":
                        dias = int(d.get("dias") or 0)
                        if dias not in (1, 7, 30, 90, 365):
                            return self._json({"error": "días inválidos"}, 400)
                        base = max(ahora, int(r[0] or 0))          # si ya está activo, se suma
                        c.execute("UPDATE usuarios SET activo_hasta=? WHERE uid=?", (base + dias * 86400, uid))
                    elif accion == "desactivar":
                        c.execute("UPDATE usuarios SET activo_hasta=0 WHERE uid=?", (uid,))
                    elif accion == "nota":
                        c.execute("UPDATE usuarios SET nota=? WHERE uid=?", (str(d.get("nota") or "")[:300], uid))
                    else:
                        return self._json({"error": "acción inválida"}, 400)
                    c.commit()
                finally:
                    c.close()
            _lista.pop(uid, None)
            log("admin", accion, uid[-4:])
            return self._json({"ok": True})
        except Exception as e:  # noqa: BLE001
            log("admin", type(e).__name__)
            return self._json({"error": "error"}, 500)

    def log_message(self, *a):
        pass


def main():
    log(f"{VERSION} en :{PUERTO} · Discord {'listo' if DISCORD_LISTO else 'sin configurar (solo dentro del panel)'}"
        f" · Whop {'listo' if WHOP_LISTO else 'sin configurar'} (API key {'sí' if WH['WHOP_API_KEY'] else 'no'}, client secret {'sí' if WH['WHOP_CLIENT_SECRET'] else 'no, PKCE'})")
    ThreadingHTTPServer(("0.0.0.0", PUERTO), H).serve_forever()


if __name__ == "__main__":
    main()
