"""Examen de 6 meses (1-jul a 24-dic-2026) con velas de 1 min de Webull, 16 tickers. Reglas fijadas ANTES de ver jul-ago:
salida actual, «protege» (+2 cede 25 %; +1.5 cede 25 %) y filtros rango del día >=50 % y volumen de la 2.ª vela >=0.6.
Costo 0.10 ATR (y sensibilidad). Datos: /root/analisis_radar/webull_6m.json.gz (bajar_webull.py)."""
import gzip
import json
import random
from collections import Counter, defaultdict
from datetime import datetime

import entrada_filtros as E
G, R, media = E.G, E.R, E.media
RUTA = "/root/analisis_radar/webull_6m.json.gz"
PERIODOS = [("jul-ago (nuevo)", "2026-07-01", "2026-08-31"), ("sep-12nov", "2026-08-31", "2026-11-13"), ("13nov-dic", "2026-11-13", "2027-01-01")]
SALIDAS = {"actual": {}, "protege2": {"activa": 2.0, "cede": .25, "contraria": False}, "protege1.5": {"activa": 1.5, "cede": .25, "contraria": False}}


def cargar(_tks=None):
    d = json.loads(gzip.open(RUTA).read())
    return {tk: [tuple(x) for x in v] for tk, v in d.items() if v}


def preparar():
    conf, datos = R.cfg(), cargar()
    X = {tk: E.contexto(m) for tk, m in datos.items()}
    G.R = E.SIN_PAUSA
    casos = G.casos_de(datos, {**conf, **E.ABIERTO})
    G.R = R
    F = [{"tk": c["tk"], "dia": c["dia"], "lado": c["lado"], "t": c["s"]["t_ign"], "f": E.rasgos(c, X),
          "s": {k: G.salir(c, **v)[0] for k, v in SALIDAS.items()}} for c in casos]
    return F, X, conf


def ic(L, clave, n=4000):
    rnd, d = random.Random(11), defaultdict(list)
    for r in L:
        d[r["dia"]].append(clave(r))
    D = list(d.values())
    v = sorted(media([x for z in rnd.choices(D, k=len(D)) for x in z]) for _ in range(n))
    return v[n // 20], v[-n // 20]


def fila(nom, L, sal, costo=.10):
    v = lambda r: r["s"][sal] - costo                               # noqa: E731
    d = defaultdict(list)
    for r in L:
        d[r["dia"]].append(v(r))
    top = sorted(d, key=lambda k: -sum(d[k]))[:3]
    p = "".join(f"{len(q):5}{media([v(r) for r in q]):+6.2f}" for _, a, b in PERIODOS for q in [[r for r in L if a <= r["dia"] < b]])
    lo, hi = ic(L, v)
    print(f"{nom:<34}{sal:<11}{len(L):5}{media([v(r) > 0 for r in L]):5.0%}{media([v(r) for r in L]):+6.2f} [{lo:+.2f},{hi:+.2f}]"
          f"{media([x for k, w in d.items() if k not in top for x in w]):+7.2f} |{p}")


def main():
    F, X, conf = preparar()
    dias = sorted(X["SPY"]["dias"])
    print(f"{len(dias)} sesiones {dias[0]} a {dias[-1]}; tickers {len(X)}; días por ticker {dict(Counter(len(x['dias']) for x in X.values()))}")
    B = list(E.BASE.values())
    us = lambda f: f.get("usado") is not None and f["usado"] >= .5        # noqa: E731
    v2 = lambda f: f["vol2"] >= .6                                        # noqa: E731
    base = E.elegir(F, B)
    nuc = E.elegir(F, [E.BASE["volumen >=1.5"]])
    conj = {"REGLA": base, "REGLA + rango>=50%": [r for r in base if us(r["f"])], "REGLA + vol2>=0.6": [r for r in base if v2(r["f"])],
            "REGLA + rango + vol2": [r for r in base if us(r["f"]) and v2(r["f"])],
            "  descartadas por rango<50%": [r for r in base if r["f"].get("usado") is not None and r["f"]["usado"] < .5],
            "NÚCLEO": nuc, "NÚCLEO + rango>=50%": [r for r in nuc if us(r["f"])],
            "  núcleo con rango<50%": [r for r in nuc if r["f"].get("usado") is not None and r["f"]["usado"] < .5]}
    print(f"\n{'Regla':<34}{'salida':<11}{'n':>5}{'gana':>5}{'R':>6} {'IC90':^13}{'sin3d':>7} |" + "".join(f"{a[:11]:>11}" for a, _, _ in PERIODOS))
    for nom, L in conj.items():
        for sal in SALIDAS:
            fila(nom, L, sal)
    final = conj["REGLA + rango>=50%"]
    print("\nSensibilidad al costo (REGLA + rango, protege2):", " · ".join(f"{c}: {media([r['s']['protege2'] - c for r in final]):+.2f}" for c in (0, .1, .2, .3)))
    dif = lambda r: r["s"]["protege2"] - r["s"]["actual"]                 # noqa: E731
    print("protege2 menos actual, en REGLA:", f"{media([dif(r) for r in base]):+.2f}", "IC90", [round(x, 2) for x in ic(base, dif)])
    print("\nQUITANDO UN FILTRO (protege2)")
    for q in E.BASE:
        fila("sin " + q, E.elegir(F, [g for k, g in E.BASE.items() if k != q]), "protege2")
    fila("sin 2.ª vela", E.elegir(F, B, -99), "protege2")
    print("\nPor mes, REGLA y REGLA + rango (protege2)")
    for mes in sorted({r["dia"][:7] for r in base}):
        a, b = [r for r in base if r["dia"][:7] == mes], [r for r in final if r["dia"][:7] == mes]
        print(f"  {mes}  {len(a):4} {media([r['s']['protege2'] - .1 for r in a]):+.2f} (actual {media([r['s']['actual'] - .1 for r in a]):+.2f})   {len(b):4} {media([r['s']['protege2'] - .1 for r in b]):+.2f}")
    print("\nPor grupo, REGLA + rango (protege2)")
    for nom, g in (("CALL", lambda r: r["lado"] == "CALL"), ("PUT", lambda r: r["lado"] == "PUT"), ("SPY/QQQ/IWM", lambda r: r["tk"] in ("SPY", "QQQ", "IWM")),
                   ("acciones", lambda r: r["tk"] not in ("SPY", "QQQ", "IWM")), ("antes 11:30", lambda r: r["f"]["m"] < 690), ("13:30-14:30", lambda r: 810 <= r["f"]["m"] < 870),
                   ("desde 14:30", lambda r: r["f"]["m"] >= 870)):
        fila("  " + nom, [r for r in final if g(r)], "protege2")
    z = E.azar(X, conf)
    print(f"\nEntrada al azar, misma salida: {media(z):+.2f} (n={len(z)})")


if __name__ == "__main__":
    main()
