"""Comprueba en TradingView (31-ago a 12-nov-2026) los filtros que salieron de entrada_filtros.py. Datos: tv_filtros.json.
Rupturas con volumen >=1.5 y 2.ª vela >=0.3 (hasta 60 por ticker); 'regla' = las que además pasan todos los filtros actuales."""
import bisect
import json
import random
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo
TK = "SPY QQQ IWM TSLA AAPL AMZN GOOGL MSFT META AMD MRVL MSTR PLTR MU SPCX NVDA".split()
COSTO = 0.10
J = json.load(open("tv_filtros.json"))
SPY = sorted((int(x) // 10, int(x) % 10) for x in J["spy"])
ST = [x[0] for x in SPY]


def media(x):
    return sum(x) / len(x) if x else float("nan")


def leer():
    out = []
    for i, tk in enumerate(TK):
        A, B, C = J["plots"][3 * i:3 * i + 3]
        assert len(A) == len(B) == len(C)
        for a, b, c in zip(A, B, C):
            t, b, c = int(a) // 10000, f"{int(b):013d}", f"{int(c):011d}"
            h = datetime.fromtimestamp(t * 60, ZoneInfo("America/New_York"))
            fl = int(c[6:]) % 100
            d = 1 if fl & 16 else -1
            k = bisect.bisect_right(ST, t + 3) - 1
            us = int(c[6:]) // 100 / 100
            out.append({"tk": tk, "t": t, "dia": h.strftime("%Y-%m-%d"), "m": h.hour * 60 + h.minute, "lado": d, "regla": int(a) % 10000 >= 1000,
                        "n": int(a) % 1000, "r0": int(b[:4]) / 100 - 50 - COSTO, "r": int(b[4:8]) / 100 - 50 - COSTO, "vol2": int(b[8:11]) / 100,
                        "cuerpo": int(b[11:]) / 99, "ext": int(c[:3]) / 100, "abre": int(c[3:6]) / 100, "usado": us if us < 9.99 else None,
                        "emas": bool(fl & 1), "vwap": bool(fl & 2), "ob": bool(fl & 4), "e9_21": bool(fl & 8),
                        "spy": None if tk == "SPY" or k < 0 else (SPY[k][1] == 1) == (d == 1)})
    return sorted(out, key=lambda r: r["t"])


def pausa(F):
    ult, out = {}, []
    for r in F:
        k = (r["tk"], r["lado"], r["dia"])
        if r["t"] - ult.get(k, -999) >= 18:
            ult[k] = r["t"]
            out.append(r)
    return out


PRUEBAS = {
    "VWAP a favor": lambda r: r["vwap"], "EMAs 9/21/50 a favor": lambda r: r["emas"], "OB >=0.75": lambda r: r["ob"],
    "ext 0.5-1": lambda r: .5 <= r["ext"] <= 1, "fuera de 12-13:30": lambda r: not 720 <= r["m"] < 810,
    "antes de 14:30": lambda r: r["m"] < 870, "2.ª vela vol >=0.6x": lambda r: r["vol2"] >= .6, "cuerpo >=60 %": lambda r: r["cuerpo"] >= .6,
    "banda abre >=1.1x": lambda r: r["abre"] >= 1.1, "banda abre >=1.25x": lambda r: r["abre"] >= 1.25, "día ya movió >=50 %": lambda r: None if r["usado"] is None else r["usado"] >= .5,
    "SPY 9/21 a favor": lambda r: r["spy"],
}


def tabla(F, tit):
    print(f"\n{tit}: n={len(F)} R={media([r['r'] for r in F]):+.2f} (salida actual {media([r['r0'] for r in F]):+.2f})")
    print(f"  {'':<24}{'cumple n':>9}{'R':>7}{'no n':>7}{'R':>7}{'dif':>7}  IC90 dif")
    rnd = random.Random(5)
    for nom, fn in PRUEBAS.items():
        si, no = [r for r in F if fn(r) is True], [r for r in F if fn(r) is False]
        if not si or not no:
            continue
        dias = defaultdict(lambda: ([], []))
        for q, L in enumerate((si, no)):
            for r in L:
                dias[r["dia"]][q].append(r["r"])
        D, bs = list(dias.values()), []
        for _ in range(3000):
            z = rnd.choices(D, k=len(D))
            a, b = [x for y in z for x in y[0]], [x for y in z for x in y[1]]
            if a and b:
                bs.append(media(a) - media(b))
        bs.sort()
        a, b = media([r["r"] for r in si]), media([r["r"] for r in no])
        print(f"  {nom:<24}{len(si):9}{a:+7.2f}{len(no):7}{b:+7.2f}{a - b:+7.2f}  [{bs[len(bs) // 20]:+.2f}, {bs[-len(bs) // 20]:+.2f}]")


if __name__ == "__main__":
    F = leer()
    print(len(F), "rupturas", F[0]["dia"], F[-1]["dia"], "· detectadas:", sum({r["tk"]: r["n"] for r in F}.values()))
    tabla(pausa(F), "NÚCLEO (volumen + 2.ª vela)")
    tabla([r for r in F if r["regla"]], "REGLA ACTUAL")
