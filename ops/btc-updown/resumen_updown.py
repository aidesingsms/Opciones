#!/usr/bin/env python3
"""Resumen del registro-updown: liquidez de cada plataforma y diferencias de precio.

Uso: python3 resumen_updown.py [dias]   (por defecto, todo el registro)
"""
import csv
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo

from registro_updown import SALIDA

ET = ZoneInfo("America/New_York")
APUESTA = 20.0                 # USD por operación de los bots
ZONA_BOT = (0.85, 0.93)        # precio del lado que compran los bots
DIF_ALTA = 0.03                # diferencia de precio que vale la pena


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def leer(dias=None):
    desde = datetime.now(timezone.utc) - timedelta(days=dias) if dias else None
    filas = []
    with SALIDA.open() as f:
        for r in csv.DictReader(f):
            ts = datetime.strptime(r["ts_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            if desde and ts < desde:
                continue
            r["ts"] = ts
            for k in ("bid", "ask", "usd_bid_2c", "usd_ask_2c", "strike"):
                r[k] = num(r[k])
            filas.append(r)
    return filas


def lado_en_zona(r):
    """Devuelve los dólares del lado (UP o DOWN) que está en la zona del bot, o None."""
    lo, hi = ZONA_BOT
    if r["ask"] is not None and lo <= r["ask"] <= hi:
        return r["usd_ask_2c"]
    if r["bid"] is not None and lo <= 1 - r["bid"] <= hi:
        return r["usd_bid_2c"]
    return None


def pct(a, b):
    return f"{100 * a / b:.0f} %" if b else "-"


def tabla_liquidez(filas):
    grupos = defaultdict(list)
    for r in filas:
        if r["plataforma"] and r["serie"]:
            grupos[(r["plataforma"], r["serie"])].append(r)
    print("\n== Liquidez por plataforma ==")
    print(f"{'plataforma':<11} {'serie':<15} {'min':>5} {'con libro':>9} {'dif med':>7} "
          f"{'USD±2c med':>10} {'zona bot':>8} {'llena 20':>8}")
    for (plat, serie), rs in sorted(grupos.items()):
        libro = [r for r in rs if r["bid"] is not None and r["ask"] is not None]
        difs = [r["ask"] - r["bid"] for r in libro]
        prof = [min(r["usd_bid_2c"], r["usd_ask_2c"]) for r in libro]
        zona = [z for z in (lado_en_zona(r) for r in rs) if z is not None]
        llena = sum(1 for z in zona if z >= APUESTA)
        print(f"{plat:<11} {serie:<15} {len(rs):>5} {pct(len(libro), len(rs)):>9} "
              f"{median(difs) if difs else 0:>7.3f} {median(prof) if prof else 0:>10.0f} "
              f"{len(zona):>8} {pct(llena, len(zona)):>8}")
    print("  con libro = minutos con compra y venta · USD±2c = lo que se puede operar a 2 centavos"
          " del mejor precio (el lado más flaco)\n  zona bot = minutos con un lado entre"
          f" {ZONA_BOT[0]} y {ZONA_BOT[1]} · llena 20 = de esos, cuántos alcanzan {APUESTA:.0f} USD")


def tabla_horas(filas, plat="gemini", serie="BTC15M"):
    horas = defaultdict(list)
    for r in filas:
        if r["plataforma"] == plat and r["serie"] == serie and r["bid"] is not None and r["ask"] is not None:
            horas[r["ts"].astimezone(ET).hour].append(min(r["usd_bid_2c"], r["usd_ask_2c"]))
    if not horas:
        return
    print(f"\n== {plat} {serie}: USD±2c mediano por hora ET ==")
    print("  ".join(f"{h:02d}h:{median(v):.0f}" for h, v in sorted(horas.items())))


def tabla_cruce(filas):
    """Misma ventana y mismo minuto: diferencia del precio medio de UP contra Kalshi."""
    medio = {}
    strikes = defaultdict(dict)
    for r in filas:
        if r["serie"] not in ("BTC15M", "KXBTC15M", "btc-updown-15m"):
            continue
        clave = (r["ts_utc"], r["fin_utc"][:16])
        if r["bid"] is not None and r["ask"] is not None:
            medio.setdefault(clave, {})[r["plataforma"]] = (r["bid"], r["ask"])
        if r["strike"] is not None:
            strikes[r["fin_utc"][:16]][r["plataforma"]] = r["strike"]
    print("\n== Precio de UP contra Kalshi (mismo minuto y ventana) ==")
    for otra in ("gemini", "polymarket"):
        pares = [(v[otra], v["kalshi"]) for v in medio.values() if otra in v and "kalshi" in v]
        if not pares:
            continue
        difs = [abs((a[0] + a[1]) / 2 - (k[0] + k[1]) / 2) for a, k in pares]
        # cruce: comprar UP en una y DOWN en la otra por menos de 1 dólar en total
        cruces = sum(1 for a, k in pares if a[1] + (1 - k[0]) < 1 or k[1] + (1 - a[0]) < 1)
        print(f"  {otra:<10} minutos {len(pares):>5} · dif media {sum(difs) / len(difs):.3f} · "
              f"dif ≥ {DIF_ALTA}: {pct(sum(d >= DIF_ALTA for d in difs), len(difs))} · "
              f"cruces con ganancia segura (antes de comisiones): {cruces}")
    dif_strike = [abs(s["gemini"] - s["kalshi"]) for s in strikes.values() if "gemini" in s and "kalshi" in s]
    if dif_strike:
        print(f"  precio de referencia Gemini vs Kalshi: {len(dif_strike)} ventanas, "
              f"dif mediana ${median(dif_strike):.2f}, máx ${max(dif_strike):.2f}")


def main():
    dias = float(sys.argv[1]) if len(sys.argv) > 1 else None
    filas = leer(dias)
    if not filas:
        print("Sin datos todavía.")
        return
    print(f"Registro: {filas[0]['ts'].astimezone(ET):%d-%b %H:%M} a {filas[-1]['ts'].astimezone(ET):%d-%b %H:%M} ET")
    errores = [r for r in filas if r["error"]]
    if errores:
        print(f"Errores: {len(errores)} (último: {errores[-1]['plataforma']} {errores[-1]['error']})")
    tabla_liquidez(filas)
    tabla_horas(filas)
    tabla_cruce(filas)


if __name__ == "__main__":
    main()
