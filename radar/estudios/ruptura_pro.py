"""Prueba las propuestas de «Ruptura Pro 2.0» (velas, mechas, OB, Bollinger, ADX, 15 min, R:R, puntaje, retest) en los 6 meses de Webull.
Base: regla actual del radar. Salida «protege» (+2 cede 25 %) salvo donde se dice. Costo 0.10 ATR. Solo lectura."""
import types

import entrada_filtros as E
import seis_meses as S
G, R, media = E.G, E.R, E.media
MARCA = '"bb_ancho": (up - lo) / mu * 100,'
src = open(R.__file__).read()
assert src.count(MARCA) == 1 and src.count("i - last_ign[d] >= 6") == 1
MOD = types.ModuleType("radar_ob")
MOD.__file__ = R.__file__
exec(compile(src.replace("i - last_ign[d] >= 6", "True").replace(
    MARCA, MARCA + ' "dentro": any(o["bot"] <= b["c"] <= o["top"] for o in (bear if d == 1 else bull)),'), "radar_ob", "exec"), MOD.__dict__)


def adx(B, n=14):
    out, tr, dp, dm, ax = [None] * len(B), 0.0, 0.0, 0.0, None
    for i in range(1, len(B)):
        a, b = B[i - 1], B[i]
        up, dn = b["h"] - a["h"], a["l"] - b["l"]
        t = max(b["h"] - b["l"], abs(b["h"] - a["c"]), abs(b["l"] - a["c"]))
        tr, dp, dm = (x + (y - x) / n for x, y in ((tr, t), (dp, up if up > dn and up > 0 else 0), (dm, dn if dn > up and dn > 0 else 0)))
        dx = 100 * abs(dp - dm) / (dp + dm) if dp + dm else 0
        ax = dx if ax is None else ax + (dx - ax) / n
        out[i] = ax
    return out


def vela(b, d):
    r = (b["h"] - b["l"]) or 1e-9
    return {"cuerpo": d * (b["c"] - b["o"]) / r, "mecha": ((b["h"] - max(b["o"], b["c"])) if d == 1 else (min(b["o"], b["c"]) - b["l"])) / r}


def retest(c, x):
    """Límite en el borde del rango roto durante las 5 velas siguientes; stop a 1 ATR; misma salida que protege, hasta 10 velas."""
    s, j, B = c["s"], c["j"], x["B"]
    d, a, ent = s["dir"], s["atr"], s["rhi"] if s["dir"] == 1 else s["rlo"]
    for k in range(j + 1, min(j + 6, len(B))):
        b = B[k]
        if b["dia"] != c["dia"]:
            return None
        if d * ((b["l"] if d == 1 else b["h"]) - ent) <= 0:
            f = lambda z: (z - ent) * d / a                          # noqa: E731
            if f(b["l"] if d == 1 else b["h"]) <= -1:
                return -1.0
            v = [{"min": [(f(q["o"]), f(q["h"] if d == 1 else q["l"]), f(q["l"] if d == 1 else q["h"]), f(q["c"]))], "o": f(q["o"]), "c": f(q["c"])}
                 for q in B[k + 1:k + 11] if q["dia"] == c["dia"]]
            return G.salir({"v": v, "stop": -1.0}, activa=2.0, cede=.25, contraria=False)[0] if v else None
    return None


def preparar():
    conf, datos = R.cfg(), S.cargar()
    X = {tk: E.contexto(m) for tk, m in datos.items()}
    A = {tk: adx(x["B"]) for tk, x in X.items()}
    G.R = MOD
    casos = G.casos_de(datos, {**conf, **E.ABIERTO})
    G.R = R
    F = []
    for c in casos:
        x, s, j = X[c["tk"]], c["s"], c["j"]
        B, d, i, f = x["B"], s["dir"], j - 1, E.rasgos(c, X)
        v1, v2, ax = vela(B[i], d), vela(B[j], d), A[c["tk"]]
        cl = [b["c"] for b in B[i - 17:i + 1]]
        f.update(c1=v1["cuerpo"], w1=v1["mecha"], c2=v2["cuerpo"], w2=v2["mecha"], dentro=s["dentro"], adx=ax[i], adx_sube=ax[i] > ax[i - 3],
                 media_pend=d * (sum(cl[3:]) - sum(cl[:15])) / 15 / s["atr"])
        m = s["mov"]
        viejo = G.salir({**c, "stop": -(1 + m)}, obj=max(1.5 - m, 0), contraria=False)[0] if m < 1.5 else 0.0
        rr = G.salir(c, obj=1.5 * -c["stop"], contraria=False)[0]
        f["riesgo"] = -c["stop"]
        f["puntos"] = (15 * (f["t15"] is True) + 10 * f["ema_ok"] + 10 * (f["vwap_d"] > 0) + 15 * ((f["rvol"] or 0) >= 1.5) + 10 * (f["abre"] > 1.1)
                       + 10 * (v1["cuerpo"] >= .65 and v1["mecha"] <= .2) + 10 * (ax[i] > 20 and ax[i] > ax[i - 3]) + 10 * (s["obd"] >= .75 and not s["dentro"])
                       + 10 * (.2 <= m and v2["cuerpo"] > 0 and v2["mecha"] <= .4))
        F.append({"tk": c["tk"], "dia": c["dia"], "lado": c["lado"], "t": s["t_ign"], "f": f, "ret": retest(c, x),
                  "s": {**{k: G.salir(c, **q)[0] for k, q in S.SALIDAS.items()}, "viejo": viejo, "rr1.5": rr}})
    return F


