import csv
from collections import defaultdict
from datetime import datetime

def filas_kalshi():
    for r in csv.DictReader(open("/opt/polymarket/kalshi/datos/kalshi_operaciones.csv")):
        if r["modo"] == "real" and float(r["llenado"] or 0) > 0 and r["pnl"] != "":
            gano = (float(r["settlement"]) == 1.0) == (r["lado"] == "UP")
            yield "Kalshi", r["ts_et"], gano, float(r["pnl"]) * 20 / float(r["costo"]), bool(r.get("venta_q"))

def filas_pm():
    for r in csv.DictReader(open("/opt/polymarket/datos/bot_operaciones.csv")):
        if r["modo"] == "real" and float(r["llenado"] or 0) > 0 and r["pnl"] not in ("", None) and r["ts_et"] >= "2026-12-14":
            s = float(r["settlement"]) if r["settlement"] else None
            gano = None if s is None else (s >= 0.5) == (r["lado"] == "UP")
            yield "Polymarket", r["ts_et"], gano, float(r["pnl"]) * 20 / float(r["costo"]), "STOP" in (r.get("nota") or "")

H = defaultdict(lambda: [0, 0, 0.0, 0, 0])   # n, lado ganó, pnl x20, stops, stops que cortaron ganadora
for bot, ts, gano, pnl, stop in list(filas_kalshi()) + list(filas_pm()):
    h = int(ts[11:13]); f = "00–03" if h < 3 else "03–07" if h < 7 else "07–11" if h < 11 else "11–16" if h < 16 else "16–20" if h < 20 else "20–24"
    for k in ((bot, f), ("Los dos", f)):
        x = H[k]; x[0] += 1; x[1] += bool(gano); x[2] += pnl; x[3] += stop; x[4] += stop and bool(gano)
print(f"{'Bot':<11}{'Franja ET':<10}{'ops':>5}{'lado ganó':>11}{'PnL ×20':>10}{'por op':>8}{'stops':>7}{'cortaron ganadora':>19}")
for bot in ("Kalshi", "Polymarket", "Los dos"):
    for f in ("00–03", "03–07", "07–11", "11–16", "16–20", "20–24"):
        n, g, p, s, c = H[(bot, f)]
        if n:
            print(f"{bot:<11}{f:<10}{n:>5}{100 * g / n:>10.0f}%{p:>+10.2f}{p / n:>+8.2f}{s:>7}{c:>19}")
    print()
print("Madrugada (00:00–03:00 ET), detalle por día:")
for bot, ts, gano, pnl, stop in sorted(list(filas_kalshi()) + list(filas_pm()), key=lambda x: x[1]):
    if int(ts[11:13]) < 3:
        print(f"  {ts[5:16]} {bot:<10} {'ganó el lado' if gano else 'PERDIÓ el lado'} · {'stop' if stop else 'al cierre'} · PnL ×20 {pnl:+7.2f}")
