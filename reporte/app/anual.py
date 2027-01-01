#!/usr/bin/env python3
"""reporte v2 — Dashboard anual de trades reales de E*TRADE (solo lectura).

- Baja las transacciones del año SEMANA POR SEMANA (la API corta las listas largas a ~500 filas)
  y guarda en caché las semanas cerradas: cada día solo vuelve a pedir las 2 o 3 últimas.
- Calcula P&L por posición (mismo criterio que el reporte semanal: contrato + día).
- Escribe /datos/anual.json y /datos/anual.html (el servicio lo sirve en /reporte/).

Uso:  python anual.py            # genera con el año en curso
      python anual.py 2026       # otro año
"""
import collections
import datetime as dt
import json
import os
import sys

import reporte as r

DATOS = os.environ.get("REPORTE_DATOS", "/datos")
CACHE = os.path.join(DATOS, "anual-cache")
PLANTILLA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "anual.html")
DIAS_FRESCOS = 14  # semanas que terminaron hace menos de esto se vuelven a pedir
# "Bought"/"Sold" = acciones, y también opciones del mismo día que E*TRADE aún no asentó como To Open/To Close
TIPOS_TRADE = ("Bought To Open", "Sold To Close", "Sold Short", "Bought To Cover",
               "Option Expired", "Option Assigned", "Bought", "Sold")
TIPOS_DINERO = ("Online Transfer", "Transfer")


# ───────────── Descarga con caché semanal ─────────────
def semanas(anio, hoy):
    ini = dt.date(anio, 1, 1)
    fin = min(dt.date(anio, 12, 31), hoy)
    lunes = ini - dt.timedelta(days=ini.weekday())
    while lunes <= fin:
        yield max(lunes, ini), min(lunes + dt.timedelta(days=6), fin)
        lunes += dt.timedelta(days=7)


def semana_cuenta(cuenta, desde, hasta, hoy):
    os.makedirs(CACHE, exist_ok=True)
    ruta = os.path.join(CACHE, f"{cuenta['accountId'][-4:]}-{desde:%Y%m%d}-{hasta:%Y%m%d}.json")
    if os.path.exists(ruta) and (hoy - hasta).days > DIAS_FRESCOS:
        with open(ruta) as f:
            return json.load(f)
    txs = r.transacciones(cuenta["accountIdKey"], desde, hasta)
    with open(ruta, "w") as f:
        json.dump(txs, f)
    return txs


def descargar(anio, hoy):
    """(transacciones del año sin duplicados, valor total de las cuentas hoy)."""
    vistas, txs, valor = set(), [], 0.0
    for c in r.cuentas():
        for desde, hasta in semanas(anio, hoy):
            for t in semana_cuenta(c, desde, hasta, hoy):
                if t["transactionId"] not in vistas:
                    vistas.add(t["transactionId"])
                    t["_cuenta"] = c["accountId"][-4:]
                    txs.append(t)
        valor += r.balance(c["accountIdKey"]) or 0.0
    return txs, valor


# ───────────── Métricas ─────────────
def resumen(pnls):
    gan = [p for p in pnls if p > 0]
    per = [p for p in pnls if p <= 0]
    return {"n": len(pnls), "neto": round(sum(pnls), 2), "gan": len(gan), "per": len(per),
            "acierto": round(100 * len(gan) / len(pnls), 1) if pnls else 0.0,
            "prom_gan": round(sum(gan) / len(gan), 2) if gan else 0.0,
            "prom_per": round(sum(per) / len(per), 2) if per else 0.0,
            "pf": round(sum(gan) / -sum(per), 2) if per and sum(per) else None}


def agrupar(pos, clave):
    g = collections.defaultdict(list)
    for x in pos:
        g[clave(x)].append(x["pnl"])
    return {k: resumen(g[k]) for k in sorted(g)}


