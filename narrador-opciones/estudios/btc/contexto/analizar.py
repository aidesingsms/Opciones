"""Fase 1 contexto: ¿qué concepto de mercado sube el acierto de Narrador? Uso: python analizar.py ventanas.csv
1) acierto base  2) cada concepto a favor / contra de la llamada, por tramos de 60 días
3) ¿el contexto solo, al inicio de la ventana, adivina si sube?  4) modelo combinado entrenado en los primeros 120 días
y probado en los últimos 60: ¿a igual número de señales, elige mejores que la probabilidad sola?"""
import csv
import sys

import numpy as np

DISCRETAS = ["tend_1m", "bos_1m", "bos_rec_1m", "choch_rec_1m", "ob_rup_1m", "ob_reb_1m", "barrida_1m",
             "tend_5m", "bos_5m", "bos_rec_5m", "choch_rec_5m", "ob_rup_5m", "ob_reb_5m", "barrida_5m",
             "tend_15m", "bos_15m", "bos_rec_15m", "choch_rec_15m"]
CONTINUAS = {"flujo_15": 0.2, "flujo_60": 0.1, "mom_5": 0.5, "mom_15": 0.5, "mom_60": 0.5}   # umbral para "a favor"
TRAMOS = 3


def cargar(ruta):
    with open(ruta) as f:
        R = list(csv.DictReader(f))
    t0, t1 = float(R[0]["st"]), max(float(r["st"]) for r in R)
    for r in R:
        r["tramo"] = min(TRAMOS - 1, int((float(r["st"]) - t0) / (t1 - t0 + 1) * TRAMOS))
    return R


def pct(v):
    return f"{100 * sum(v) / len(v):5.1f}% ({len(v):>5})" if v else "    -        "


def signo(r, k, pre=""):
    x = float(r[pre + k])
    if k in CONTINUAS:
        u = CONTINUAS[k]
        return 1 if x > u else -1 if x < -u else 0
    return int(x)


def por_concepto(L, w):
    print(f"\n== {w}m: acierto con el concepto A FAVOR | NEUTRO | EN CONTRA de la llamada (tramos de 60 días: favor/contra)")
    for k in DISCRETAS + list(CONTINUAS):
        g = {1: [], 0: [], -1: []}
        tr = {(t, s): [] for t in range(TRAMOS) for s in (1, -1)}
        for r in L:
            s = signo(r, k) * int(r["lado"])
            g[s].append(int(r["gana"]))
            if s:
                tr[(r["tramo"], s)].append(int(r["gana"]))
        tramos = "  ".join(f"{pct(tr[(t, 1)])[:5]}/{pct(tr[(t, -1)])[:5]}" for t in range(TRAMOS))
        print(f"  {k:14} {pct(g[1])} | {pct(g[0])} | {pct(g[-1])}   {tramos}")


def direccion_pura(R, w):
    print(f"\n== {w}m: al INICIO de la ventana, ¿el concepto adivina si sube? (acierto cuando opina, y cuántas opina)")
    V = [r for r in R if int(r["w"]) == w]
    for k in DISCRETAS + list(CONTINUAS):
        v = [int((signo(r, k, "i_") == 1) == (r["sube"] == "1")) for r in V if signo(r, k, "i_")]
        print(f"  {k:14} {pct(v)}")


def matriz(L):
    X = [[np.log(min(float(r["p"]), 0.9999) / (1 - min(float(r["p"]), 0.9999))), float(r["min"])] +
         [signo(r, k) * int(r["lado"]) for k in DISCRETAS] +
         [float(r[k]) * int(r["lado"]) for k in CONTINUAS] for r in L]
    return np.array(X, float), np.array([int(r["gana"]) for r in L], float)


def logistica(X, y, iters=3000, lr=0.5, l2=1e-3):
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = np.c_[np.ones(len(X)), (X - mu) / sd]
    b = np.zeros(Z.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-Z @ b))
        b -= lr * (Z.T @ (p - y) / len(y) + l2 * np.r_[0, b[1:]])
    return lambda Xn: 1 / (1 + np.exp(-np.c_[np.ones(len(Xn)), (Xn - mu) / sd] @ b)), b


def logloss(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def combinado(L, w):
    ent = [r for r in L if r["tramo"] < TRAMOS - 1]
    pru = [r for r in L if r["tramo"] == TRAMOS - 1]
    Xe, ye = matriz(ent)
    Xp, yp = matriz(pru)
    solo_p, _ = logistica(Xe[:, :2], ye)
    todo, b = logistica(Xe, ye)
    a, c = solo_p(Xp[:, :2]), todo(Xp)
    print(f"\n== {w}m: modelo combinado (entrena {len(ent)}, prueba {len(pru)} de los últimos 60 días)")
    print(f"  log-loss  solo probabilidad {logloss(a, yp):.4f}  |  probabilidad + contexto {logloss(c, yp):.4f}  (menor = mejor)")
    print(f"  acierto con todas las señales: {100 * yp.mean():.1f}%")
    for cob in (0.7, 0.5, 0.3, 0.15):
        n = int(len(yp) * cob)
        sa, sc = yp[np.argsort(-a)[:n]].mean(), yp[np.argsort(-c)[:n]].mean()
        print(f"  quedándose con el {int(cob * 100):>3}% mejor: solo probabilidad {100 * sa:.1f}%  |  con contexto {100 * sc:.1f}%")
    nombres = ["logit_p", "minuto"] + DISCRETAS + list(CONTINUAS)
    peso = sorted(zip(b[1:], nombres), key=lambda x: -abs(x[0]))[:8]
    print("  pesos más grandes (+ = ayuda a ganar):", ", ".join(f"{n} {v:+.2f}" for v, n in peso))


def main():
    R = cargar(sys.argv[1])
    for w in (5, 15):
        L = [r for r in R if int(r["w"]) == w and r["lado"] not in ("0", "")]
        base = [int(r["gana"]) for r in L]
        print(f"\n######## {w}m: {len(L)} bloqueos, acierto base {pct(base)}; por tramo:",
              " ".join(pct([int(r['gana']) for r in L if r['tramo'] == t]) for t in range(TRAMOS)))
        por_concepto(L, w)
        direccion_pura(R, w)
        combinado(L, w)


if __name__ == "__main__":
    main()
