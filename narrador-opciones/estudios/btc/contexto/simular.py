"""Fase 1 contexto: reconstruye cada ventana 5m/15m con velas de 1 min, simula el bloqueo de Narrador (p >= 0.80
después del 35 %, revisado al cierre de cada minuto) y guarda el contexto de mercado al bloquear y al inicio de la ventana.
Uso: python3 simular.py velas_1m.csv salida.csv"""
import csv
import math
import sys

from contexto import agrupar, contexto, minutos_efectivos, prob_up, sigma1

LOCK, LOCK_AFTER = 0.80, 0.35
Z_LOCK = 0.8416212335729143   # Φ⁻¹(0.80)
HISTORIA = 130          # velas de cada temporalidad que recibe el contexto
DIAS_PREVIOS = 2        # se salta el arranque para tener historia de 15m


def cargar(ruta):
    with open(ruta) as f:
        V = [{"t": int(r["t"]), **{k: float(r[k]) for k in "ohlcv"}} for r in csv.DictReader(f)]
    for a, b in zip(V, V[1:]):
        if b["t"] - a["t"] != 60:
            raise ValueError(f"hueco en las velas en t={a['t']}")
    return V


def prom4(b):
    return (b["o"] + b["h"] + b["l"] + b["c"]) / 4


class Datos:
    def __init__(self, V):
        self.V, self.t0 = V, V[0]["t"]
        self.V5, self.V15 = agrupar(V, 5), agrupar(V, 15)

    def cerradas(self, B, n, T):
        """velas de n min que ya cerraron en T (sin mirar el futuro)"""
        j = (T - B[0]["t"]) // (n * 60)
        return B[max(0, j - HISTORIA):j]

    def ctx(self, T):
        i = (T - self.t0) // 60
        V1 = self.V[i - HISTORIA:i]
        sig = sigma1([b["c"] for b in V1])
        return contexto(V1, self.cerradas(self.V5, 5, T), self.cerradas(self.V15, 15, T), V1[-1]["c"], sig), sig


def ventana(D, w, st):
    """fila de la ventana o None si no hubo bloqueo"""
    i = (st - D.t0) // 60
    obj = prom4(D.V[i - 1])
    sube = prom4(D.V[i + w - 1]) >= obj
    fila = {"w": w, "st": st, "sube": int(sube)}
    ini, _ = D.ctx(st)
    fila.update({"i_" + k: round(v, 4) for k, v in ini.items()})
    for k in range(int(LOCK_AFTER * w), w):
        # el servidor bloquea en el primer segundo con p >= 0.80: se busca el cruce dentro de la vela del minuto k
        T = st + k * 60
        j = i + k
        b = D.V[j]
        sig = sigma1([x["c"] for x in D.V[j - 61:j]])
        seg = (w - k) * 60 - 30   # mitad del minuto
        lim = Z_LOCK * sig * math.sqrt(minutos_efectivos(seg))
        arriba, abajo = obj * math.exp(lim), obj * math.exp(-lim)
        if b["o"] >= arriba or b["o"] <= abajo:      # ya estaba pasado al abrir el minuto
            px = b["o"]
        elif b["h"] >= arriba and b["l"] <= abajo:   # cruzó los dos lados: se toma el más cercano a la apertura
            px = arriba if arriba - b["o"] <= b["o"] - abajo else abajo
        elif b["h"] >= arriba:
            px = arriba
        elif b["l"] <= abajo:
            px = abajo
        else:
            continue
        p = prob_up(px, obj, sig, seg)
        lado = 1 if p >= 0.5 else -1
        ctx, _ = D.ctx(T)
        fila.update({"min": k, "lado": lado, "p": round(max(p, 1 - p), 4), "gana": int(sube == (lado == 1)),
                     "dist": round(math.log(px / obj) / sig, 3), "px": round(px, 2)})
        fila.update({k2: round(v, 4) for k2, v in ctx.items()})
        return fila
    fila.update({"min": "", "lado": 0, "p": "", "gana": ""})
    return fila


def main():
    D = Datos(cargar(sys.argv[1]))
    filas = []
    for w in (5, 15):
        paso = w * 60
        st = (D.t0 + DIAS_PREVIOS * 86400) // paso * paso
        fin = D.V[-1]["t"] - paso
        while st < fin:
            filas.append(ventana(D, w, st))
            st += paso
    campos = list(dict.fromkeys(k for f in filas for k in f))
    with open(sys.argv[2], "w", newline="") as f:
        wr = csv.DictWriter(f, campos)
        wr.writeheader()
        wr.writerows(filas)
    print("ventanas", len(filas), "con bloqueo", sum(1 for f in filas if f["lado"]))


if __name__ == "__main__":
    main()
