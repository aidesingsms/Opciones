"""Rueda v2: PUT cubierto con efectivo -> asignación -> CALL cubierto, con historia larga.

Mejoras sobre rueda.py: años de historia (2008, 2020, 2022), IV real de índice cuando existe
(VIX/VXN), dividendos, y distribución de resultados a 1 semana y 1 mes.
Las primas se estiman con Black-Scholes: sirven para comparar, no para prometer.
Solo lectura: no envía órdenes a nadie.

Uso: python3 rueda2.py bajar | python3 rueda2.py
"""
import datetime as dt
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from statistics import NormalDist

DATOS = Path(__file__).parent / "datos"
N = NormalDist()
# ticker -> (índice de volatilidad, multiplicador). None = volatilidad realizada x MULT_RV
IV_INDICE = {"SPY": ("^VIX", 1), "QQQ": ("^VXN", 1), "TQQQ": ("^VXN", 3)}
SIN_INDICE = ["IWM", "SOXL", "SLV", "XLF", "F", "SOFI"]
REFERENCIAS = ["^PUT"]
MULT_RV = 1.15
DESLIZ = 0.04            # medio spread como % de la prima, por lado
COMISION_PCT = 0.00013   # US$0.65 por contrato sobre una acción de US$50
CALL_SKEW = 0.88         # la IV de los CALL OTM suele ser menor que la del índice
TASA = 0.02
CAPITAL = 10_000.0
CALENTAMIENTO = 61
BASE = dict(delta=0.25, dias=21, cierre=0.50)


def archivo(tk):
    return DATOS / f"v2_{tk.replace('^', 'IDX_')}.json"


def bajar():
    for tk in [*IV_INDICE, *SIN_INDICE, *sorted({v[0] for v in IV_INDICE.values()}), *REFERENCIAS]:
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(tk)}"
               f"?period1=1167609600&period2={int(time.time())}&interval=1d&events=div")
        try:
            pet = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            r = json.load(urllib.request.urlopen(pet, timeout=30))["chart"]["result"][0]
        except Exception as e:
            print(f"{tk}: FALLÓ {type(e).__name__} {e}")
            continue
        q = r["indicators"]["quote"][0]["close"]
        dia = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).date().isoformat()
        cierres = {dia(t): c for t, c in zip(r["timestamp"], q) if c}
        divs = {dia(int(t)): d["amount"] for t, d in r.get("events", {}).get("dividends", {}).items()}
        archivo(tk).write_text(json.dumps(dict(cierres=cierres, divs=divs)))
        print(f"{tk}: {len(cierres)} días, {min(cierres)} a {max(cierres)}")
        time.sleep(1)


def leer(tk):
    return json.loads(archivo(tk).read_text())


def bs(tipo, s, k, t, v):
    if t <= 0:
        return max(0.0, s - k if tipo == "C" else k - s)
    d1 = (math.log(s / k) + (TASA + v * v / 2) * t) / (v * math.sqrt(t))
    d2 = d1 - v * math.sqrt(t)
    call = s * N.cdf(d1) - k * math.exp(-TASA * t) * N.cdf(d2)
    return call if tipo == "C" else call - s + k * math.exp(-TASA * t)


def strike(tipo, s, t, v, delta):
    z = N.inv_cdf(1 - delta) * (1 if tipo == "C" else -1)
    return s * math.exp(z * v * math.sqrt(t) + (TASA + v * v / 2) * t)


def realizada(c, i, n):
    r = [math.log(c[j] / c[j - 1]) for j in range(i - n + 1, i + 1)]
    m = sum(r) / n
    return math.sqrt(sum((x - m) ** 2 for x in r) / (n - 1) * 252)


def preparar(tk, mult_rv=MULT_RV):
    d = leer(tk)
    fechas = sorted(d["cierres"])
    c = [d["cierres"][f] for f in fechas]
    divs = [d["divs"].get(f, 0.0) for f in fechas]
    indice = leer(IV_INDICE[tk][0])["cierres"] if tk in IV_INDICE else None
    iv, ultimo = [], None
    for i, f in enumerate(fechas):
        if indice:
            ultimo = indice.get(f, ultimo)
            iv.append(ultimo / 100 * IV_INDICE[tk][1] if ultimo else None)
        else:
            iv.append(max(0.12, (realizada(c, i, 20) + realizada(c, i, 60)) / 2 * mult_rv) if i >= 60 else None)
    return fechas, c, divs, iv


