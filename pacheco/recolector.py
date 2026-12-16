#!/usr/bin/env python3
"""Pacheco · recolector de estado (corre en el host, solo lectura).

Cada minuto (cron) escribe pacheco/datos/estado.json con: contenedores, sesiones tmux,
carga/RAM/disco y si el mercado está abierto. Así el contenedor de Pacheco no necesita
el socket de Docker. No cambia nada del sistema. Los logs salen con claves tapadas.
"""
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from zoneinfo import ZoneInfo

SALIDA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "estado.json")
LINEAS_LOG = 8
MAX_LINEA = 220
SECRETO = re.compile(r"(bot\d+:[\w-]+|[A-Za-z0-9_\-]{32,}|(?i:(token|password|passwd|secret|key|clave)\s*[=:]\s*\S+))")
ET = ZoneInfo("America/New_York")


def correr(cmd, espera=10):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=espera)
        return (r.stdout + r.stderr).strip()
    except (subprocess.SubprocessError, OSError) as e:
        return f"(error: {type(e).__name__})"


def limpiar(linea):
    return SECRETO.sub("***", linea)[:MAX_LINEA]


def contenedores():
    salida = correr(["docker", "ps", "-a", "--format", "{{json .}}"], 20)
    lista = []
    for fila in salida.splitlines():
        try:
            c = json.loads(fila)
        except ValueError:
            continue
        estado = c.get("Status", "")
        sano = c.get("State") == "running" and "unhealthy" not in estado
        logs = correr(["docker", "logs", "--tail", str(LINEAS_LOG), c["Names"]]).splitlines()
        lista.append({"nombre": c["Names"], "estado": estado, "sano": sano,
                      "logs": [limpiar(x) for x in logs]})
    return sorted(lista, key=lambda c: (c["sano"], c["nombre"]))


def tmux():
    salida = correr(["tmux", "ls"])
    return [x.split(":")[0] for x in salida.splitlines() if ":" in x and "no server" not in x]


def host():
    meminfo = {}
    with open("/proc/meminfo") as f:
        for fila in f:
            k, v = fila.split(":")
            meminfo[k] = int(v.split()[0])
    disco = shutil.disk_usage("/")
    return {"carga": [round(x, 2) for x in os.getloadavg()],
            "ram_libre_mb": meminfo["MemAvailable"] // 1024,
            "disco_pct": round(disco.used * 100 / disco.total)}


def mercado():
    ahora = datetime.now(ET)
    minutos = ahora.hour * 60 + ahora.minute
    abierto = ahora.weekday() < 5 and 9 * 60 + 30 <= minutos < 16 * 60  # sin feriados
    return {"abierto": abierto, "hora_et": ahora.strftime("%H:%M")}


def main():
    datos = {"ts": int(time.time()), "host": host(), "mercado": mercado(),
             "contenedores": contenedores(), "tmux": tmux()}
    tmp = SALIDA + ".tmp"
    with open(tmp, "w") as f:
        json.dump(datos, f, ensure_ascii=False)
    os.replace(tmp, SALIDA)


if __name__ == "__main__":
    main()
