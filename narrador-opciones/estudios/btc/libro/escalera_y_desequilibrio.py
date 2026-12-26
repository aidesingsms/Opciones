#!/usr/bin/env python3
"""Estudio (26-dic-2026), solo lectura, con el libro de pm-grabador (Polymarket US, BTC 5m/15m, cada ~3 s).

Reglas fijadas ANTES de ver resultados:
A) ESCALERA: 1 contrato por centavo (0.01–0.99) en UP y DOWN, solo por debajo de la oferta (maker), una vez por nivel y
   ventana, desde el inicio hasta que faltan 60 s; se mantiene hasta liquidar. Tres supuestos de llenado:
     atraviesa = la oferta baja por debajo del nivel (prudente) · toca = la oferta llega al nivel ·
     primero_en_fila = el nivel llega a ser la mejor demanda (techo optimista: siempre nos llenan primero).
   Pasa si 'atraviesa' o 'toca' da resultado medio por ventana > 0 con t >= 2 y las dos mitades de días positivas.
B) DESEQUILIBRIO (5 niveles): en momentos fijos, entrar al lado con |deseq| >= 0.3 al precio para 10 contratos, con
   comisión de taker, y mantener. Pasa con media > 0, t >= 2 y las dos mitades positivas.
C) SEÑAL ACTUAL: primera lectura con lock del Narrador y precio para 10 en 0.85–0.93; desequilibrio a favor vs en contra.
Ventanas útiles: liquidadas, primera lectura en el primer 20 % y sin huecos de más de 15 s hasta los últimos 60 s."""
import csv
import glob
import gzip
import math
import sys
from collections import defaultdict

DUR = {"5m": 300, "15m": 900}
FIN_ESCALERA, HUECO_MAX, UMBRAL = 60, 15, 0.3
MOMENTOS = {"5m": (240, 180, 120, 60), "15m": (780, 600, 420, 300, 120)}
THETA = float(sys.argv[2]) if len(sys.argv) > 2 else 0.05


def num(x):
    return float(x) if x not in ("", None) else None


def cargar(carpeta):
    libros, liq = defaultdict(list), {}
    for ruta in sorted(glob.glob(f"{carpeta}/*.csv.gz")):
        with gzip.open(ruta, "rt") as fh:
            for r in csv.DictReader(fh):
                if r["tipo"] == "liquidacion":
                    liq[r["slug"]] = num(r["settlement"])
                elif r["seg_restantes"] != "":
                    libros[(r["ventana"], r["slug"])].append(
                        (float(r["seg_restantes"]), num(r["b1_px"]), num(r["o1_px"]), num(r["bid10"]), num(r["ask10"]),
                         num(r["deseq"]), r["lock"], r["ts_utc"][:10]))
    return libros, liq


def util(filas, dur):
    s = [f[0] for f in filas]
    if s[0] < dur * 0.8 or s[-1] > FIN_ESCALERA:
        return False
    return all(a - b <= HUECO_MAX for a, b in zip(s, s[1:]) if a > FIN_ESCALERA)


def escalera(filas, gana_up, modo):
    """(resultado, contratos, costo, contratos emparejados) de una ventana. Precios en centavos enteros."""
    llenos = {"UP": set(), "DOWN": set()}
    puesto = None
    for seg, b, o, *_ in filas:
        if seg < FIN_ESCALERA or b is None or o is None:
            continue
        lados = {"UP": (round(b * 100), round(o * 100)), "DOWN": (100 - round(o * 100), 100 - round(b * 100))}
        if puesto:
            for lado, (dem, of) in lados.items():
                piso = {"atraviesa": of + 1, "toca": of, "primero_en_fila": dem}[modo]
                llenos[lado].update(range(max(piso, 1), puesto[lado] + 1))
        # órdenes vivas: todo nivel por debajo de la oferta actual
        puesto = {lado: min(of - 1, 99) for lado, (_, of) in lados.items()}
    nu, nd = len(llenos["UP"]), len(llenos["DOWN"])
    costo = (sum(llenos["UP"]) + sum(llenos["DOWN"])) / 100
    return (nu if gana_up else nd) - costo, nu + nd, costo, min(nu, nd)


