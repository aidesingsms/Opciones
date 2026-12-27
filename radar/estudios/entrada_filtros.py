"""¿Qué distingue a las rupturas buenas? Toma TODAS las rupturas del rango y de la banda (sin filtros de volumen, EMAs, VWAP,
order block, tamaño ni 2.ª vela) y mide cada filtro por separado, los actuales y los que faltan. Solo lectura.
Entrada: cierre de la 2.ª vela. Salida: «protege» (+2 ATR, cede 25 %); también con la salida actual. Costo 0.10 ATR.
Todo se calcula con lo que se sabía al cierre de la 2.ª vela."""
import bisect
import random
import types
from collections import defaultdict

import salida_ganancia as G
R = G.R
# copia del módulo del radar sin la pausa de 6 velas: aquí la pausa se aplica después de filtrar, como en el servicio
_src = open(R.__file__).read()
assert _src.count("i - last_ign[d] >= 6") == 1
SIN_PAUSA = types.ModuleType("radar_sin_pausa")
SIN_PAUSA.__file__ = R.__file__
exec(compile(_src.replace("i - last_ign[d] >= 6", "True"), "radar_sin_pausa", "exec"), SIN_PAUSA.__dict__)
ABIERTO = {"vol_min": 0, "ext_min": 0, "ext_max": 99, "usar_tendencia": False, "usar_ob": False, "conf_min": -99, "saltar_muerta": False}


def media(x):
    return sum(x) / len(x) if x else float("nan")


def ema(xs, k):
    e, out = None, []
    for x in xs:
        e = x if e is None else e + 2 / (k + 1) * (x - e)
        out.append(e)
    return out


def contexto(m1):
    """Series por vela de 3 min de un ticker."""
    B = R.velas_3m(m1)
    c = [b["c"] for b in B]
    x = {"B": B, "t": [b["t"] for b in B], "e9": ema(c, 9), "e21": ema(c, 21), "e50": ema(c, 50), "vw": [], "ancho": [], "hod": [], "lod": []}
    pv = vv = 0.0
    dia = None
    for i, b in enumerate(B):
        if b["dia"] != dia:
            dia, pv, vv, hi, lo = b["dia"], 0.0, 0.0, -1e9, 1e9
        x["hod"].append(hi)
        x["lod"].append(lo)                       # máximo/mínimo del día ANTES de esta vela
        hi, lo = max(hi, b["h"]), min(lo, b["l"])
        pv += (b["h"] + b["l"] + b["c"]) / 3 * b["v"]
        vv += b["v"]
        x["vw"].append(pv / vv if vv else b["c"])
        w = c[max(0, i - 14):i + 1]
        mu = media(w)
        x["ancho"].append(4 * (sum((q - mu) ** 2 for q in w) / len(w)) ** .5 / mu)
    x["dias"] = {}
    for b in B:
        d = x["dias"].setdefault(b["dia"], {"o": b["o"], "h": b["h"], "l": b["l"], "or_h": -1e9, "or_l": 1e9})
        d["h"], d["l"], d["c"] = max(d["h"], b["h"]), min(d["l"], b["l"]), b["c"]
        if b["m"] < 585:
            d["or_h"], d["or_l"] = max(d["or_h"], b["h"]), min(d["or_l"], b["l"])
    x["vol_hora"] = defaultdict(list)             # (día, volumen) por minuto del día
    for b in B:
        x["vol_hora"][b["m"]].append((b["dia"], b["v"]))
    # tendencia de 15 min: EMA 9 y 21 con velas cerradas
    x["t15"], x["c15"] = [], []
    for i, b in enumerate(B):
        if (b["m"] - 570) // 3 % 5 == 4:
            x["t15"].append(b["t"] + 180)
            x["c15"].append(b["c"])
    x["e15"] = list(zip(ema(x["c15"], 9), ema(x["c15"], 21)))
    return x


