#!/usr/bin/env python3
"""ruptura-btc v1: avisa por Telegram cuando BTC rompe el rango de 4 h con mucho volumen (velas de 5 min de Coinbase).
Solo avisa: no envía órdenes ni toca los bots. Usa sendMessage desde el contenedor lab (no lee claves). Costo $0, sin IA.
Guarda cada caso en casos.csv y, 2 h después, anota qué hizo el precio.
Uso: ruptura_btc.py revisar -> lo llama el cron cada 5 min
     ruptura_btc.py prueba  -> muestra las rupturas de las últimas ~20 h sin enviar ni guardar"""
import csv
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
URL = "https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=300"
DIR = "/var/lib/ruptura-btc"
ESTADO = os.path.join(DIR, "estado.json")
CASOS = os.path.join(DIR, "casos.csv")
COMPOSE = "/opt/opciones/docker-compose.yml"
VELA = 300                 # s por vela
RANGO = 48                 # velas del rango (4 h)
VELAS_VOL = 24             # velas para el volumen normal (2 h, mediana)
VOL_MIN = 8.0              # veces el volumen normal
PAUSA = 2 * 3600           # s sin repetir aviso en la misma dirección
MAX_ATRASO = 15 * 60       # s: una ruptura más vieja ya no se avisa
ESPERA_CIERRE = 10         # s para que Coinbase publique la vela cerrada
SEGUIMIENTO = 24           # velas que se siguen después del aviso (2 h)
CAMPOS = ["hora_et", "cierre_ts", "direccion", "precio", "nivel", "vol_x", "stop", "riesgo_pct",
          "ret_30m", "ret_1h", "ret_2h", "max_favor", "max_contra"]
ENVIAR = ("import os,sys,urllib.request,urllib.parse\n"
          "d=urllib.parse.urlencode({'chat_id':os.environ['TELEGRAM_CHAT_ID'],'text':sys.stdin.read()}).encode()\n"
          "try:\n urllib.request.urlopen('https://api.telegram.org/bot'+os.environ['TELEGRAM_BOT_TOKEN']+'/sendMessage',d,timeout=15).read()\n"
          "except Exception as e:\n sys.exit('telegram: '+type(e).__name__)\n")


def ordenar(filas, ahora):
    """Respuesta de Coinbase [t, low, high, open, close, vol] -> velas cerradas en orden de tiempo."""
    if not isinstance(filas, list) or not filas:
        raise ValueError("Coinbase no devolvió velas")
    velas = [dict(zip("tlhocv", (int(f[0]), *map(float, f[1:6])))) for f in filas]
    return sorted((v for v in velas if v["t"] + VELA <= ahora), key=lambda v: v["t"])


def bajar(ahora):
    pedido = urllib.request.Request(URL, headers={"User-Agent": "ruptura-btc"})
    with urllib.request.urlopen(pedido, timeout=20) as r:
        return ordenar(json.load(r), ahora)


def detectar(velas, i):
    """Ruptura en la vela i, o None. Misma regla que el estudio del 22-dic-2026."""
    if i < RANGO:
        return None
    previas, v = velas[i - RANGO:i], velas[i]
    normal = statistics.median(p["v"] for p in previas[-VELAS_VOL:])
    if normal <= 0 or v["v"] < VOL_MIN * normal:
        return None
    techo, piso = max(p["h"] for p in previas), min(p["l"] for p in previas)
    if v["c"] > techo:
        direccion, nivel, stop = "ARRIBA", techo, v["l"]
    elif v["c"] < piso:
        direccion, nivel, stop = "ABAJO", piso, v["h"]
    else:
        return None
    return {"cierre_ts": v["t"] + VELA, "direccion": direccion, "precio": v["c"], "nivel": nivel,
            "vol_x": round(v["v"] / normal, 1), "stop": stop,
            "riesgo_pct": round(abs(v["c"] - stop) / v["c"] * 100, 2)}


def nuevas(velas, estado, ahora):
    """Rupturas sin avisar, recientes y fuera de la pausa de su dirección."""
    avisos, ultimos = [], dict(estado.get("ultimos", {}))
    for i, v in enumerate(velas):
        cierre = v["t"] + VELA
        if cierre <= estado.get("visto", 0) or ahora - cierre > MAX_ATRASO:
            continue
        s = detectar(velas, i)
        if s and cierre - ultimos.get(s["direccion"], 0) >= PAUSA:
            ultimos[s["direccion"]] = cierre
            avisos.append(s)
    return avisos