def stats(pares):
    """pares: [(dia, valor)] → n, media, t, mitad 1, mitad 2, días positivos."""
    v = [x for _, x in pares]
    n = len(v)
    if n < 2:
        return f"n={n}"
    m = sum(v) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in v) / (n - 1))
    dias = sorted({d for d, _ in pares})
    corte = dias[len(dias) // 2]
    media = lambda L: sum(L) / len(L) if L else float("nan")
    pordia = defaultdict(float)
    for d, x in pares:
        pordia[d] += x
    return (f"n={n:5d} media={m:+.4f} t={m / (sd / math.sqrt(n)) if sd else 0:+.2f} "
            f"mitades={media([x for d, x in pares if d < corte]):+.4f}/{media([x for d, x in pares if d >= corte]):+.4f} "
            f"días+={sum(x > 0 for x in pordia.values())}/{len(pordia)}")


def compra(fila, lado):
    """Precio para 10 contratos del lado, más comisión de taker."""
    _, _, _, b10, a10, *_ = fila
    p = a10 if lado == "UP" else (None if b10 is None else 1 - b10)
    return None if p is None or not 0 < p < 1 else (p, THETA * p * (1 - p))


def main():
    libros, liq = cargar(sys.argv[1])
    print("comisión taker θ =", THETA)
    for ven, dur in DUR.items():
        W = [(s, f, liq[s]) for (v, s), f in libros.items() if v == ven and liq.get(s) in (0.0, 1.0)]
        W = [(s, f, g == 1.0) for s, f, g in W if util(f, dur)]
        ok = [((f[-1][1] + f[-1][2]) / 2 > 0.5) == g for _, f, g in W if f[-1][1] is not None and f[-1][2] is not None]
        print(f"\n===== {ven}: {len(W)} ventanas útiles de {sum(v == ven for v, _ in libros)}; "
              f"último precio coincide con la liquidación {sum(ok) / max(len(ok), 1):.1%}")
        print("A) escalera, US$ por ventana con 1 contrato por centavo")
        for modo in ("atraviesa", "toca", "primero_en_fila"):
            R = [(f[0][7], *escalera(f, g, modo)) for _, f, g in W]
            N, C = sum(r[2] for r in R), sum(r[3] for r in R)
            print(f"  {modo:16s}", stats([(r[0], r[1]) for r in R]),
                  f"| gana {sum(r[1] > 0 for r in R) / max(len(R), 1):.0%} costo medio {C / max(len(R), 1):.1f} "
                  f"por contrato {sum(r[1] for r in R) / max(N, 1):+.4f} emparejados {2 * sum(r[4] for r in R) / max(N, 1):.0%}")
        print(f"B) desequilibrio |d|>={UMBRAL}, por contrato")
        for m in MOMENTOS[ven]:
            sig, mov = [], []
            for _, f, g in W:
                c = min(f, key=lambda x: abs(x[0] - m))
                if abs(c[0] - m) > 6 or c[5] is None or abs(c[5]) < UMBRAL:
                    continue
                lado = "UP" if c[5] > 0 else "DOWN"
                p = compra(c, lado)
                if p:
                    sig.append((c[7], (g == (lado == "UP")) - p[0] - p[1]))
                f2 = min(f, key=lambda x: abs(x[0] - (m - 20)))
                if None not in (c[1], c[2], f2[1], f2[2]) and abs(f2[0] - (m - 20)) <= 6:
                    mov.append((c[7], ((f2[1] + f2[2]) - (c[1] + c[2])) / 2 * (1 if lado == "UP" else -1)))
            print(f"  faltan {m:3d}s hasta el final:", stats(sig), "\n              precio a +20 s:", stats(mov))
        print("C) señal actual 0.85–0.93, por contrato, según desequilibrio")
        G = {"a favor": [], "en contra": []}
        for _, f, g in W:
            for c in f:
                if c[6] not in ("UP", "DOWN") or c[5] is None:
                    continue
                p = compra(c, c[6])
                if p and 0.85 <= p[0] <= 0.93:
                    G["a favor" if (c[5] > 0) == (c[6] == "UP") else "en contra"].append(
                        (c[7], (g == (c[6] == "UP")) - p[0] - p[1]))
                    break
        for k, L in G.items():
            print(f"  {k:9s}", stats(L))


if __name__ == "__main__":
    main()