def rasgos(c, X):
    x, s, j = X[c["tk"]], c["s"], c["j"]
    B, d, a, i = x["B"], s["dir"], s["atr"], j - 1            # i = ruptura, j = 2.ª vela
    px, t_fin = B[j]["c"], B[j]["t"] + 180
    ds = sorted(x["dias"])
    n = ds.index(c["dia"])
    prev = [x["dias"][q] for q in ds[max(0, n - 10):n]]
    f = {"m": B[i]["m"], "vol": s["volr"], "ext": s["ext"], "mov": s["mov"], "ob": s["obd"], "riesgo": -c["stop"],
         "vwap_d": d * (s["precio"] - x["vw"][i]) / a, "vwap_pend": d * (x["vw"][i] - x["vw"][max(0, i - 5)]) / a,
         "ema_ok": d * (x["e9"][i] - x["e21"][i]) > 0 and d * (x["e21"][i] - x["e50"][i]) > 0,
         "e9_21": d * (x["e9"][i] - x["e21"][i]) > 0, "px_e50": d * (s["precio"] - x["e50"][i]) / a}
    k = i
    while k > 0 and i - k < 200 and d * (x["e9"][k] - x["e21"][k]) > 0:
        k -= 1
    f["cruce"] = i - k if f["e9_21"] else -1                   # velas desde el cruce 9/21 a favor
    cuerpo = B[i]["h"] - B[i]["l"]
    f["cuerpo"] = abs(B[i]["c"] - B[i]["o"]) / cuerpo if cuerpo else 0
    f["vol2"] = B[j]["v"] / B[i]["v"] if B[i]["v"] else 0
    ant = [v for q, v in x["vol_hora"][B[i]["m"]] if q < c["dia"]][-10:]
    f["rvol"] = B[i]["v"] / media(ant) if len(ant) >= 4 else None
    w = x["ancho"][max(0, i - 60):i]
    f["compr"] = media([q <= x["ancho"][i - 1] for q in w])    # percentil del ancho justo antes de romper
    f["abre"] = x["ancho"][i] / x["ancho"][i - 1]               # cuánto se abrió la banda en la vela de ruptura
    f["rango"] = (s["rhi"] - s["rlo"]) / a
    f["ext_dia"] = d * (s["precio"] - (x["hod"][i] if d == 1 else x["lod"][i])) > 0      # rompe el extremo del día
    hoy = x["dias"][c["dia"]]
    f["or"] = d * (px - (hoy["or_h"] if d == 1 else hoy["or_l"])) > 0
    if prev:
        y = prev[-1]
        f["ayer_c"] = d * (px - y["c"]) > 0
        f["ayer_x"] = d * (px - (y["h"] if d == 1 else y["l"])) > 0
        adr = media([(q["h"] - q["l"]) / q["c"] for q in prev])
        f["usado"] = (x["hod"][j] - x["lod"][j]) / px / adr if len(prev) >= 4 else None
    q = bisect.bisect_right(x["t15"], t_fin) - 1
    f["t15"] = d * (x["e15"][q][0] - x["e15"][q][1]) > 0 if q >= 21 else None
    for idx in ("SPY", "QQQ"):
        z = X[idx]
        u = bisect.bisect_left(z["t"], B[j]["t"])
        if c["tk"] == idx or u >= len(z["t"]) or z["t"][u] != B[j]["t"]:
            f[idx + "_vw"] = f[idx + "_30"] = f[idx + "_ema"] = None
            continue
        f[idx + "_vw"] = d * (z["B"][u]["c"] - z["vw"][u]) > 0
        f[idx + "_ema"] = d * (z["e9"][u] - z["e21"][u]) > 0
        f[idx + "_30"] = d * (z["B"][u]["c"] - z["B"][u - 10]["c"]) > 0
    return f


def rango(k, *cortes):
    c = [-1e9, *cortes, 1e9]
    return [(f"{k} {'<' + str(b) if a == -1e9 else '≥' + str(a) if b == 1e9 else f'{a}–{b}'}",
             lambda f, a=a, b=b: f.get(k) is not None and a <= f[k] < b) for a, b in zip(c, c[1:])]


def si(k):
    return [(f"{k} sí", lambda f: f.get(k) is True), (f"{k} no", lambda f: f.get(k) is False)]


GRUPOS = {
    "LO QUE YA USA": rango("vwap_d", 0, 2, 5) + si("ema_ok") + rango("vol", 1, 1.5, 2, 3) + rango("ob", 0.75, 2, 99) + rango("ext", .25, .5, 1, 1.5)
    + rango("mov", 0, .3, .7, 1.2),
    "LO QUE FALTA": rango("cruce", 0, 5, 15, 40) + rango("vwap_pend", 0, .25, .75) + rango("rvol", .7, 1, 1.5, 2.5) + rango("vol2", .6, .9, 1.2) + rango("compr", .2, .4, .7)
    + rango("abre", 1.1, 1.25, 1.5) + rango("rango", 2.5, 3.5, 5) + rango("cuerpo", .6, .8) + rango("riesgo", .5, 1, 1.5) + si("ext_dia") + si("or") + si("ayer_c")
    + si("ayer_x") + rango("usado", .5, .8, 1.1) + si("t15") + si("SPY_vw") + si("SPY_30") + si("SPY_ema") + si("QQQ_vw") + si("QQQ_30")
    + rango("m", 600, 630, 690, 720, 810, 870),
}


def linea(nom, sel, corte):
    v = [r["r"] for r in sel]
    a, b = [r["r"] for r in sel if r["dia"] < corte], [r["r"] for r in sel if r["dia"] >= corte]
    print(f"  {nom:<22}{len(v):5}{media([x > 0 for x in v]):6.0%}{media(v):+7.2f}{media(a):+8.2f}{media(b):+8.2f}{media([r['r0'] for r in sel]):+9.2f}")


