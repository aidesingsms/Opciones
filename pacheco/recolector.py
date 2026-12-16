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
SSH_NARRADOR = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "narrador"]
# Script FIJO y de solo lectura (cat y ps): se ejecuta en el servidor del narrador; nada viene de fuera.
GUION_REMOTO = r"""cd /opt/polymarket
echo; echo "@@pm"; cat datos/bot_estado.json 2>/dev/null
echo; echo "@@kalshi"; cat kalshi/datos/kalshi_estado.json 2>/dev/null
echo; echo "@@pm_parar"; cat PARAR 2>/dev/null
echo; echo "@@kalshi_parar"; cat kalshi/PARAR 2>/dev/null
echo; echo "@@procesos"; ps -eo args | grep -E "[b]ot_pm.py|[b]ot_kalshi.py|[s]ombra.py" | cut -c1-100
"""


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


def _secciones(texto):
    partes, actual = {}, None
    for linea in texto.splitlines():
        if linea.startswith("@@"):
            actual = linea[2:].strip(); partes[actual] = []
        elif actual:
            partes[actual].append(linea)
    return {k: "\n".join(v).strip() for k, v in partes.items()}


def _json_o_vacio(texto):
    try:
        d = json.loads(texto)
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def _resumen_bot(estado, parar, corriendo):
    """Solo campos útiles para hablar de ellos; nada de configuración interna."""
    saldo = estado.get("saldo")
    if isinstance(saldo, dict):
        saldo = saldo.get("cash")
    base = {"corriendo": corriendo, "parar": limpiar(parar) if parar else None, "modo": estado.get("modo"),
            "parado_por_el_bot": estado.get("parado"), "saldo": saldo, "pnl_hoy": estado.get("pnl_hoy"),
            "en_juego": estado.get("en_juego"), "ultimo": limpiar(str(estado.get("ultimo", ""))) or None,
            "segundos_desde_latido": round(time.time() - estado["ts"] / 1000) if estado.get("ts") else None}
    freno = estado.get("freno") or estado.get("v5")
    if isinstance(freno, dict):
        base["freno"] = {k: freno.get(k) for k in ("enviadas", "llenadas", "ganadas", "acierto", "pnl")}
    return base


def bots_reales():
    """Estado de solo lectura de los bots de Polymarket y Kalshi (servidor del narrador)."""
    try:
        r = subprocess.run(SSH_NARRADOR + ["bash", "-s"], input=GUION_REMOTO, capture_output=True, text=True, timeout=20)
    except (subprocess.SubprocessError, OSError):
        return {"alcanzable": False}
    if r.returncode != 0:
        return {"alcanzable": False}
    sec = _secciones(r.stdout)
    procs = sec.get("procesos", "")
    return {"alcanzable": True,
            "polymarket": _resumen_bot(_json_o_vacio(sec.get("pm", "")), sec.get("pm_parar", ""), "bot_pm.py" in procs),
            "kalshi": _resumen_bot(_json_o_vacio(sec.get("kalshi", "")), sec.get("kalshi_parar", ""), "bot_kalshi.py" in procs),
            "narrador_sombra_corriendo": "sombra.py" in procs}


def mercado():
    ahora = datetime.now(ET)
    minutos = ahora.hour * 60 + ahora.minute
    abierto = ahora.weekday() < 5 and 9 * 60 + 30 <= minutos < 16 * 60  # sin feriados
    return {"abierto": abierto, "hora_et": ahora.strftime("%H:%M")}


def main():
    datos = {"ts": int(time.time()), "host": host(), "mercado": mercado(),
             "contenedores": contenedores(), "tmux": tmux(), "bots_reales": bots_reales()}
    tmp = SALIDA + ".tmp"
    with open(tmp, "w") as f:
        json.dump(datos, f, ensure_ascii=False)
    os.replace(tmp, SALIDA)


if __name__ == "__main__":
    main()