def curva(pos):
    """P&L acumulado por día y la peor caída desde un máximo."""
    por_dia = collections.defaultdict(float)
    for x in pos:
        por_dia[x["dia"]] += x["pnl"]
    acum, maximo, caida, puntos = 0.0, 0.0, 0.0, []
    for d in sorted(por_dia):
        acum += por_dia[d]
        maximo = max(maximo, acum)
        caida = min(caida, acum - maximo)
        puntos.append({"dia": d.isoformat(), "pnl": round(por_dia[d], 2), "acum": round(acum, 2)})
    return puntos, round(caida, 2)


def rachas(pos):
    mejor = peor = cur = 0
    for x in sorted(pos, key=lambda z: z["t1"]):
        cur = (max(cur, 0) + 1) if x["pnl"] > 0 else (min(cur, 0) - 1)
        mejor, peor = max(mejor, cur), min(peor, cur)
    return mejor, -peor


def dinero(txs):
    dep = sum(float(t["amount"]) for t in txs if t.get("transactionType") in TIPOS_DINERO and float(t["amount"]) > 0)
    ret = sum(float(t["amount"]) for t in txs if t.get("transactionType") in TIPOS_DINERO and float(t["amount"]) < 0)
    tarjeta = sum(float(t["amount"]) for t in txs if t.get("transactionType") == "Debit Card")
    interes = sum(float(t["amount"]) for t in txs if t.get("transactionType") == "Interest Income")
    return {"depositos": round(dep, 2), "retiros": round(ret, 2), "tarjeta": round(tarjeta, 2),
            "intereses": round(interes, 2)}


def fila(x):
    return {"dia": x["dia"].isoformat(), "hora": x["t0"].strftime("%H:%M"), "ticker": x["ticker"],
            "lado": x["lado"], "strike": x["strike"], "fills": x["fills"], "cant": x["q"], "pnl": round(x["pnl"], 2),
            "costo": round(x["costo"], 2)}


def riesgo(pos, c):
    por_dia = collections.defaultdict(float)
    for x in pos:
        por_dia[x["dia"]] += x["pnl"]
    malos_t = [fila(x) for x in pos if x["pnl"] < -float(c["max_por_trade"])]
    malos_d = [{"dia": d.isoformat(), "pnl": round(v, 2)} for d, v in sorted(por_dia.items())
               if v < -float(c["max_diario"])]
    return {"max_por_trade": float(c["max_por_trade"]), "max_diario": float(c["max_diario"]),
            "trades_fuera": malos_t, "dias_fuera": malos_d,
            "dias_verdes": sum(v > 0 for v in por_dia.values()), "dias_operados": len(por_dia)}


DIAS = ["lun", "mar", "mié", "jue", "vie"]


def contrato(t):
    p = (t.get("brokerage") or {}).get("product") or {}
    return (t["_cuenta"], p.get("symbol"), p.get("securityType"), p.get("callPut"), p.get("strikePrice"),
            p.get("expiryYear"), p.get("expiryMonth"), p.get("expiryDay"))


def posiciones(txs):
    """Sigue cada contrato hasta que la cantidad vuelve a 0 (aunque pase la noche).
    Día de la posición = día del cierre. Las que siguen abiertas van aparte."""
    abiertas, cerradas = {}, []
    for t in sorted(txs, key=lambda x: x["transactionDate"]):
        if t.get("transactionType") not in TIPOS_TRADE:
            continue
        b = t.get("brokerage") or {}
        ts = dt.datetime.fromtimestamp(t["transactionDate"] / 1000, r.ET)
        k = contrato(t)
        x = abiertas.setdefault(k, {"ticker": k[1], "lado": k[3] or "ACCIÓN", "strike": k[4], "_cuenta": k[0],
                                    "pnl": 0.0, "fees": 0.0, "q": 0, "fills": 0, "costo": 0.0, "t0": ts, "t1": ts})
        monto = float(t.get("amount") or 0)
        x["pnl"] += monto
        x["fees"] += float(b.get("fee") or 0)
        x["q"] += int(b.get("quantity") or 0)
        x["fills"] += 1
        x["costo"] += -monto if monto < 0 else 0.0
        x["t1"] = ts
        if x["q"] == 0:
            cerradas.append({**x, "dia": ts.date()})
            del abiertas[k]
    return cerradas, [{**x, "dia": x["t0"].date()} for x in abiertas.values()]


