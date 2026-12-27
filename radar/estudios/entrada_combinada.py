"""Prueba final de los filtros que se repitieron en los dos períodos (rango del día, volumen de la 2.ª vela). Junta nov-dic (velas locales)
y 31-ago a 12-nov (TradingView). R con la salida «protege» y con la actual; costo 0.10 ATR."""
from collections import defaultdict
import entrada_filtros as E
import entrada_filtros_tv as T
m = T.media


def conv(L):
    return [{"tk": r["tk"], "dia": r["dia"], "m": r["f"]["m"], "r": r["r"], "r0": r["r0"], "vol2": r["f"]["vol2"], "usado": r["f"].get("usado"),
             "vwap": r["f"]["vwap_d"] > 0, "emas": r["f"]["ema_ok"], "ob": r["f"]["ob"] >= .75} for r in L]


def u(x, y=99):
    return lambda r: r["usado"] is not None and x <= r["usado"] < y


P = {"todas (con dato de rango)": u(0), "rango >=40 %": u(.4), "rango >=50 %": u(.5), "rango >=60 %": u(.6), "rango >=70 %": u(.7),
     "rango <50 %, antes 11:30": lambda r: u(0, .5)(r) and r["m"] < 690, "rango <50 %, desde 11:30": lambda r: u(0, .5)(r) and r["m"] >= 690,
     "rango >=50 %, antes 11:30": lambda r: u(.5)(r) and r["m"] < 690, "rango >=50 %, desde 11:30": lambda r: u(.5)(r) and r["m"] >= 690,
     "2.ª vela vol >=0.6": lambda r: r["vol2"] >= .6, "rango >=50 % + vol2 >=0.6": lambda r: u(.5)(r) and r["vol2"] >= .6}


def imprimir(conj, na="ago-nov", nb="nov-dic"):
    for nom, (a, b) in conj.items():
        print(f"\n{nom:<28}{na:>10}{'R':>7}{nb:>11}{'R':>7}{'juntas':>8}{'R':>7}{'ganan':>7}{'sin3dias':>9}{'sal.act':>8}")
        for q, fn in P.items():
            x, y = [r for r in a if fn(r)], [r for r in b if fn(r)]
            z, d = x + y, defaultdict(list)
            for r in z:
                d[r["dia"]].append(r["r"])
            top = sorted(d, key=lambda k: -sum(d[k]))[:3]
            print(f"{q:<28}{len(x):10}{m([r['r'] for r in x]):+7.2f}{len(y):11}{m([r['r'] for r in y]):+7.2f}{len(z):8}{m([r['r'] for r in z]):+7.2f}"
                  f"{m([r['r'] > 0 for r in z]):7.0%}{m([v for k, w in d.items() if k not in top for v in w]):+9.2f}{m([r['r0'] for r in z]):+8.2f}")


if __name__ == "__main__":
    F, X, conf = E.filas()
    TV = T.leer()
    imprimir({"NÚCLEO": (T.pausa(TV), conv(E.elegir(F, [E.BASE["volumen >=1.5"]]))),
              "REGLA": ([r for r in TV if r["regla"]], conv(E.elegir(F, list(E.BASE.values()))))})
