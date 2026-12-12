"""Filtro de impulso: saltar la ventana o esperar a que el impulso se calme. Uso: python3 probar_filtro.py velas_1m.csv"""
import math
import sys

from simular import LOCK_AFTER, Z_LOCK, cargar, prom4
from contexto import minutos_efectivos, prob_up, sigma1

MOM5, MOM15 = 0.5, 0.6


def impulso(V, j, sig):
    c = [b["c"] for b in V[j - 15:j]]
    m5 = math.log(c[-1] / c[-5]) / (sig * math.sqrt(5))
    m15 = math.log(c[-1] / c[-15]) / (sig * math.sqrt(15))
    return abs(m5) >= MOM5 or abs(m15) >= MOM15


def cruce(b, obj, lim):
    arriba, abajo = obj * math.exp(lim), obj * math.exp(-lim)
    if b["o"] >= arriba or b["o"] <= abajo:
        return b["o"]
    if b["h"] >= arriba and b["l"] <= abajo:
        return arriba if arriba - b["o"] <= b["o"] - abajo else abajo
    if b["h"] >= arriba:
        return arriba
    if b["l"] <= abajo:
        return abajo
    return None


def main():
    V = cargar(sys.argv[1])
    t0 = V[0]["t"]
    for w in (5, 15):
        res = {"sin filtro": [], "saltar": [], "esperar": []}
        paso = w * 60
        st = (t0 + 2 * 86400) // paso * paso
        while st < V[-1]["t"] - paso:
            i = (st - t0) // 60
            obj = prom4(V[i - 1])
            sube = prom4(V[i + w - 1]) >= obj
            primero = esperado = None
            for k in range(int(LOCK_AFTER * w), w):
                j = i + k
                sig = sigma1([x["c"] for x in V[j - 61:j]])
                seg = (w - k) * 60 - 30
                px = cruce(V[j], obj, Z_LOCK * sig * math.sqrt(minutos_efectivos(seg)))
                if px is None:
                    continue
                lado = prob_up(px, obj, sig, seg) >= 0.5
                if primero is None:
                    primero = (lado, impulso(V, j, sig))
                if not impulso(V, j, sig):
                    esperado = lado
                    break
            if primero:
                res["sin filtro"].append(primero[0] == sube)
                if not primero[1]:
                    res["saltar"].append(primero[0] == sube)
            if esperado is not None:
                res["esperar"].append(esperado == sube)
            st += paso
        n = len(res["sin filtro"])
        print(f"{w}m: " + " | ".join(f"{k} {100 * sum(v) / len(v):.1f}% ({len(v)}, {100 * len(v) / n:.0f}%)" for k, v in res.items()))


if __name__ == "__main__":
    main()