def analizar(txs, valor, anio, c):
    cerradas, abiertas = posiciones(txs)
    abiertas = [fila(x) for x in abiertas]
    puntos, caida = curva(cerradas)
    racha_g, racha_p = rachas(cerradas)
    ordenadas = sorted(cerradas, key=lambda x: x["pnl"])
    return {
        "anio": anio,
        "generado": dt.datetime.now(r.ET).strftime("%Y-%m-%d %H:%M ET"),
        "desde": min((x["dia"] for x in cerradas), default=dt.date(anio, 1, 1)).isoformat(),
        "hasta": max((x["dia"] for x in cerradas), default=dt.date(anio, 1, 1)).isoformat(),
        "valor_cuentas": round(valor, 2),
        "total": resumen([x["pnl"] for x in cerradas]),
        "comisiones": round(sum(x["fees"] for x in cerradas), 2),
        "caida_max": caida, "racha_gan": racha_g, "racha_per": racha_p,
        "dinero": dinero(txs),
        "curva": puntos,
        "mes": agrupar(cerradas, lambda x: x["dia"].strftime("%Y-%m")),
        "semana": agrupar(cerradas, lambda x: (x["dia"] - dt.timedelta(days=x["dia"].weekday())).isoformat()),
        "ticker": agrupar(cerradas, lambda x: x["ticker"]),
        "lado": agrupar(cerradas, lambda x: x["lado"]),
        "hora": agrupar(cerradas, lambda x: f'{x["t0"].hour:02d}:00'),
        "dia_semana": agrupar(cerradas, lambda x: DIAS[x["dia"].weekday()] if x["dia"].weekday() < 5 else "fin"),
        "cuenta": agrupar(cerradas, lambda x: x["_cuenta"]),
        "mejores": [fila(x) for x in ordenadas[::-1][:10]],
        "peores": [fila(x) for x in ordenadas[:10]],
        "abiertas": abiertas,
        "riesgo": riesgo(cerradas, c),
    }


# ───────────── Salida ─────────────
def escribir(datos):
    os.makedirs(DATOS, exist_ok=True)
    with open(os.path.join(DATOS, "anual.json"), "w") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    with open(PLANTILLA, encoding="utf-8") as f:
        html = f.read()
    # </ dentro de un <script> cerraría la etiqueta: se escapa
    incrustado = json.dumps(datos, ensure_ascii=False).replace("</", "<\\/")
    with open(os.path.join(DATOS, "anual.html"), "w", encoding="utf-8") as f:
        f.write(html.replace("/*__DATOS__*/null", incrustado))


def generar(anio=None):
    hoy = dt.datetime.now(r.ET).date()
    pedido, anio = anio, anio or hoy.year
    txs, valor = descargar(anio, hoy)
    datos = analizar(txs, valor, anio, r.cfg())
    if not pedido and not datos["total"]["n"]:
        # En enero, hasta cerrar el primer trade, se sigue mostrando el año anterior
        txs, valor = descargar(anio - 1, hoy)
        previo = analizar(txs, valor, anio - 1, r.cfg())
        if previo["total"]["n"]:
            anio, datos = anio - 1, previo
    escribir(datos)
    r.log(f"dashboard anual {anio}: {datos['total']['n']} posiciones, neto {datos['total']['neto']}")
    return datos


if __name__ == "__main__":
    try:
        generar(int(sys.argv[1]) if len(sys.argv) > 1 else None)
    except r.SinSesion:
        print("La sesión de E*TRADE no está activa: escribe /etrade en Vigía y vuelve a intentarlo.")
        sys.exit(2)
