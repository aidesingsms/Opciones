"""Pacheco · PC de Orlando (Fase 3, lado del servidor).

El PC se conecta HACIA el VPS (no se abre ningún puerto). Aquí viven:
  - el emparejamiento: el PC pide un código de 6 cifras, Orlando lo aprueba en Pacheco y solo
    entonces se crea el token (se guarda su hash; el token en claro solo viaja una vez al PC);
  - el latido (estado del PC) y la cola de tareas, que el PC recoge con long-polling;
  - las capturas de pantalla que el PC devuelve.
El servidor NUNCA envía rutas ni comandos: solo "abrir <nombre>" o "captura". Qué significa cada
nombre lo decide el archivo config.json del propio PC.
"""
import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

import reglas

DIR = os.environ.get("PC_DIR", "/datos/pc")
ACCIONES_PC = {"abrir", "captura"}
VIGENCIA_EMPAREJAR_S = 300
MAX_EMPAREJAR_POR_HORA = 6
EN_LINEA_S = 90                  # sin latido más tiempo que esto = apagado o sin conexión
ESPERA_MAX_S = 25
VIGENCIA_TAREA_S = 90
MAX_IMAGEN_B = 2_500_000
MAX_CAPTURAS = 10
MAX_FALLOS_POR_MIN = 30
ID_TAREA = re.compile(r"^[0-9a-f]{8}$")
ARCHIVO_CAPTURA = re.compile(r"^[0-9a-f]{8}\.jpg$")
NOMBRE_PC = re.compile(r"[^A-Za-z0-9 _\-]")

_c = threading.Condition()
_emp = None                      # emparejamiento en curso
_emp_intentos = []
_estado = {"t": 0.0, "datos": {}}
_cola = []
_resultados = {}
_fallos = []


def _archivo(nombre):
    return os.path.join(DIR, nombre)


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


# ------------------------------------------------------------------ emparejamiento
def iniciar_emparejado(nombre):
    """Devuelve {id, codigo, expira_s} o None si se pidieron demasiados en la última hora."""
    nombre = NOMBRE_PC.sub("", str(nombre or ""))[:30].strip() or "PC"
    global _emp
    with _c:
        ahora = time.time()
        _emp_intentos[:] = [t for t in _emp_intentos if ahora - t < 3600]
        if len(_emp_intentos) >= MAX_EMPAREJAR_POR_HORA:
            return None
        _emp_intentos.append(ahora)
        _emp = {"id": secrets.token_hex(16), "codigo": f"{secrets.randbelow(10 ** 6):06d}", "nombre": nombre,
                "t": ahora, "estado": "pendiente", "token": None}
        return {"id": _emp["id"], "codigo": _emp["codigo"], "expira_s": VIGENCIA_EMPAREJAR_S}


def _vigente(e):
    return e is not None and time.time() - e["t"] < VIGENCIA_EMPAREJAR_S


def estado_emparejado(id_):
    """Lo consulta el PC. El token sale UNA sola vez, al aprobarse."""
    global _emp
    with _c:
        e = _emp
        if e is None or not isinstance(id_, str) or not hmac.compare_digest(e["id"], id_):
            return {"estado": "desconocido"}
        if not _vigente(e):
            _emp = None
            return {"estado": "caducado"}
        if e["estado"] == "aprobado":
            token, _emp = e["token"], None
            return {"estado": "aprobado", "token": token}
        if e["estado"] == "rechazado":
            _emp = None
        return {"estado": e["estado"]}


def pendiente_para_ui():
    with _c:
        if _vigente(_emp) and _emp["estado"] == "pendiente":
            return {"codigo": _emp["codigo"], "nombre": _emp["nombre"],
                    "expira_s": int(VIGENCIA_EMPAREJAR_S - (time.time() - _emp["t"]))}
    return None


