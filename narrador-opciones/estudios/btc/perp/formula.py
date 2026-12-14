"""Prueba de la "fórmula" long/short BTC: tendencia macro EMA 200 D + filtro ADX/Hurst + ejecución maker + parcial
con trailing ATR. La fórmula no define la entrada; se prueban dos entradas estándar:
  ruptura: cierre más allá del máximo/mínimo de las últimas 20 velas;
  retroceso: el precio toca la EMA 20 de la temporalidad y cierra de nuevo a favor.
Dirección: long solo con cierre diario (del día anterior) > EMA 200 D; short solo por debajo.
Régimen: ADX 14 ≥ 25 (o Hurst 100 velas ≥ 0.55). Stop inicial 2 ATR; 50 % en 1.5R; el resto con stop móvil
3 ATR desde el mejor precio (chandelier), stop a la entrada tras la parcial. Costo maker 0.02 %/lado (optimista:
supone que la orden límite siempre se llena) y taker 0.06 % de comparación. Solo lectura, sin órdenes.
Uso: python3 formula.py velas.csv minutos_de_la_fuente minutos_por_vela
"""
import math
import random
import sys

import motor_btc as M


def agrupar(m1, tf):
    out, cur = [], None
    for t, o, h, l, c, v in m1:
        k = t // (tf * 60) * tf * 60
        if cur and cur["t"] == k:
            cur["h"], cur["l"], cur["c"], cur["v"] = max(cur["h"], h), min(cur["l"], l), c, cur["v"] + v
        else:
            cur = {"t": k, "o": o, "h": h, "l": l, "c": c, "v": v}
            out.append(cur)
    return out


def ema(xs, n):
    a, e, out = 2 / (n + 1), None, []
    for x in xs:
        e = x if e is None else e + a * (x - e)
        out.append(e)
    return out


def indicadores(B):
    n = len(B)
    tr, pdm, ndm = [0.0] * n, [0.0] * n, [0.0] * n
    for i in range(1, n):
        b, p = B[i], B[i - 1]
        tr[i] = max(b["h"] - b["l"], abs(b["h"] - p["c"]), abs(b["l"] - p["c"]))
        up, dn = b["h"] - p["h"], p["l"] - b["l"]
        pdm[i] = up if up > dn and up > 0 else 0.0
        ndm[i] = dn if dn > up and dn > 0 else 0.0
    atr, sp, sn, adx, dx_s = [], 0.0, 0.0, [], None
    a = None
    for i in range(n):
        a = tr[i] if a is None else a + (tr[i] - a) / 14
        sp, sn = sp + (pdm[i] - sp) / 14, sn + (ndm[i] - sn) / 14
        di_p, di_n = (100 * sp / a, 100 * sn / a) if a else (0, 0)
        dx = 100 * abs(di_p - di_n) / (di_p + di_n) if di_p + di_n else 0
        dx_s = dx if dx_s is None else dx_s + (dx - dx_s) / 14
        atr.append(a)
        adx.append(dx_s)
    e20 = ema([b["c"] for b in B], 20)
    lc = [math.log(b["c"]) for b in B]
    hurst = [None] * n
    for i in range(120, n, 4):      # Hurst por escalado de la desviación de las diferencias (lags 2..20), cada 4 velas
        w = lc[i - 100:i + 1]
        xs, ys = [], []
        for lag in (2, 4, 8, 16):
            d = [w[j + lag] - w[j] for j in range(len(w) - lag)]
            m = sum(d) / len(d)
            sd = math.sqrt(sum((x - m) ** 2 for x in d) / len(d))
            if sd > 0:
                xs.append(math.log(lag))
                ys.append(math.log(sd))
        if len(xs) >= 3:
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            hurst[i] = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
        for k in range(1, 4):
            if i + k < n:
                hurst[i + k] = hurst[i]
    return atr, adx, e20, hurst


