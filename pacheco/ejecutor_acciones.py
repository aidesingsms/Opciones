#!/usr/bin/env python3
"""Pacheco · ejecutor de acciones (corre en el host, servicio systemd pacheco-acciones).

Es lo ÚNICO que toca Docker. Lee pedidos de datos/cola/<id>.json (los escribe el contenedor
SOLO después de que tú confirmas), los valida OTRA VEZ con reglas.py y ejecuta una de tres
acciones: docker start | stop | restart sobre un servicio de la lista. Nunca "down", nunca
comandos libres. Escribe el resultado en datos/cola/<id>.res y deja un registro en acciones.jsonl.
"""
import json
import os
import re
import subprocess
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "app"))
import reglas  # noqa: E402

COLA = os.path.join(AQUI, "datos", "cola")
REGISTRO = os.path.join(AQUI, "datos", "acciones.jsonl")
PEDIDO = re.compile(r"^[0-9a-f]{8}\.json$")
MAX_EDAD_S = 120          # un pedido más viejo que esto se descarta
ESPERA_VERIFICAR_S = 3
RESULTADO_VIVE_S = 3600
VERBOS = {"iniciar": "iniciado", "parar": "detenido", "reiniciar": "reiniciado"}


def docker(*args, espera=60):
    r = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=espera)
    return r.returncode, (r.stdout + r.stderr).strip()[:200]


def corriendo(contenedor):
    codigo, salida = docker("inspect", "-f", "{{.State.Running}}", contenedor, espera=15)
    return codigo == 0 and salida == "true"


def ejecutar_docker(accion, contenedor):
    """Devuelve (ok, mensaje). Verifica el estado final, no solo el código de salida."""
    verbo = reglas.ACCIONES[accion]
    args = [verbo] if verbo == "start" else [verbo, "-t", "20"]
    codigo, salida = docker(*args, contenedor)
    if codigo != 0:
        return False, f"Docker falló: {salida}"
    time.sleep(ESPERA_VERIFICAR_S)
    quedo_arriba = corriendo(contenedor)
    if accion == "parar":
        return (not quedo_arriba), (f"{contenedor} detenido." if not quedo_arriba else f"{contenedor} sigue corriendo.")
    return quedo_arriba, (f"{contenedor} {VERBOS[accion]} y está corriendo." if quedo_arriba
                          else f"Se ejecutó pero {contenedor} no quedó corriendo: revísalo.")


def escribir_json(ruta, obj):
    tmp = ruta + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, ruta)


def registrar(entrada):
    entrada["t"] = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(REGISTRO, "a") as f:
        f.write(json.dumps(entrada, ensure_ascii=False) + "\n")


def decidir(pedido, ahora_epoch, ahora=None, ejecutar=None):
    """Lógica pura y probable: devuelve {ok, mensaje}."""
    try:
        accion, nombre, t = pedido["accion"], pedido["contenedor"], float(pedido["t"])
    except (KeyError, TypeError, ValueError):
        return {"ok": False, "mensaje": "Pedido mal formado."}
    if ahora_epoch - t > MAX_EDAD_S or t - ahora_epoch > 30:
        return {"ok": False, "mensaje": "El pedido caducó; pídelo de nuevo."}
    v = reglas.validar(accion, nombre, ahora)
    if not v["ok"] or v["contenedor"] != nombre:      # el nombre debe ser ya el exacto
        return {"ok": False, "mensaje": v["motivo"] or "Servicio no permitido."}
    ok, mensaje = (ejecutar or ejecutar_docker)(accion, v["contenedor"])   # se resuelve al llamar (así las pruebas pueden sustituirlo)
    return {"ok": ok, "mensaje": mensaje}


def procesar(ruta):
    nombre = os.path.basename(ruta)
    id_ = nombre[:-5]
    try:
        with open(ruta) as f:
            pedido = json.load(f)
    except (OSError, ValueError):
        pedido = None
    try:
        os.unlink(ruta)          # primero se borra: si algo se cae, NUNCA se repite una acción
    except OSError:
        pass
    resultado = decidir(pedido, time.time()) if isinstance(pedido, dict) else {"ok": False, "mensaje": "Pedido ilegible."}
    escribir_json(os.path.join(COLA, id_ + ".res"), resultado)
    registrar({"id": id_, "pedido": pedido, **resultado})


def limpiar_viejos():
    for n in os.listdir(COLA):
        ruta = os.path.join(COLA, n)
        if n.endswith((".res", ".tmp")) and time.time() - os.path.getmtime(ruta) > RESULTADO_VIVE_S:
            os.unlink(ruta)


def main():
    os.makedirs(COLA, exist_ok=True)
    print("pacheco-acciones: esperando pedidos en", COLA, flush=True)
    ultimo_aseo = 0.0
    while True:
        try:
            for n in sorted(os.listdir(COLA)):
                if PEDIDO.match(n):
                    procesar(os.path.join(COLA, n))
            if time.time() - ultimo_aseo > 600:
                limpiar_viejos(); ultimo_aseo = time.time()
        except Exception as e:  # noqa: BLE001 — el servicio no debe caerse; el error queda en el diario
            print("pacheco-acciones: error:", type(e).__name__, e, flush=True)
        time.sleep(1)


if __name__ == "__main__":
    main()
