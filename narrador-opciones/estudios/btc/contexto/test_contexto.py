"""Pruebas: el contexto no mira el futuro y la estructura reconoce tendencias simples. python3 -m pytest o python3 test_contexto.py"""
import copy
import random

from contexto import estructura
from simular import Datos


def velas(n, seed=1):
    random.seed(seed)
    V, px = [], 90000.0
    for i in range(n):
        o = px
        px *= 1 + random.gauss(0, 0.0008)
        V.append({"t": 1_800_000_000 - 1_800_000_000 % 900 + i * 60, "o": o, "h": max(o, px) * 1.0002,
                  "l": min(o, px) * 0.9998, "c": px, "v": random.random() * 10})
    return V


def test_sin_mirar_el_futuro():
    V = velas(3000)
    T = V[2000]["t"]
    a, _ = Datos(V).ctx(T)
    W = copy.deepcopy(V)
    for b in W[2000:]:   # cambia todo lo que pasa desde T
        b.update(o=b["o"] * 1.05, h=b["h"] * 1.07, l=b["l"] * 0.95, c=b["c"] * 1.06, v=999)
    b, _ = Datos(W).ctx(T)
    assert a == b


def test_tendencia_alcista():
    B = []
    for i in range(60):   # zigzag que sube: máximos y mínimos más altos
        base = 100 + i * 0.5 + (3 if i % 6 < 3 else 0)
        B.append({"t": i, "o": base, "h": base + 1, "l": base - 1, "c": base + 0.2, "v": 1})
    tend, bos, _, _ = estructura(B)
    assert tend == 1 and bos == 1


if __name__ == "__main__":
    test_sin_mirar_el_futuro(); test_tendencia_alcista(); print("ok")
