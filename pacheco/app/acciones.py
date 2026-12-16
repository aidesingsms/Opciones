"""Pacheco · acciones (lado del contenedor, Fase 2).

El modelo solo puede PROPONER. Aquí se guarda la propuesta pendiente (una a la vez, 90 s, un solo uso)
y solo cuando tú confirmas se deja un pedido en la cola, que el ejecutor del host valida y ejecuta.
"""
import json
import os
import secrets
import threading
import time

import pc
import reglas

COLA = os.environ.get("COLA_DIR", "/datos/cola")
VIGENCIA_S = 90
ESPERA_RESULTADO_S = 75
ESPERA_PC_S = 60
VIAS = {"toque", "voz"}
_pendiente = {}                       # id -> propuesta (una sola a la vez)
_lock = threading.Lock()


def proponer(accion, servicio, ahora=None):
    v = reglas.validar(accion, servicio, ahora)
    if not v["ok"]:
        return {"error": v["motivo"]}
    id_ = secrets.token_hex(4)
    p = {"id": id_, "accion": accion, "contenedor": v["contenedor"], "nivel": v["nivel"],
         "hasta": time.time() + VIGENCIA_S}
    with _lock:
        _pendiente.clear()            # una propuesta nueva reemplaza a la anterior
        _pendiente[id_] = p
    return {"pendiente": True, "id": id_, "accion": accion, "servicio": v["contenedor"], "nivel": v["nivel"],
            "expira_s": VIGENCIA_S, "texto": f"{accion} {v['contenedor']}"}


def proponer_pc(accion, nombre):
    """Fase 3: propone una acción en el PC de Orlando (abrir un programa de su lista o una captura)."""
    v = pc.validar(accion, nombre)
    if not v["ok"]:
        return {"error": v["motivo"]}
    id_ = secrets.token_hex(4)
    texto = "captura de pantalla del PC" if accion == "captura" else f"abrir {v['nombre']} en el PC"
    p = {"id": id_, "tipo": "pc", "accion": accion, "contenedor": v["nombre"], "nivel": v["nivel"], "hasta": time.time() + VIGENCIA_S}
    with _lock:
        _pendiente.clear()
        _pendiente[id_] = p
    return {"pendiente": True, "id": id_, "accion": accion, "servicio": v["nombre"] or "PC", "nivel": v["nivel"],
            "expira_s": VIGENCIA_S, "texto": texto}


def _confirmar_pc(p):
    v = pc.validar(p["accion"], p["contenedor"])               # el PC pudo apagarse mientras decidías
    if not v["ok"]:
        return {"ok": False, "mensaje": v["motivo"]}
    res = pc.esperar_resultado(pc.encolar(p["accion"], v["nombre"]), ESPERA_PC_S)
    return {"ok": res["ok"], "mensaje": res["mensaje"], **({"imagen": res["imagen"]} if res.get("imagen") else {})}


def cancelar_todo():
    with _lock:
        _pendiente.clear()


def cancelar(id_):
    with _lock:
        return _pendiente.pop(id_, None) is not None


def _esperar_resultado(id_):
    ruta = os.path.join(COLA, id_ + ".res")
    limite = time.time() + ESPERA_RESULTADO_S
    while time.time() < limite:
        try:
            with open(ruta) as f:
                res = json.load(f)
            os.unlink(ruta)
            return res
        except (OSError, ValueError):
            time.sleep(0.5)
    return {"ok": False, "mensaje": "No recibí respuesta del ejecutor a tiempo. Revisa el estado."}


def confirmar(id_, via, ahora=None):
    """Devuelve {ok, mensaje}. Los críticos solo se confirman con el botón (via='toque')."""
    if via not in VIAS:
        return {"ok": False, "mensaje": "Vía de confirmación inválida."}
    with _lock:
        p = _pendiente.get(id_)
        if p is None or time.time() > p["hasta"]:
            _pendiente.pop(id_, None)
            return {"ok": False, "mensaje": "Esa confirmación caducó o ya no existe. Pídemelo otra vez."}
        if p["nivel"] == "critico" and via != "toque":
            return {"ok": False, "mensaje": "Es una acción crítica: confírmala con el botón en pantalla."}
        del _pendiente[id_]           # de un solo uso
    if p.get("tipo") == "pc":
        return _confirmar_pc(p)
    v = reglas.validar(p["accion"], p["contenedor"], ahora)   # la hora pudo cambiar mientras decidías
    if not v["ok"]:
        return {"ok": False, "mensaje": v["motivo"]}
    os.makedirs(COLA, exist_ok=True)
    ruta = os.path.join(COLA, id_ + ".json")
    with open(ruta + ".tmp", "w") as f:
        json.dump({"id": id_, "accion": p["accion"], "contenedor": p["contenedor"], "t": time.time(), "via": via}, f)
    os.replace(ruta + ".tmp", ruta)
    return _esperar_resultado(id_)