def aprobar(codigo):
    """Orlando aprueba el emparejamiento que está viendo (el código debe coincidir)."""
    with _c:
        if not (_vigente(_emp) and _emp["estado"] == "pendiente" and isinstance(codigo, str)
                and hmac.compare_digest(_emp["codigo"], codigo)):
            return False
        token = secrets.token_urlsafe(32)
        os.makedirs(DIR, exist_ok=True)
        ruta = _archivo("emparejado.json")
        with open(ruta + ".tmp", "w") as f:
            f.write('{"hash": "%s", "nombre": "%s", "desde": %d}' % (_hash(token), _emp["nombre"], time.time()))
        os.replace(ruta + ".tmp", ruta)
        os.chmod(ruta, 0o600)
        _emp.update(estado="aprobado", token=token)
        _estado.update(t=0.0, datos={})          # un PC nuevo: se descarta el estado del anterior
        return True


def rechazar(codigo):
    with _c:
        if _vigente(_emp) and isinstance(codigo, str) and hmac.compare_digest(_emp["codigo"], codigo):
            _emp["estado"] = "rechazado"
            return True
    return False


def _hash_guardado():
    try:
        with open(_archivo("emparejado.json")) as f:
            return json.load(f).get("hash")
    except (OSError, ValueError):
        return None


def emparejado():
    return _hash_guardado() is not None


def autorizado(cabecera):
    """Valida 'Authorization: Bearer <token>' contra el hash guardado. Limita los intentos fallidos."""
    with _c:
        ahora = time.time()
        _fallos[:] = [t for t in _fallos if ahora - t < 60]
        if len(_fallos) >= MAX_FALLOS_POR_MIN:
            return False
    guardado = _hash_guardado()
    ok = False
    if guardado and isinstance(cabecera, str) and cabecera.startswith("Bearer "):
        ok = hmac.compare_digest(_hash(cabecera[7:].strip()), guardado)
    if not ok:
        with _c:
            _fallos.append(time.time())
    return ok


# ------------------------------------------------------------------ latido y estado
def _txt(v, n):
    return str(v)[:n] if isinstance(v, (str, int, float)) and not isinstance(v, bool) else None


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def limpiar_latido(d):
    """Se queda solo con campos conocidos, con tipos y largos acotados."""
    d = d if isinstance(d, dict) else {}
    gpu = d.get("gpu") if isinstance(d.get("gpu"), dict) else None
    cat = d.get("catalogo") if isinstance(d.get("catalogo"), list) else []
    procs = d.get("procesos") if isinstance(d.get("procesos"), list) else []
    return {"nombre": _txt(d.get("nombre"), 40), "so": _txt(d.get("so"), 40), "version": _txt(d.get("version"), 20),
            "uptime_s": _num(d.get("uptime_s")), "cpu_pct": _num(d.get("cpu_pct")), "ram_pct": _num(d.get("ram_pct")),
            "ram_libre_mb": _num(d.get("ram_libre_mb")), "disco_pct": _num(d.get("disco_pct")),
            "gpu": {k: _num(gpu.get(k)) for k in ("util_pct", "mem_usada_mb", "mem_total_mb", "temp_c")} if gpu else None,
            "ventana": _txt(d.get("ventana"), 80),
            "procesos": [_txt(p, 40) for p in procs[:5] if isinstance(p, str)],
            "catalogo": [{"nombre": _txt(c.get("nombre"), 40), "descripcion": _txt(c.get("descripcion"), 80) or ""}
                         for c in cat[:30] if isinstance(c, dict) and _txt(c.get("nombre"), 40)]}


def latido(datos):
    with _c:
        _estado.update(t=time.time(), datos=limpiar_latido(datos))


def estado_pc():
    with _c:
        edad = time.time() - _estado["t"] if _estado["t"] else None
        datos = dict(_estado["datos"])
    en_linea = edad is not None and edad < EN_LINEA_S
    if not emparejado():
        return {"emparejado": False, "en_linea": False}
    base = {"emparejado": True, "en_linea": en_linea, "visto_hace_s": None if edad is None else int(edad)}
    if en_linea:
        base.update({k: v for k, v in datos.items() if k != "catalogo"})
        base["programas_permitidos"] = [c["nombre"] for c in datos.get("catalogo", [])]
    return base


def catalogo():
    with _c:
        return list(_estado["datos"].get("catalogo", []))