def simular(datos, delta, dias, cierre, permite=None):
    """Curva diaria de la cuenta. Todo el efectivo respalda un PUT; contratos fraccionarios."""
    fechas, c, divs, iv = datos
    ini = next(i for i in range(CALENTAMIENTO, len(c)) if iv[i])
    efectivo, acc, base, op = CAPITAL, 0.0, 0.0, None
    curva, info = [], dict(puts=0, asign=0, llamadas=0, dias_acc=0)
    for i in range(ini, len(c)):
        s = c[i]
        vol = {"P": iv[i], "C": iv[i] * CALL_SKEW}
        efectivo += acc * divs[i]
        if op:
            t = max(0, op["venc"] - i) / 252
            valor = bs(op["tipo"], s, op["k"], t, vol[op["tipo"]])
            if t == 0:
                if op["tipo"] == "P" and s < op["k"]:
                    acc, base = op["n"], op["k"] - op["neto"]
                    efectivo -= op["k"] * acc
                    info["asign"] += 1
                elif op["tipo"] == "C" and s > op["k"]:
                    efectivo += op["k"] * acc
                    acc = 0.0
                    info["llamadas"] += 1
                op = None
            elif valor <= op["prima"] * (1 - cierre):
                efectivo -= (valor * (1 + DESLIZ) + COMISION_PCT * s) * op["n"]
                op = None
        if not op and (acc or permite is None or permite[i]):   # el filtro solo frena los PUT
            tipo, t = ("C" if acc else "P"), dias / 252
            k = strike(tipo, s, t, vol[tipo], delta)
            if tipo == "C":
                k = max(k, base)      # no vender el CALL por debajo del costo
            n = acc if acc else efectivo / k
            prima = bs(tipo, s, k, t, vol[tipo])
            neto = prima * (1 - DESLIZ) - COMISION_PCT * s
            if neto > 0.0005 * s:
                efectivo += neto * n
                op = dict(tipo=tipo, k=k, venc=i + dias, prima=prima, neto=neto, n=n)
                info["puts"] += tipo == "P"
                if tipo == "C":
                    base -= neto
        corto = bs(op["tipo"], s, op["k"], (op["venc"] - i) / 252, vol[op["tipo"]]) * op["n"] if op else 0.0
        info["dias_acc"] += acc > 0
        curva.append((fechas[i], efectivo + acc * s - corto))
    info["pct_acc"] = info["dias_acc"] / len(curva)
    return curva, info


def mantener(datos, desde):
    fechas, c, divs, _ = datos
    i0 = fechas.index(desde)
    n, curva = CAPITAL / c[i0], []
    for i in range(i0, len(c)):
        n *= 1 + (divs[i] / c[i] if i > i0 else 0)
        curva.append((fechas[i], n * c[i]))
    return curva


def caida(vals):
    pico = dd = 0.0
    for v in vals:
        pico = max(pico, v)
        dd = min(dd, v / pico - 1)
    return dd


def metricas(curva):
    f0, f1 = (dt.date.fromisoformat(curva[j][0]) for j in (0, -1))
    v = [x for _, x in curva]
    anual, previo = {}, v[0]
    for f, x in curva:
        anual[f[:4]] = x
    for a in sorted(anual):
        anual[a], previo = anual[a] / previo - 1, anual[a]
    return dict(cagr=(v[-1] / v[0]) ** (365.25 / (f1 - f0).days) - 1, dd=caida(v), anual=anual)


def ventanas(curva, n):
    v = [x for _, x in curva]
    r = sorted(v[i + n] / v[i] - 1 for i in range(len(v) - n))
    q = lambda p: r[int(p * (len(r) - 1))]
    return dict(p5=q(.05), p25=q(.25), med=q(.5), p75=q(.75), p95=q(.95), peor=r[0],
                gana=sum(x > 0 for x in r) / len(r))


def linea(nombre, m):
    crisis = " ".join(f"{a}:{m['anual'][a]:+.0%}" for a in ("2008", "2020", "2022", "2025", "2026") if a in m["anual"])
    return f"  {nombre:20s} anual {m['cagr']:+6.1%}  caída máx {m['dd']:6.1%}  peor año {min(m['anual'].values()):+5.0%}  [{crisis}]"


def main():
    print(f"RUEDA v2 · base: delta {BASE['delta']}, ~30 días, cierre al {BASE['cierre']:.0%} · efectivo sin interés\n")
    for tk in [*IV_INDICE, *SIN_INDICE]:
        if not archivo(tk).exists():
            continue
        d = preparar(tk)
        curva, info = simular(d, **BASE)
        print(f"== {tk}: {curva[0][0]} a {curva[-1][0]} · IV usada hoy {d[3][-1]:.0%}")
        print(linea("mantener", metricas(mantener(d, curva[0][0]))))
        print(linea("RUEDA", metricas(curva)) + f" · PUT {info['puts']}, asignado {info['asign']}x, con acciones {info['pct_acc']:.0%}")
        mitad = len(curva) // 2
        print(f"  mitades: {metricas(curva[:mitad])['cagr']:+.1%} / {metricas(curva[mitad:])['cagr']:+.1%}")
        for nom, n in (("1 semana", 5), ("1 mes", 21)):
            w = ventanas(curva, n)
            print(f"  a {nom:8s}: mediana {w['med']:+.1%} · mitad central {w['p25']:+.1%} a {w['p75']:+.1%} · "
                  f"1 de 20 peor que {w['p5']:+.1%} · peor {w['peor']:+.1%} · gana {w['gana']:.0%}")
        for nom, cambio in (("semanal", dict(dias=5)), ("delta 0.15", dict(delta=.15)), ("sin cierre 50%", dict(cierre=1.0))):
            print(linea("  var. " + nom, metricas(simular(d, **{**BASE, **cambio})[0])))
        if tk not in IV_INDICE:
            for mult in (1.0, 1.3):
                print(linea(f"  prima x{mult}", metricas(simular(preparar(tk, mult), **BASE)[0])))
        print()
    print("Contraste con índices reales de CBOE (primas reales, S&P 500, ATM mensual):")
    for tk in REFERENCIAS:
        if archivo(tk).exists():
            print(linea(tk, metricas(sorted(leer(tk)["cierres"].items()))))


if __name__ == "__main__":
    bajar() if sys.argv[1:] == ["bajar"] else main()