def azar(X, conf, n=6000):
    """Entrar en una vela cualquiera de la ventana, dirección al azar, mismo stop y misma salida."""
    rnd, res = random.Random(3), []
    tks = list(X)
    while len(res) < n:
        tk = rnd.choice(tks)
        B = X[tk]["B"]
        j = rnd.randrange(60, len(B) - 1)
        if not 588 <= B[j]["m"] < 930:
            continue
        d, ent = rnd.choice((1, -1)), B[j]["c"]
        a = media([max(q["h"] - q["l"], abs(q["h"] - p["c"]), abs(q["l"] - p["c"])) for p, q in zip(B[j - 15:j], B[j - 14:j + 1])])
        g = lambda z: (z - ent) * d / a                       # noqa: E731
        v = [{"min": [(g(b["o"]), g(b["h"] if d == 1 else b["l"]), g(b["l"] if d == 1 else b["h"]), g(b["c"]))], "o": g(b["o"]), "c": g(b["c"])}
             for b in B[j + 1:j + 11] if b["dia"] == B[j]["dia"]]
        if v:
            res.append(G.salir({"v": v, "stop": g(B[j]["l"] if d == 1 else B[j]["h"])}, activa=2.0, cede=.25, contraria=False)[0] - G.COSTO)
    return res


def filas():
    conf = R.cfg()
    datos = G.cargar(conf["tickers"])
    X = {tk: contexto(m) for tk, m in datos.items()}
    out = []
    G.R = SIN_PAUSA
    casos = G.casos_de(datos, {**conf, **ABIERTO})
    G.R = R
    for c in casos:
        out.append({"tk": c["tk"], "dia": c["dia"], "lado": c["lado"], "t": c["s"]["t_ign"], "f": rasgos(c, X),
                    "r": G.salir(c, activa=2.0, cede=.25, contraria=False)[0] - G.COSTO, "r0": G.salir(c)[0] - G.COSTO})
    return out, X, conf


BASE = {"VWAP": lambda f: f["vwap_d"] > 0, "EMAs": lambda f: f["ema_ok"], "volumen >=1.5": lambda f: f["vol"] >= 1.5, "OB >=0.75": lambda f: f["ob"] >= .75,
        "ext 0.5-1": lambda f: .5 <= f["ext"] <= 1, "sin 12-13:30": lambda f: not 720 <= f["m"] < 810}


def elegir(F, filtros, mov=.3):
    """Aplica los filtros, después la pausa de 6 velas por ticker y lado, y al final la 2.ª vela (mismo orden que el servicio)."""
    ult, out = {}, []
    for r in sorted(F, key=lambda r: r["t"]):
        if not all(g(r["f"]) for g in filtros):
            continue
        k = (r["tk"], r["lado"], r["dia"])
        if r["t"] - ult.get(k, -9e9) < 6 * 180:
            continue
        ult[k] = r["t"]
        if r["f"]["mov"] >= mov:
            out.append(r)
    return out


def main():
    F, X, conf = filas()
    dias = sorted(X["SPY"]["dias"])
    corte = dias[len(dias) // 2]
    print(f"{len(F)} velas de ruptura sin filtros, {len(dias)} sesiones {dias[0]} a {dias[-1]}; mitades separadas en {corte}")
    z = azar(X, conf)
    print(f"Entrada al azar con la misma salida: {media(z):+.2f} R (n={len(z)})")
    print(f"\n  {'':<22}{'n':>5}{'ganan':>6}{'R':>7}{'1.ª mit':>8}{'2.ª mit':>8}{'R sal.act':>9}")
    B = list(BASE.values())
    linea("REGLA ACTUAL", elegir(F, B), corte)
    print("QUITANDO UN FILTRO (si R sube al quitarlo, ese filtro no ayuda)")
    for q in BASE:
        linea("sin " + q, elegir(F, [g for k, g in BASE.items() if k != q]), corte)
    linea("sin 2.ª vela", elegir(F, B, -99), corte)
    nucleo = [BASE["volumen >=1.5"]]
    linea("NÚCLEO: vol + 2.ª vela", elegir(F, nucleo), corte)
    for g, lst in GRUPOS.items():
        print("\n" + g + " (sobre el núcleo: volumen >=1.5 y 2.ª vela >=0.3)")
        for nom, fn in lst:
            linea(nom, [r for r in elegir(F, nucleo) if fn(r["f"])], corte)
    print("\nREGLA ACTUAL + UN FILTRO NUEVO")
    for nom, fn in GRUPOS["LO QUE FALTA"]:
        linea(nom, [r for r in elegir(F, B) if fn(r["f"])], corte)


if __name__ == "__main__":
    main()
