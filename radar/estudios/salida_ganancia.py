"""¿Conviene tomar la ganancia antes de que el precio retroceda? Compara salidas sobre las MISMAS señales confirmadas del radar.
Solo lectura. Une Tradier (lab + analisis_radar) y la bodega de Webull; una sola fuente por ticker y día.
Entrada: cierre de la 2.ª vela. R en ATR de la vela de ruptura. Costo 0.10 ATR por operación.
Dentro del minuto: primero el stop (calculado con lo visto hasta el minuto anterior), después el objetivo.
Las reglas se eligen con el primer 60 % de los días y se comprueban con el resto.
Uso: python3 salida_ganancia.py"""
import json
import os
import random
import sqlite3
import sys
import time
from collections import defaultdict
from datetime import datetime

sys.path.insert(0, "/opt/opciones/radar/app")
import radar as R  # noqa: E402

LAB = "/opt/opciones/lab/datos/velas"
TRADIER = "/root/analisis_radar/velas_1m.json"
BODEGA = "/opt/opciones/narrador-opciones/datos/narrador_opciones.db"
COSTO, MAX_VELAS, PARTE_ELEGIR, MIN_VELAS_DIA = 0.10, 10, 0.6, 180


def cargar(tks):
    """{ticker: velas de 1 min}, solo sesión regular; por día gana la fuente con más velas (empate: Tradier)."""
    con = sqlite3.connect(f"file:{BODEGA}?mode=ro", uri=True)
    viejo = json.load(open(TRADIER))
    out = {}
    for tk in tks:
        ruta = f"{LAB}/{tk}.json"
        fuentes = [viejo.get(tk, []), json.load(open(ruta)) if os.path.exists(ruta) else [],
                   [(t // 1000, *x) for t, *x in con.execute("SELECT t,o,h,l,c,v FROM barras_v WHERE tk=? ORDER BY t", (tk,))]]
        dias = {}
        for f in fuentes:
            por_dia = defaultdict(dict)
            for x in f:
                d = datetime.fromtimestamp(x[0], R.ET)
                if 570 <= d.hour * 60 + d.minute < 960:
                    por_dia[d.strftime("%Y-%m-%d")][x[0]] = tuple(x)
            for dia, v in por_dia.items():
                if len(v) >= MIN_VELAS_DIA and len(v) > len(dias.get(dia, ())):
                    dias[dia] = v
        out[tk] = [v[t] for _, v in sorted(dias.items()) for t in sorted(v)]
    return out


def casos_de(datos, conf):
    casos = []
    for tk, m1 in datos.items():
        B = R.velas_3m(m1)
        por_t = {x[0]: x for x in m1}
        sen, extra = R.calcular(B, conf, time.time())
        for s in sen:
            if s["estado"] != "CONFIRMADA" or s["tipo"] != "SEÑAL":
                continue
            j = next(k for k, b in enumerate(B) if b["t"] == s["t_conf"])
            velas = [b for b in B[j + 1:j + 1 + MAX_VELAS] if b["dia"] == s["dia"]]
            if not velas:
                continue
            d, atr, ent = s["dir"], s["atr"], s["px_conf"]
            f = lambda px: (px - ent) * d / atr                       # noqa: E731  todo en ATR a favor
            pasos = []
            for k, b in enumerate(velas):
                mins = [por_t[b["t"] + 60 * q] for q in range(3) if b["t"] + 60 * q in por_t]
                bb = extra["ind"][j + 1 + k]["bb"]
                banda = bb[1] if d == 1 else bb[2]
                pasos.append({"min": [(f(o), f(h if d == 1 else l), f(l if d == 1 else h), f(c)) for _, o, h, l, c, _ in mins],
                              "o": f(b["o"]), "c": f(b["c"]), "dentro": f(b["c"]) < f(banda)})
            casos.append({"tk": tk, "dia": s["dia"], "hora": R.hora(s["t_ign"]), "lado": s["lado"], "stop": f(s["stop"]), "v": pasos, "s": s, "j": j})
    return casos


def salir(caso, obj=None, activa=None, cede=None, be=None, m1=None, contraria=True, banda=False, piso=0.0):
    """obj: objetivo fijo · activa/cede: al ir +activa, sale si devuelve la fracción `cede` del máximo · be: stop a la entrada
    al ir +be · m1: al ir +m1, sale en la 1.ª vela de 1 min en contra · contraria: 1.ª vela de 3 min en contra ·
    banda: sale cuando la vela de 3 min cierra otra vez dentro de la banda."""
    mejor, stop, ult = 0.0, caso["stop"], 0.0
    for b in caso["v"]:
        for o, fav, adv, c in b["min"]:
            nivel = stop
            if be is not None and mejor >= be:
                nivel = max(nivel, piso)
            if activa is not None and mejor >= activa:
                nivel = max(nivel, mejor * (1 - cede))
            if adv <= nivel:
                return min(o, nivel), mejor
            if obj is not None and fav >= obj:
                return max(o, obj), max(mejor, obj)
            mejor, ult = max(mejor, fav), c
            if m1 is not None and mejor >= m1 and c < o:
                return c, mejor
        if (contraria and b["c"] < b["o"]) or (banda and b["dentro"]):
            return b["c"], mejor
    return ult, mejor


def parcial(caso, obj, **resto):
    a, m = salir(caso, obj=obj, **resto)
    b, m2 = salir(caso, **resto)
    return (a + b) / 2, max(m, m2)


def reglas():
    r = {"ACTUAL (1.ª vela 3m en contra)": lambda c: salir(c)}
    for o in (0.5, 0.75, 1.0, 1.5, 2.0, 3.0):
        r[f"Objetivo +{o} (o vela en contra)"] = lambda c, o=o: salir(c, obj=o)
        r[f"Objetivo +{o} sin vela en contra"] = lambda c, o=o: salir(c, obj=o, contraria=False)
    for a in (0.5, 0.75, 1.0, 1.5, 2.0):
        for g in (0.25, 0.33, 0.5):
            r[f"Protege: tras +{a}, cede {g:.0%}"] = lambda c, a=a, g=g: salir(c, activa=a, cede=g)
            r[f"Protege: tras +{a}, cede {g:.0%}, sin vela contra"] = lambda c, a=a, g=g: salir(c, activa=a, cede=g, contraria=False)
    for x in (0.5, 0.75, 1.0, 1.5):
        r[f"Stop a la entrada tras +{x}"] = lambda c, x=x: salir(c, be=x)
        r[f"Tras +{x}, 1.ª vela de 1 min en contra"] = lambda c, x=x: salir(c, m1=x)
        r[f"Mitad en +{x}, resto vela en contra"] = lambda c, x=x: parcial(c, x)
        r[f"Mitad en +{x}, resto stop en entrada"] = lambda c, x=x: parcial(c, x, be=x)
    r["Cierre de nuevo dentro de la banda"] = lambda c: salir(c, contraria=False, banda=True)
    r["Dentro de la banda o vela en contra"] = lambda c: salir(c, banda=True)
    return r


def media(x):
    return sum(x) / len(x) if x else 0.0


def intervalo(dif_por_dia, n=4000):
    """Intervalo 90 % de la diferencia media por operación, remuestreando días completos."""
    rnd, dias = random.Random(7), list(dif_por_dia.values())
    v = sorted(media([x for d in rnd.choices(dias, k=len(dias)) for x in d]) for _ in range(n))
    return v[int(n * .05)], v[int(n * .95)]


def main():
    conf = R.cfg()
    datos = cargar(conf["tickers"])
    casos = sorted(casos_de(datos, conf), key=lambda c: (c["dia"], c["hora"]))
    sesiones = sorted({datetime.fromtimestamp(x[0], R.ET).strftime("%Y-%m-%d") for x in datos["SPY"]})
    corte = sesiones[int(len(sesiones) * PARTE_ELEGIR)]
    A, Bb = [i for i, c in enumerate(casos) if c["dia"] < corte], [i for i, c in enumerate(casos) if c["dia"] >= corte]
    print(f"{len(casos)} señales confirmadas · {len(sesiones)} sesiones {sesiones[0]} a {sesiones[-1]} · elegir: {len(A)} · comprobar (desde {corte}): {len(Bb)} · costo {COSTO} ATR")
    maxi = [salir(c, contraria=False)[1] for c in casos]
    act = [salir(c) for c in casos]
    print("Recorrido a favor antes del stop/30 min: " + " · ".join(f"≥{x}: {media([m >= x for m in maxi]):.0%}" for x in (.5, 1, 1.5, 2, 3)))
    dio = [r for r, m in act if m >= .75]
    print(f"ACTUAL: {len(dio)} operaciones llegaron a +0.75; de esas {sum(r <= 0 for r in dio)} terminaron en 0 o pérdida; máximo medio {media([m for r, m in act if m >= .75]):.2f}, salida media {media(dio):.2f}")
    print(f"\n{'Regla':<50}{'ganan':>6}{'R':>7}{'elegir':>8}{'comprob':>8}{'sin3dias':>9}{'dif':>7}  IC90 dif")
    filas = []
    base = [x[0] - COSTO for x in act]
    for nom, fn in reglas().items():
        v = [fn(c)[0] - COSTO for c in casos]
        pd, dd = defaultdict(list), defaultdict(list)
        for c, x, y in zip(casos, v, base):
            pd[c["dia"]].append(x)
            dd[c["dia"]].append(x - y)
        top = set(sorted(pd, key=lambda k: -sum(pd[k]))[:3])
        filas.append((nom, media([x > 0 for x in v]), media(v), media([v[i] for i in A]), media([v[i] for i in Bb]),
                      media([x for k, q in pd.items() if k not in top for x in q]), media(v) - media(base), intervalo(dd)))
    for f in filas[:1] + sorted(filas[1:], key=lambda f: -f[3]):
        print(f"{f[0]:<50}{f[1]:6.0%}{f[2]:+7.2f}{f[3]:+8.2f}{f[4]:+8.2f}{f[5]:+9.2f}{f[6]:+7.2f}  [{f[7][0]:+.2f}, {f[7][1]:+.2f}]")
    print("\nMayores ganadoras con la salida actual:", sorted(((round(b, 2), c["dia"], c["tk"]) for b, c in zip(base, casos)), reverse=True)[:6])


if __name__ == "__main__":
    main()
