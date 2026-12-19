#!/usr/bin/env python3
"""Agenda diaria de trading v1: recordatorio por Telegram antes de abrir (lunes a viernes, sin feriados).
Solo sendMessage desde el contenedor lab (no lee claves, no toca Vigía). Costo $0, sin IA.
Uso: agenda.py enviar            -> lo llama el cron; envía una vez por día en la ventana hora..9:29 ET
     agenda.py prueba [AAAA-MM-DD] -> imprime el mensaje sin enviar"""
import os
import subprocess
import sys
import tomllib
from datetime import date, datetime
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
AQUI = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(AQUI, "agenda.toml")
ESTADO = "/var/lib/agenda-trading/ultimo.txt"
COMPOSE = "/opt/opciones/docker-compose.yml"
APERTURA = 9 * 60 + 30
DIAS = ["lun", "mar", "mie", "jue", "vie", "sab", "dom"]
DIAS_LARGO = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
ENVIAR = ("import os,sys,urllib.request,urllib.parse\n"
          "d=urllib.parse.urlencode({'chat_id':os.environ['TELEGRAM_CHAT_ID'],'text':sys.stdin.read()}).encode()\n"
          "try:\n urllib.request.urlopen('https://api.telegram.org/bot'+os.environ['TELEGRAM_BOT_TOKEN']+'/sendMessage',d,timeout=15).read()\n"
          "except Exception as e:\n sys.exit('telegram: '+type(e).__name__)\n")


def cargar(ruta=CONFIG):
    with open(ruta, "rb") as f:
        return tomllib.load(f)


def dia_habil(d, cfg):
    return d.weekday() < 5 and d.isoformat() not in set(cfg["mercado"]["feriados"])


def debe_enviar(ahora, cfg, ultimo):
    hh, mm = (int(x) for x in cfg["envio"]["hora"].split(":"))
    minutos = ahora.hour * 60 + ahora.minute
    hoy = ahora.date()
    return dia_habil(hoy, cfg) and hh * 60 + mm <= minutos < APERTURA and ultimo != hoy.isoformat()


def mensaje(d, cfg):
    r = cfg["reglas"]
    extra = cfg.get("dias", {}).get(DIAS[d.weekday()], "")
    partes = [f"📋 AGENDA DE TRADING — {DIAS_LARGO[d.weekday()]} {d.day}-{MESES[d.month - 1]}", "",
              "⏰ HORARIO", *r["horario"]]
    if extra:
        partes += ["", extra]
    partes += ["", "🚪 SALIDA", *r["salida"], "", "🛑 PARAR EL DÍA", *r["parar"], "",
               f"🎯 TICKERS: {r['tickers']}", f"🚫 Pausa: {r['pausa']}", "", f"Por qué: {r['por_que']}"]
    return "\n".join(partes)


def enviar(texto):
    p = subprocess.run(["docker", "compose", "-f", COMPOSE, "exec", "-T", "lab", "python", "-c", ENVIAR],
                       input=texto, capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError(f"no pude enviar a Telegram: {p.stderr.strip()[-200:]}")


def leer_ultimo():
    try:
        with open(ESTADO) as f:
            return f.read().strip()
    except OSError:
        return ""


def guardar_ultimo(dia):
    os.makedirs(os.path.dirname(ESTADO), exist_ok=True)
    with open(ESTADO, "w") as f:
        f.write(dia)


def main(args):
    cfg = cargar()
    if args and args[0] == "prueba":
        d = date.fromisoformat(args[1]) if len(args) > 1 else datetime.now(ET).date()
        print(mensaje(d, cfg))
        return 0
    if args and args[0] == "enviar":
        ahora = datetime.now(ET)
        if not debe_enviar(ahora, cfg, leer_ultimo()):
            return 0
        enviar(mensaje(ahora.date(), cfg))
        guardar_ultimo(ahora.date().isoformat())
        print(f"{ahora:%Y-%m-%d %H:%M} ET agenda enviada")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