def ema200_diaria(B):
    """Para cada vela: +1 si el cierre del día UTC anterior está sobre su EMA 200 D, −1 si debajo."""
    dias = {}
    for b in B:
        dias[b["t"] // 86400] = b["c"]
    ks = sorted(dias)
    e = ema([dias[k] for k in ks], 200)
    tend = {k: (1 if dias[k] > e[j] else -1) for j, k in enumerate(ks) if j >= 200}
    return [tend.get(b["t"] // 86400 - 1, 0) for b in B]


def correr(B, ind, tend, entrada, regimen, rnd=None):
    atr, adx, e20, hurst = ind
    ops, pos = [], None
    for i in range(150, len(B)):
        b = B[i]
        if pos:
            lado = pos["lado"]
            pos["best"] = max(pos["best"], b["h"]) if lado > 0 else min(pos["best"], b["l"])
            fin = None
            if (b["l"] <= pos["stop"]) if lado > 0 else (b["h"] >= pos["stop"]):
                fin = pos["stop"]
            elif not pos["par"] and ((b["h"] >= pos["obj"]) if lado > 0 else (b["l"] <= pos["obj"])):
                pos["par"], pos["stop"] = True, pos["ent"]
            if not fin and pos["par"]:
                ch = pos["best"] - lado * 3 * atr[i]
                pos["stop"] = max(pos["stop"], ch) if lado > 0 else min(pos["stop"], ch)
            if not fin and i - pos["i"] >= 500:
                fin = b["c"]
            if fin:
                R = pos["R"]
                r = (0.5 * 1.5 + 0.5 * lado * (fin - pos["ent"]) / R) if pos["par"] else lado * (fin - pos["ent"]) / R
                ops.append({"t": pos["t"], "lado": lado, "r": r, "riesgo": R / pos["ent"],
                            "motivo": "FINAL" if pos["par"] else "STOP", "ses": M.sesion({**b, **_et(b)})[0]})
                pos = None
            continue
        d = tend[i]
        if d == 0:
            continue
        reg_ok = adx[i] >= 25 if regimen == "adx" else (hurst[i] or 0) >= 0.55 if regimen == "hurst" else True
        if not reg_ok:
            continue
        prev = B[i - 20:i]
        if entrada == "ruptura":
            senal = b["c"] > max(x["h"] for x in prev) if d > 0 else b["c"] < min(x["l"] for x in prev)
        else:
            senal = (b["l"] <= e20[i] < b["c"] and b["c"] > b["o"]) if d > 0 else (b["h"] >= e20[i] > b["c"] and b["c"] < b["o"])
        if not senal:
            continue
        lado = d if not rnd else rnd.choice((1, -1))
        R = 2 * atr[i]
        pos = {"lado": lado, "ent": b["c"], "stop": b["c"] - lado * R, "obj": b["c"] + lado * 1.5 * R, "R": R,
               "par": False, "best": b["c"], "i": i, "t": b["t"]}
    return ops


def _et(b):
    from datetime import datetime
    et = datetime.fromtimestamp(b["t"], M.ET)
    return {"m_et": et.hour * 60 + et.minute, "wd": et.weekday()}


def main():
    m1 = M.cargar(sys.argv[1])
    tf = int(sys.argv[3])
    B = agrupar(m1, tf)
    ind, tend = indicadores(B), ema200_diaria(B)
    print(f"velas de {tf} min: {len(B)} (EMA 200 D necesita 200 días de datos antes de operar)")
    for entrada in ("ruptura", "retroceso"):
        for reg in ("ninguno", "adx", "hurst"):
            ops = correr(B, ind, tend, entrada, reg)
            az = correr(B, ind, tend, entrada, reg, random.Random(5))
            M.examen(f"{entrada} · régimen {reg} · maker", ops, 0.0002, az)
            M.examen(f"{entrada} · régimen {reg} · taker", ops, 0.0006)
            for lado, txt in ((1, "solo long"), (-1, "solo short")):
                o2 = [o for o in ops if o["lado"] == lado]
                if len(o2) >= 30:
                    M.examen(f"    {txt} (maker)", o2, 0.0002)


if __name__ == "__main__":
    main()