# ------------------------------------------------------------------ tareas
def validar(accion, nombre):
    """Devuelve {ok, accion, nombre, nivel, motivo}. Mismo estilo que reglas.validar."""
    if accion not in ACCIONES_PC:
        return {"ok": False, "motivo": "En el PC solo puedo abrir un programa de tu lista o tomar una captura."}
    est = estado_pc()
    if not est["emparejado"]:
        return {"ok": False, "motivo": "El PC todavía no está emparejado con Pacheco."}
    if not est["en_linea"]:
        return {"ok": False, "motivo": "El PC está apagado o sin conexión."}
    if accion == "captura":
        return {"ok": True, "accion": accion, "nombre": "", "nivel": "normal", "motivo": ""}
    n = reglas.normalizar(nombre)
    nombres = {reglas.normalizar(c["nombre"]): c["nombre"] for c in catalogo()}
    if n in nombres:
        return {"ok": True, "accion": accion, "nombre": nombres[n], "nivel": "normal", "motivo": ""}
    cercanos = sorted(v for k, v in nombres.items() if n and n in k)
    if len(cercanos) == 1:
        return {"ok": True, "accion": accion, "nombre": cercanos[0], "nivel": "normal", "motivo": ""}
    if cercanos:
        return {"ok": False, "motivo": "Hay varios parecidos: " + ", ".join(cercanos) + ". ¿Cuál?"}
    return {"ok": False, "motivo": "No tengo ese programa en tu lista: " + (", ".join(nombres.values()) or "la lista está vacía") + "."}


def encolar(accion, nombre):
    id_ = secrets.token_hex(4)
    with _c:
        _cola.append({"id": id_, "accion": accion, "nombre": nombre, "t": time.time()})
        _c.notify_all()
    return id_


def siguiente(espera_s):
    """Long-polling del PC: devuelve la tarea más vieja o None tras 'espera_s' segundos."""
    limite = time.time() + max(0, min(float(espera_s), ESPERA_MAX_S))
    with _c:
        while True:
            _cola[:] = [t for t in _cola if time.time() - t["t"] < VIGENCIA_TAREA_S]
            if _cola:
                t = _cola.pop(0)
                return {k: t[k] for k in ("id", "accion", "nombre")}
            resto = limite - time.time()
            if resto <= 0:
                return None
            _c.wait(resto)


def _guardar_captura(id_, b64):
    try:
        datos = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError, TypeError):
        return None
    if not 100 < len(datos) <= MAX_IMAGEN_B or datos[:3] != b"\xff\xd8\xff":     # debe ser un JPEG
        return None
    carpeta = _archivo("capturas")
    os.makedirs(carpeta, exist_ok=True)
    with open(os.path.join(carpeta, id_ + ".jpg"), "wb") as f:
        f.write(datos)
    viejas = sorted((os.path.getmtime(os.path.join(carpeta, n)), n) for n in os.listdir(carpeta) if ARCHIVO_CAPTURA.match(n))
    for _, n in viejas[:-MAX_CAPTURAS]:
        os.unlink(os.path.join(carpeta, n))
    return f"pc/captura/{id_}.jpg"


def resultado(id_, ok, mensaje, imagen_b64=None):
    if not isinstance(id_, str) or not ID_TAREA.match(id_):
        return False
    res = {"ok": bool(ok), "mensaje": _txt(mensaje, 200) or ""}
    if imagen_b64:
        ruta = _guardar_captura(id_, imagen_b64)
        if ruta is None:
            res.update(ok=False, mensaje="La captura llegó dañada o demasiado grande.")
        else:
            res["imagen"] = ruta
    with _c:
        _resultados[id_] = res
        _c.notify_all()
    return True


def esperar_resultado(id_, espera_s):
    limite = time.time() + espera_s
    with _c:
        while id_ not in _resultados:
            resto = limite - time.time()
            if resto <= 0:
                return {"ok": False, "mensaje": "El PC no respondió a tiempo."}
            _c.wait(resto)
        return _resultados.pop(id_)


def ruta_captura(archivo):
    return os.path.join(_archivo("capturas"), archivo) if isinstance(archivo, str) and ARCHIVO_CAPTURA.match(archivo) else None
