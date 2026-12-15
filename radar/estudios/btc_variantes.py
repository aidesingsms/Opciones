"""Variantes del patrón del radar para BTC, definidas ANTES de probar (cada una cambia una sola pieza):
  filtros:  sesión EE. UU. 9:30–16:00 ET · compresión previa (ancho de Bollinger en el 25 % más bajo de 100 velas)
            · tendencia de 1 h a favor (cierre de 1 h vs EMA 50 de 1 h)
  entradas: confirmación (cierre 2.ª vela, como el radar) · ruptura (cierre de la 1.ª vela, sin esperar)
            · límite en retroceso (orden límite al cierre de la vela de ruptura tras confirmarse, válida 3 velas)
  salidas:  1.ª vela contraria (Orlando) · stop móvil en el extremo de la vela anterior · cierre del otro lado de la EMA 9
Stop inicial: extremo de la vela de entrada (confirmación o ruptura). Máximo 30 min. Costos de perpetuo: maker 0.04 %,
taker 0.12 % ida y vuelta. Reporta 1.ª y 2.ª mitad y un período aparte si se da un segundo archivo.
Uso: python3 btc_variantes.py velas_1m.csv minutos [velas_1m_otro_periodo.csv]
"""
import random
import sys
import time

sys.path.insert(0, "/opt/opciones/radar/app")
sys.path.insert(0, "/root/analisis_radar")
import radar as R  # noqa: E402
from btc_bollinger import cargar, velas, sesion  # noqa: E402

COSTO = {"maker": 0.0004, "taker": 0.0012}


