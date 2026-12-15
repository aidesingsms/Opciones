"""¿Funciona en BTC el patrón del radar (ruptura con Bollinger + volumen + 2.ª vela) con la salida de Orlando?
Mismas reglas que radar.calcular (rango 10, BB 15/2, vol ≥1.5×, ruptura 0.5–1 ATR, EMAs 9/21/50 + VWAP del día UTC,
sin order block contrario a <0.75 ATR, 2.ª vela ≥0.3 ATR), pero 24/7. Salidas:
  v2 (radar actual): entrada al cierre de la 2.ª vela, stop en el extremo de esa vela, salida en la 1.ª vela contraria o 30 min
  v1 (anterior): objetivo +1.5 ATR / stop −1 ATR desde la ruptura / 30 min
Costos de un perpetuo por operación (ida y vuelta): maker 0.04 %, taker+deslizamiento 0.12 %. Solo lectura.
Uso: python3 btc_bollinger.py velas_1m.csv [minutos_por_vela]
"""
import csv
import random
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, "/opt/opciones/radar/app")
import radar as R  # noqa: E402

ET = ZoneInfo("America/New_York")
COSTOS = {"maker 0.04 %": 0.0004, "taker 0.12 %": 0.0012}


def cargar(ruta):
    return [(int(f["t"]), float(f["o"]), float(f["h"]), float(f["l"]), float(f["c"]), float(f["v"])) for f in csv.DictReader(open(ruta))]


def velas(m1, tf):
    out, cur = [], None
    for t, o, h, l, c, v in m1:
        k = t // (tf * 60) * tf * 60
        if cur and cur["t"] == k:
            cur["h"], cur["l"], cur["c"], cur["v"] = max(cur["h"], h), min(cur["l"], l), c, cur["v"] + v
        else:
            et = datetime.fromtimestamp(k, ET)
            cur = {"t": k, "o": o, "h": h, "l": l, "c": c, "v": v, "dia": datetime.fromtimestamp(k, timezone.utc).strftime("%Y-%m-%d"),
                   "m": et.hour * 60 + et.minute, "wd": et.weekday()}
            out.append(cur)
    return out


def sesion(b):
    m, wd = b["m"], b["wd"]
    if (wd == 4 and m >= 1020) or wd == 5 or (wd == 6 and m < 1140):
        return "fin de semana"
    if 570 <= m < 960:
        return "EE. UU. 9:30–16:00"
    if 180 <= m < 570:
        return "Londres 3:00–9:30"
    return "Asia / noche"


def salida(s, B, j, idx_m1, m1, tf, regla, d):
    """d: dirección con la que se opera (permite la prueba al azar)."""
    paso, lim = tf * 60, max(1, 30 // tf)
    ent, atr = B[j]["c"], s["atr"]
    if regla == "v2":
        stop = B[j]["l"] if d == 1 else B[j]["h"]
        if (ent - stop) * d <= 0:          # al azar puede quedar del lado equivocado: stop a 1 ATR
            stop = ent - d * atr
        obj = None
    else:
        stop = s["precio"] - d * atr
        obj = s["precio"] + d * 1.5 * atr
    for k in range(j + 1, min(j + 1 + lim, len(B))):
        b = B[k]
        a0 = idx_m1.get(b["t"], 0)
        for t, o, h, l, c, v in m1[a0:a0 + tf]:
            if t >= b["t"] + paso:
                break
            if (l <= stop) if d == 1 else (h >= stop):
                return stop, "stop"
            if obj is not None and ((h >= obj) if d == 1 else (l <= obj)):
                return obj, "objetivo"
        if regla == "v2" and ((b["c"] < b["o"]) if d == 1 else (b["c"] > b["o"])):
            return b["c"], "vela contraria"
    k = min(j + lim, len(B) - 1)
    return B[k]["c"], "tiempo"


def main():
    m1 = cargar(sys.argv[1])
    tf = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    B = velas(m1, tf)
    idx_m1 = {}
    for i, x in enumerate(m1):
        idx_m1.setdefault(x[0] // (tf * 60) * tf * 60, i)
    p = dict(R.cfg())
    p.update(ventana_ini="00:00", ventana_fin="24:00", saltar_muerta=False)
    sen, _ = R.calcular(B, p, time.time())
    pos = {b["t"]: i for i, b in enumerate(B)}
    conf = [s for s in sen if s["estado"] == "CONFIRMADA" and s.get("tipo", "SEÑAL") == "SEÑAL"]
    dias = sorted({b["dia"] for b in B})
    mitad = dias[len(dias) // 2]
    print(f"BTC velas de {tf} min · {dias[0]} a {dias[-1]} ({len(dias)} días) · rupturas {len([s for s in sen if s.get('tipo','SEÑAL')=='SEÑAL'])} · "
          f"confirmadas {len(conf)} ({len(conf) / len(dias):.1f} por día)")
    atr_pct = sorted(s["atr"] / s["precio"] * 100 for s in conf)
    print(f"ATR de {tf} min en las señales: mediana {atr_pct[len(atr_pct) // 2]:.3f} % del precio → el costo maker equivale a "
          f"{0.04 / atr_pct[len(atr_pct) // 2]:.2f} ATR y el taker a {0.12 / atr_pct[len(atr_pct) // 2]:.2f} ATR por operación\n")
    rnd = random.Random(7)
    for regla, nombre in (("v2", "Salida de Orlando (stop vela de confirmación + 1.ª vela contraria)"), ("v1", "Salida anterior (obj +1.5 / stop −1 ATR)")):
        filas = []
        for s in conf:
            j = pos[s["t_conf"]]
            ent = B[j]["c"]
            px, mot = salida(s, B, j, idx_m1, m1, tf, regla, s["dir"])
            dr = rnd.choice((1, -1))
            pxa, _ = salida(s, B, j, idx_m1, m1, tf, regla, dr)
            filas.append({"pct": s["dir"] * (px - ent) / ent, "r": s["dir"] * (px - ent) / s["atr"], "mot": mot, "dia": s["dia"],
                          "ses": sesion(B[j]), "azar": dr * (pxa - ent) / s["atr"]})
        print(f"== {nombre} ==")
        print(f"   {'grupo':<22}{'n':>5}{'ganan':>7}{'R antes de costo':>18}" + "".join(f"{'%/op neto ' + k:>22}" for k in COSTOS))
        def fila(nom, F):
            if not F:
                return
            g = sum(1 for f in F if f["pct"] > 0) / len(F) * 100
            r = sum(f["r"] for f in F) / len(F)
            print(f"   {nom:<22}{len(F):5d}{g:6.0f}%{r:+18.3f}" + "".join(f"{(sum(f['pct'] for f in F) / len(F) - c) * 100:+21.3f}%" for c in COSTOS.values()))
        fila("todas", filas)
        print(f"   {'control: dirección al azar':<34}R medio {sum(f['azar'] for f in filas) / len(filas):+.3f} (si la estrategia no le gana, no hay ventaja)")
        fila("1.ª mitad", [f for f in filas if f["dia"] < mitad])
        fila("2.ª mitad", [f for f in filas if f["dia"] >= mitad])
        for ses in ("EE. UU. 9:30–16:00", "Londres 3:00–9:30", "Asia / noche", "fin de semana"):
            fila(ses, [f for f in filas if f["ses"] == ses])
        mot = {}
        for f in filas:
            mot[f["mot"]] = mot.get(f["mot"], 0) + 1
        print(f"   salidas: {mot}\n")


if __name__ == "__main__":
    main()
