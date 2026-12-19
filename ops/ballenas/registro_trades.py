#!/usr/bin/env python3
"""registro-trades v1 (19-dic-2026, pedido de Orlando).

Guarda TODAS las operaciones de BTC_USD de Crypto.com (la misma fuente que usa la
página del Narrador para el aviso de ballenas) para poder medir más adelante si las
entradas grandes sirven como filtro. Solo lee datos públicos sin clave. No envía
órdenes ni toca los bots.

Lo corre cron cada minuto: dentro del minuto consulta get-trades cada INTERVALO s
(trae las últimas 150) y escribe solo las nuevas.
Salida: /var/lib/registro-ballenas/trades-AAAA-MM-DD.csv.gz (día UTC)
columnas ts_ms, id, lado (buy/sell del que toma), precio, btc.
"""
import csv
import gzip
import io
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

CARPETA = Path("/var/lib/registro-ballenas")
ESTADO = CARPETA / "estado.json"
URL = "https://api.crypto.com/exchange/v1/public/get-trades?instrument_name=BTC_USD&count=150"
INTERVALO = 4          # s entre consultas (150 operaciones suelen cubrir 20-70 s)
DURACION = 54          # s de trabajo por corrida de cron (deja margen antes del minuto siguiente)
TIEMPO_ESPERA = 10
COLUMNAS = ["ts_ms", "id", "lado", "precio", "btc"]


def log(*a):
    print(datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def pedir():
    req = urllib.request.Request(URL, headers={"User-Agent": "registro-trades/1"})
    with urllib.request.urlopen(req, timeout=TIEMPO_ESPERA) as r:
        return json.load(r)["result"]["data"]


def nuevos(lote, estado):
    """Devuelve (operaciones nuevas en orden, hubo_hueco) y actualiza estado.

    estado = {"ult_id": id más alto ya guardado}. Se usa el id de la operación (d),
    que es único y creciente; el campo tn cambia de precisión según el nodo que responde.
    Hueco = el lote no llega hasta lo ya visto (pudieron perderse operaciones).
    """
    ult = int(estado.get("ult_id") or 0)
    lote = sorted(lote, key=lambda x: int(x["d"]))
    hueco = bool(ult) and bool(lote) and int(lote[0]["d"]) > ult   # el lote no incluye la última guardada
    out = [x for x in lote if int(x["d"]) > ult]
    if out:
        estado["ult_id"] = int(out[-1]["d"])
    return out, hueco


def guardar(ops, carpeta=CARPETA):
    por_dia = {}
    for x in ops:
        dia = datetime.fromtimestamp(int(x["t"]) / 1000, timezone.utc).strftime("%Y-%m-%d")
        por_dia.setdefault(dia, []).append(x)
    for dia, filas in por_dia.items():
        f = carpeta / f"trades-{dia}.csv.gz"
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        if not f.exists():
            w.writerow(COLUMNAS)
        for x in filas:
            w.writerow([x["t"], x["d"], x["s"].lower(), x["p"], x["q"]])
        with gzip.open(f, "at") as g:   # cada escritura agrega un bloque gzip; zcat y Python lo leen igual
            g.write(buf.getvalue())


def main():
    CARPETA.mkdir(parents=True, exist_ok=True)
    try:
        estado = json.loads(ESTADO.read_text())
        estado.setdefault("ult_id", 0)
    except (FileNotFoundError, ValueError):
        estado = {"ult_id": 0}
    fin = time.time() + DURACION
    total = huecos = errores = 0
    while time.time() < fin:
        try:
            ops, hueco = nuevos(pedir(), estado)
            guardar(ops)
            total += len(ops)
            huecos += hueco
        except Exception as e:  # noqa: BLE001 — se anota y se reintenta en la próxima consulta
            errores += 1
            log("error:", type(e).__name__, str(e)[:120])
        ESTADO.write_text(json.dumps(estado))
        time.sleep(INTERVALO)
    if huecos or errores:
        log(f"guardadas {total} · posibles huecos {huecos} · errores {errores}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