def preparar(ruta, tf):
    m1 = cargar(ruta)
    B = velas(m1, tf)
    idx = {}
    for i, x in enumerate(m1):
        idx.setdefault(x[0] // (tf * 60) * tf * 60, i)
    p = dict(R.cfg())
    p.update(ventana_ini="00:00", ventana_fin="24:00", saltar_muerta=False)
    sen, _ = R.calcular(B, p, time.time())
    sen = [s for s in sen if s.get("tipo", "SEÑAL") == "SEÑAL"]
    c = [b["c"] for b in B]
    a = 2 / 10
    e9, e = [], None
    for x in c:
        e = x if e is None else e + a * (x - e)
        e9.append(e)
    ancho = [None] * len(B)
    for i in range(14, len(B)):
        w = c[i - 14:i + 1]
        mu = sum(w) / 15
        ancho[i] = (sum((x - mu) ** 2 for x in w) / 15) ** 0.5 / mu
    # tendencia de 1 h: último cierre de 1 h completo vs su EMA 50
    h1, cur = [], None
    for t, o, h, l, cc, v in m1:
        k = t // 3600 * 3600
        if cur and cur[0] == k:
            cur[1] = cc
        else:
            cur = [k, cc]
            h1.append(cur)
    eh, e = {}, None
    for k, cc in h1:
        e = cc if e is None else e + (2 / 51) * (cc - e)
        eh[k] = (cc, e)
    return {"m1": m1, "B": B, "idx": idx, "sen": sen, "e9": e9, "ancho": ancho, "eh": eh, "tf": tf,
            "pos": {b["t"]: i for i, b in enumerate(B)}}


def filtros(D, s, f):
    B, i = D["B"], s["i"]
    if "eeuu" in f and sesion(B[i]) != "EE. UU. 9:30–16:00":
        return False
    if "compresion" in f:
        prev = [x for x in D["ancho"][max(0, i - 100):i - 1] if x]
        if not prev or D["ancho"][i - 1] is None or D["ancho"][i - 1] > sorted(prev)[len(prev) // 4]:
            return False
    if "tendencia1h" in f:
        k = B[i]["t"] // 3600 * 3600 - 3600
        if k not in D["eh"]:
            return False
        cc, e = D["eh"][k]
        if (cc - e) * s["dir"] <= 0:
            return False
    return True


def operar(D, s, entrada, salida, d):
    B, m1, idx, tf = D["B"], D["m1"], D["idx"], D["tf"]
    paso, lim = tf * 60, max(2, 30 // tf)
    i = s["i"]
    if entrada == "ruptura":
        j, ent = i, B[i]["c"]
    else:
        if s["estado"] != "CONFIRMADA":
            return None
        j = D["pos"][s["t_conf"]]
        ent = B[j]["c"]
        if entrada == "limite":            # orden límite al cierre de la vela de ruptura, válida 3 velas
            obj_ent, hecho = s["precio"], None
            for k in range(j + 1, min(j + 4, len(B))):
                if (B[k]["l"] <= obj_ent) if d == 1 else (B[k]["h"] >= obj_ent):
                    hecho = k
                    break
            if hecho is None:
                return None
            j, ent = hecho, obj_ent
    stop = B[j]["l"] if d == 1 else B[j]["h"]
    if (ent - stop) * d <= 0:
        stop = ent - d * s["atr"]
    for k in range(j + 1, min(j + 1 + lim, len(B))):
        b = B[k]
        a0 = D["idx"].get(b["t"], 0)
        for t, o, h, l, c, v in m1[a0:a0 + tf]:
            if t >= b["t"] + paso:
                break
            if (l <= stop) if d == 1 else (h >= stop):
                return d * (stop - ent) / ent, d * (stop - ent) / s["atr"]
        if salida == "contraria" and ((b["c"] < b["o"]) if d == 1 else (b["c"] > b["o"])):
            return d * (b["c"] - ent) / ent, d * (b["c"] - ent) / s["atr"]
        if salida == "ema9" and (b["c"] - D["e9"][k]) * d < 0:
            return d * (b["c"] - ent) / ent, d * (b["c"] - ent) / s["atr"]
        if salida == "movil":
            nuevo = b["l"] if d == 1 else b["h"]
            stop = max(stop, nuevo) if d == 1 else min(stop, nuevo)
    k = min(j + lim, len(B) - 1)
    return d * (B[k]["c"] - ent) / ent, d * (B[k]["c"] - ent) / s["atr"]


VARIANTES = [
    ("base: 24 h, confirmación, vela contraria", (), "confirmacion", "contraria"),
    ("solo EE. UU.", ("eeuu",), "confirmacion", "contraria"),
    ("compresión previa", ("compresion",), "confirmacion", "contraria"),
    ("tendencia de 1 h a favor", ("tendencia1h",), "confirmacion", "contraria"),
    ("entrada en la ruptura", (), "ruptura", "contraria"),
    ("entrada límite en retroceso", (), "limite", "contraria"),
    ("salida stop móvil vela anterior", (), "confirmacion", "movil"),
    ("salida cierre vs EMA 9", (), "confirmacion", "ema9"),
    ("EE. UU. + compresión", ("eeuu", "compresion"), "confirmacion", "contraria"),
    ("EE. UU. + tendencia 1 h", ("eeuu", "tendencia1h"), "confirmacion", "contraria"),
    ("EE. UU. + entrada límite", ("eeuu",), "limite", "contraria"),
    ("EE. UU. + stop móvil", ("eeuu",), "confirmacion", "movil"),
    ("EE. UU. + EMA 9", ("eeuu",), "confirmacion", "ema9"),
]


def evaluar(D, filtro_dias=None, azar=False):
    out = {}
    rnd = random.Random(11)
    for nombre, f, ent, sal in VARIANTES:
        F = []
        for s in D["sen"]:
            if filtro_dias and not filtro_dias(s["dia"]):
                continue
            if not filtros(D, s, f):
                continue
            d = rnd.choice((1, -1)) if azar else s["dir"]
            r = operar(D, s, ent, sal, d)
            if r:
                F.append(r)
        out[nombre] = F
    return out


def linea(F, costo):
    if not F:
        return "     —      "
    return f"{len(F):4d} {sum(x[1] for x in F) / len(F):+.2f}R {(sum(x[0] for x in F) / len(F) - costo) * 100:+.3f}%"


def main():
    tf = int(sys.argv[2])
    D = preparar(sys.argv[1], tf)
    dias = sorted({b["dia"] for b in D["B"]})
    mitad = dias[len(dias) // 2]
    A = evaluar(D, lambda d: d < mitad)
    Bm = evaluar(D, lambda d: d >= mitad)
    Z = evaluar(D, azar=True)
    print(f"BTC {tf} min · {dias[0]} a {dias[-1]} · 1.ª parte hasta {mitad} · columnas: n, R antes de costo, % neto por operación con costo maker")
    print(f"{'variante':<38}{'1.ª parte (elegir)':>26}{'2.ª parte (verificar)':>26}{'azar (todo el período)':>26}")
    for nombre, *_ in VARIANTES:
        print(f"{nombre:<38}{linea(A[nombre], COSTO['maker']):>26}{linea(Bm[nombre], COSTO['maker']):>26}{linea(Z[nombre], COSTO['maker']):>26}")
    if len(sys.argv) > 3:
        D2 = preparar(sys.argv[3], tf)
        dias2 = sorted({b["dia"] for b in D2["B"]})
        P = evaluar(D2)
        print(f"\nPeríodo anterior, no usado para elegir ({dias2[0]} a {dias2[-1]}):")
        for nombre, *_ in VARIANTES:
            print(f"{nombre:<38}{'maker ' + linea(P[nombre], COSTO['maker']):>32}{'   taker ' + linea(P[nombre], COSTO['taker']):>34}")


if __name__ == "__main__":
    main()