def par(nom, L, fn):
    print()
    S.fila(nom + ": SÍ", [r for r in L if fn(r["f"])], "protege2")
    no = [r for r in L if not fn(r["f"])]
    if no:
        S.fila("   NO", no, "protege2")
    else:
        print("   NO: 0 casos")


PRUEBAS = {
    "2.ª vela a favor (cuerpo)": lambda f: f["c2"] > 0, "2.ª vela mecha <=20 %": lambda f: f["w2"] <= .2, "2.ª vela mecha <=40 %": lambda f: f["w2"] <= .4,
    "1.ª vela cuerpo >=65 %": lambda f: f["c1"] >= .65, "1.ª vela mecha <=20 %": lambda f: f["w1"] <= .2,
    "Precio NO dentro de OB contrario": lambda f: not f["dentro"], "OB contrario >=1.5 ATR": lambda f: f["ob"] >= 1.5 and not f["dentro"],
    "Volumen <3x": lambda f: f["vol"] < 3, "Sin (vol >=3x y mecha >20 %)": lambda f: not (f["vol"] >= 3 and f["w1"] > .2),
    "Volumen por horario >=1.5x": lambda f: (f["rvol"] or 0) >= 1.5, "Bandas abren >=1.1x": lambda f: f["abre"] >= 1.1, "Compresión previa (<40 %)": lambda f: f["compr"] < .4,
    "Banda media a favor": lambda f: f["media_pend"] > 0, "Tendencia 15 min": lambda f: f["t15"] is True, "ADX >20 y sube": lambda f: f["adx"] > 20 and f["adx_sube"],
    "Confirmación 0.3-0.6 ATR": lambda f: f["mov"] <= .6,
}


def main():
    F = preparar()
    B = list(E.BASE.values())
    base = E.elegir(F, B)
    us = lambda r: (r["f"].get("usado") or 0) >= .5                  # noqa: E731
    print(f"{'Regla':<34}{'salida':<11}{'n':>5}{'gana':>5}{'R':>6} {'IC90':^13}{'sin3d':>7} |" + "".join(f"{a[:11]:>11}" for a, _, _ in S.PERIODOS))
    print("\nA) SALIDAS sobre la regla actual")
    for sal, t in (("viejo", "Pine: obj/stop desde 1.ª vela"), ("actual", "Radar de hoy"), ("rr1.5", "Obj 1.5:1 desde la entrada"), ("protege2", "Protege +2")):
        S.fila(t, base, sal)
    con = [r for r in base if us(r)]
    S.fila("Rango>=50 % + protege", con, "protege2")
    S.fila("Rango>=50 % + obj 1.5:1", con, "rr1.5")
    print("\nB) CADA FILTRO sobre la regla actual")
    for nom, fn in PRUEBAS.items():
        par(nom, base, fn)
    print("\nC) CADA FILTRO sobre regla + rango>=50 %")
    for nom, fn in PRUEBAS.items():
        par(nom, con, fn)
    print()
    S.fila("Confirmación 0.20-0.60 (nueva)", [r for r in E.elegir(F, B, .2) if r["f"]["mov"] <= .6], "protege2")
    print("\nD) PUNTAJE de 100 (todas las rupturas en ventana, 2.ª vela >=0.2, sin los demás filtros)")
    amplio = E.elegir(F, [], .2)
    for a, b in ((0, 50), (50, 70), (70, 80), (80, 90), (90, 101)):
        S.fila(f"puntos {a}-{b - 1}", [r for r in amplio if a <= r["f"]["puntos"] < b], "protege2")
    for nom, L in (("regla actual", base), ("regla + rango", con)):
        for a, b in ((0, 80), (80, 101)):
            S.fila(f"{nom}, puntos {a}-{b - 1}", [r for r in L if a <= r["f"]["puntos"] < b], "protege2")
    print("\nE) RETEST (límite en el borde del rango, 5 velas)")
    for nom, L in (("regla actual", base), ("regla + rango", con)):
        z = [{**r, "s": {"retest": r["ret"]}} for r in L if r["ret"] is not None]
        S.fila(f"{nom}: {len(z)} de {len(L)} vuelven", z, "retest")
        S.fila("   sin volver, entrada normal", [r for r in L if r["ret"] is None], "protege2")
    print("\nR:R del Pine en la regla:", f"avance medio de la 2.ª vela {media([r['f']['mov'] for r in base]):.2f} ATR; beneficio/riesgo medio "
          f"{media([(1.5 - r['f']['mov']) / (1 + r['f']['mov']) for r in base]):.2f}; ya pasó el objetivo al confirmar: {sum(r['f']['mov'] >= 1.5 for r in base)} de {len(base)}")


if __name__ == "__main__":
    main()
