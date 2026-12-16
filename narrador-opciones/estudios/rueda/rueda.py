"""Prueba histórica de la rueda (PUT cubierto con efectivo -> CALL cubierto) con velas diarias.

No hay primas históricas: se estiman con Black-Scholes usando
IV = volatilidad realizada de 20 días x MULT_IV (las opciones suelen cotizar sobre la realizada).
Solo lectura: no envía órdenes a nadie.

Uso: python3 rueda.py [MULT_IV]
"""
import datetime as dt
import json
import math
import sys
from pathlib import Path

DATOS = Path(__file__).parent / "datos"
CAPITAL = 10_000.0          # por ticker
DELTA = 0.25
CIERRE_PCT = 0.60           # cerrar al capturar el 60 % de la prima
TASA = 0.045
COMISION = 0.65 / 100       # US$0.65 por contrato, en US$ por acción
DESLIZ_MIN, DESLIZ_PCT = 0.02, 0.03  # medio spread por lado
MULT_IV = float(sys.argv[1]) if len(sys.argv) > 1 else 1.15
VARIANTES = {"semanal (7 d)": 5, "mensual (35 d)": 25}  # días hábiles al vencimiento


def cargar(tk):
    d = json.load(open(DATOS / f"{tk}.json"))["chart"]["result"][0]
    filas = zip(d["timestamp"], d["indicators"]["quote"][0]["close"])
    return [(dt.date.fromtimestamp(t), c) for t, c in filas if c]


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs(tipo, s, k, t, v):
    if t <= 0:
        return max(0.0, (s - k) if tipo == "C" else (k - s))
    d1 = (math.log(s / k) + (TASA + v * v / 2) * t) / (v * math.sqrt(t))
    d2 = d1 - v * math.sqrt(t)
    if tipo == "C":
        return s * ncdf(d1) - k * math.exp(-TASA * t) * ncdf(d2)
    return k * math.exp(-TASA * t) * ncdf(-d2) - s * ncdf(-d1)


def paso_strike(s):
    return 0.5 if s < 25 else 1 if s < 100 else 2.5 if s < 200 else 5


def strike_delta(tipo, s, t, v):
    """Strike cuyo delta absoluto ~ DELTA (OTM)."""
    z = -0.6744897501960817  # inversa normal de 0.25
    k = s * math.exp(-z * v * math.sqrt(t) + (TASA + v * v / 2) * t) if tipo == "C" \
        else s * math.exp(z * v * math.sqrt(t) + (TASA + v * v / 2) * t)
    p = paso_strike(s)
    return math.ceil(k / p) * p if tipo == "C" else math.floor(k / p) * p


def vol(cierres, i):
    r = [math.log(cierres[j] / cierres[j - 1]) for j in range(max(1, i - 19), i + 1)]
    m = sum(r) / len(r)
    rv = math.sqrt(sum((x - m) ** 2 for x in r) / max(1, len(r) - 1) * 252)
    return max(0.20, rv * MULT_IV)


def costo(precio):
    return max(DESLIZ_MIN, precio * DESLIZ_PCT) + COMISION


def simular(serie, dias_venc):
    fechas = [f for f, _ in serie]
    c = [x for _, x in serie]
    efectivo, acciones, base = CAPITAL, 0.0, 0.0
    op = None  # dict(tipo, k, venc, prima, n)
    curva, asign, llamadas, ciclos, dias_acc = [], 0, 0, 0, 0
    for i in range(21, len(c)):
        s = c[i]
        # 1) gestionar opción abierta
        if op:
            t = max(0, op["venc"] - i) / 252
            v = vol(c, i)
            if i >= op["venc"]:
                if op["tipo"] == "P" and s < op["k"]:
                    acciones, base = op["n"] * 100, op["k"] - op["prima"]
                    efectivo -= op["k"] * acciones
                    asign += 1
                elif op["tipo"] == "C" and s > op["k"]:
                    efectivo += op["k"] * acciones
                    acciones = 0
                    llamadas += 1
                op = None
            else:
                valor = bs(op["tipo"], s, op["k"], t, v)
                if valor <= op["prima"] * (1 - CIERRE_PCT):
                    efectivo -= (valor + costo(valor)) * op["n"] * 100
                    op = None
        # 2) abrir opción nueva si no hay
        if not op and i + dias_venc < len(c):
            v, t = vol(c, i), dias_venc / 252
            if acciones == 0:
                k = strike_delta("P", s, t, v)
                n = efectivo / (k * 100)  # contratos fraccionarios: compara % y no tamaño
                tipo = "P"
            else:
                k = max(strike_delta("C", s, t, v), math.ceil(base / paso_strike(s)) * paso_strike(s))
                n = acciones / 100
                tipo = "C"
            prima = bs(tipo, s, k, t, v)
            neto = prima - costo(prima)
            if neto > 0.01:
                efectivo += neto * n * 100
                op = dict(tipo=tipo, k=k, venc=i + dias_venc, prima=prima, n=n)
                ciclos += 1
                if tipo == "C":
                    base -= neto
        # 3) valor de la cuenta a precio de mercado
        corto = 0.0
        if op:
            corto = bs(op["tipo"], s, op["k"], max(0, op["venc"] - i) / 252, vol(c, i)) * op["n"] * 100
        dias_acc += acciones > 0
        curva.append((fechas[i], efectivo + acciones * s - corto))
    return curva, dict(asign=asign, llamadas=llamadas, ciclos=ciclos,
                       pct_acc=dias_acc / len(curva))


def metricas(curva):
    v0, v1 = CAPITAL, curva[-1][1]
    anios = (curva[-1][0] - curva[0][0]).days / 365.25
    pico, dd = 0.0, 0.0
    for _, v in curva:
        pico = max(pico, v)
        dd = min(dd, v / pico - 1)
    fin_anio = {}
    for f, v in curva:
        fin_anio[f.year] = v
    anual, previo = {}, v0
    for a in sorted(fin_anio):
        anual[a] = fin_anio[a] / previo - 1
        previo = fin_anio[a]
    return dict(total=v1 / v0 - 1, cagr=(v1 / v0) ** (1 / anios) - 1, dd=dd, anual=anual)


def mantener(serie):
    """Referencia: mantener las acciones todo el período (misma fecha de inicio)."""
    c0 = serie[21][1]
    return [(f, CAPITAL * x / c0) for f, x in serie[21:]]


def main():
    print(f"Rueda delta {DELTA}, cierre al {CIERRE_PCT:.0%}, IV = realizada 20 d x {MULT_IV}\n")
    for tk in ("SOFI", "COIN"):
        serie = cargar(tk)
        print(f"== {tk}: {serie[21][0]} a {serie[-1][0]}, precio {serie[21][1]:.2f} -> {serie[-1][1]:.2f}")
        filas = [("mantener acciones", metricas(mantener(serie)), None)]
        for nombre, dv in VARIANTES.items():
            curva, info = simular(serie, dv)
            filas.append((f"rueda {nombre}", metricas(curva), info))
        for nombre, m, info in filas:
            anual = " ".join(f"{a}:{r:+.0%}" for a, r in m["anual"].items())
            extra = ""
            if info:
                extra = (f" | ciclos {info['ciclos']}, asignado {info['asign']}x, "
                         f"llamado {info['llamadas']}x, con acciones {info['pct_acc']:.0%} del tiempo")
            print(f"  {nombre:22s} total {m['total']:+7.0%}  anual {m['cagr']:+6.1%}  "
                  f"caída máx {m['dd']:6.1%}  [{anual}]{extra}")
        print()


if __name__ == "__main__":
    main()