def resultado(caso, velas):
    """Qué hizo el precio en las 2 h siguientes (en % a favor de la ruptura), o None si aún no se sabe."""
    ts, precio = int(caso["cierre_ts"]), float(caso["precio"])
    signo = 1 if caso["direccion"] == "ARRIBA" else -1
    sig = [v for v in velas if ts <= v["t"] < ts + SEGUIMIENTO * VELA]
    if len(sig) < SEGUIMIENTO:
        return None

    def pct(p):
        return round(signo * (p / precio - 1) * 100, 2)
    extremos = [pct(v[k]) for v in sig for k in "hl"]
    return {"ret_30m": pct(sig[5]["c"]), "ret_1h": pct(sig[11]["c"]), "ret_2h": pct(sig[-1]["c"]),
            "max_favor": max(extremos), "max_contra": min(extremos)}


def hora(ts):
    return datetime.fromtimestamp(ts, ET)


def mensaje(s):
    arriba = s["direccion"] == "ARRIBA"
    return (f"{'🟢⬆️' if arriba else '🔴⬇️'} BTC ROMPIÓ {s['direccion']} el rango de 4 h\n"
            f"{hora(s['cierre_ts']):%H:%M} ET · precio {s['precio']:,.0f} · volumen {s['vol_x']:.0f}x lo normal\n\n"
            f"Nivel roto ({'máximo' if arriba else 'mínimo'} de 4 h): {s['nivel']:,.0f}\n"
            f"Otro extremo de la vela: {s['stop']:,.0f} (a {s['riesgo_pct']:.1f} %)\n\n"
            "⚠️ Es un aviso, no una señal de entrada: en 187 días, entrar siempre perdió en unas 7 de cada 10. Mira la gráfica.")


def enviar(texto):
    p = subprocess.run(["docker", "compose", "-f", COMPOSE, "exec", "-T", "lab", "python", "-c", ENVIAR],
                       input=texto, capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError(f"no pude enviar a Telegram: {p.stderr.strip()[-200:]}")


def leer_estado():
    try:
        with open(ESTADO) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def reemplazar(ruta, escribir):
    """Escribe en un temporal y lo cambia de una vez, para no dejar archivos a medias."""
    os.makedirs(DIR, exist_ok=True)
    with open(ruta + ".tmp", "w", newline="") as f:
        escribir(f)
    os.replace(ruta + ".tmp", ruta)


def leer_casos():
    try:
        with open(CASOS, newline="") as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []


def guardar_casos(casos):
    def escribir(f):
        w = csv.DictWriter(f, CAMPOS, restval="")
        w.writeheader()
        w.writerows(casos)
    reemplazar(CASOS, escribir)


def revisar():
    time.sleep(ESPERA_CIERRE)
    ahora = time.time()
    velas, estado = bajar(ahora), leer_estado()
    for s in nuevas(velas, estado, ahora):
        enviar(mensaje(s))   # si falla, el estado no avanza y se reintenta en 5 min
        estado = {"visto": s["cierre_ts"], "ultimos": {**estado.get("ultimos", {}), s["direccion"]: s["cierre_ts"]}}
        reemplazar(ESTADO, lambda f, e=estado: json.dump(e, f))
        guardar_casos(leer_casos() + [{"hora_et": f"{hora(s['cierre_ts']):%Y-%m-%d %H:%M}", **s}])
        print(f"{hora(ahora):%Y-%m-%d %H:%M} ET aviso {s['direccion']} {s['precio']:.0f} x{s['vol_x']}")
    if velas:
        estado = {**estado, "visto": max(estado.get("visto", 0), velas[-1]["t"] + VELA)}
        reemplazar(ESTADO, lambda f: json.dump(estado, f))
    casos = leer_casos()
    completos = [c if c["ret_2h"] else {**c, **(resultado(c, velas) or {})} for c in casos]
    if completos != casos:
        guardar_casos(completos)


def prueba():
    velas = bajar(time.time())
    halladas = [s for i in range(len(velas)) if (s := detectar(velas, i))]
    print(f"{len(velas)} velas cerradas, última {hora(velas[-1]['t'] + VELA):%Y-%m-%d %H:%M} ET, {len(halladas)} rupturas")
    for s in halladas:
        print("\n" + mensaje(s) + f"\n-> 2 h después: {resultado(s, velas)}")


def main(args):
    accion = {"revisar": revisar, "prueba": prueba}.get(args[0] if args else "")
    if not accion:
        print(__doc__)
        return 1
    try:
        accion()
    except Exception as e:   # queda en el log del cron con hora
        print(f"{datetime.now(ET):%Y-%m-%d %H:%M} ET ERROR {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
