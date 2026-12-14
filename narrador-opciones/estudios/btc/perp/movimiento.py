"""Mide cuánto se mueve BTC a favor de la llamada del Narrador después del bloqueo (solo lectura)."""
import csv, sys, bisect, statistics as st
from datetime import datetime, timedelta

ruta = sys.argv[1]
filas = list(csv.DictReader(open(ruta)))
serie = {}
for f in filas:
    px = f.get("px_cb") or f.get("px")
    if px:
        serie[f["ts_utc"]] = float(px)
ts = sorted(serie)
tdt = [datetime.fromisoformat(t) for t in ts]
pxs = [serie[t] for t in ts]

def px_en(dt):
    i = bisect.bisect_left(tdt, dt)
    if i >= len(tdt) or (tdt[i] - dt).total_seconds() > 30:
        return None
    return pxs[i]

def rango(d0, d1):
    i, j = bisect.bisect_left(tdt, d0), bisect.bisect_right(tdt, d1)
    return pxs[i:j]

primeros = {}
for f in filas:
    if f["lock"] in ("UP", "DOWN") and f["slug"] not in primeros:
        primeros[f["slug"]] = f

HOR = {"cierre": None, "5m": 5, "15m": 15, "60m": 60}
for ventana in ("5m", "15m"):
    res = {h: [] for h in HOR}
    mae = []
    for slug, f in primeros.items():
        if f["ventana"] != ventana:
            continue
        lado = 1 if f["lock"] == "UP" else -1
        t0 = datetime.fromisoformat(f["ts_utc"])
        p0 = float(f["px_cb"] or f["px"])
        fin_ventana = t0 + timedelta(seconds=int(f["seg"]))
        for h, mins in HOR.items():
            t1 = fin_ventana if mins is None else t0 + timedelta(minutes=mins)
            p1 = px_en(t1)
            if p1:
                res[h].append(lado * (p1 - p0) / p0 * 1e4)
        camino = rango(t0, fin_ventana)
        if camino:
            mae.append(min(lado * (p - p0) / p0 * 1e4 for p in camino))
    print(f"\n=== ventana {ventana}: {len(primeros and res['cierre'])} bloqueos ===")
    for h, v in res.items():
        if len(v) < 5:
            continue
        gan = sum(1 for x in v if x > 0) / len(v) * 100
        print(f"  salida {h:>6}: n={len(v):4d}  media {st.mean(v):+6.2f} pb  mediana {st.median(v):+6.2f} pb  "
              f"a favor {gan:5.1f}%  p10 {sorted(v)[len(v)//10]:+6.1f}  p90 {sorted(v)[len(v)*9//10]:+6.1f}")
    if mae:
        print(f"  peor caída en contra hasta el cierre: mediana {st.median(mae):+.1f} pb, p10 {sorted(mae)[len(mae)//10]:+.1f} pb")
    segs = [int(f["seg"]) for f in primeros.values() if f["ventana"] == ventana]
    print(f"  segundos restantes al bloquear: mediana {st.median(segs)}")
