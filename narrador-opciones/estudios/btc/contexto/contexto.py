"""Fase 1 contexto: conceptos de mercado (estructura, BOS/CHoCH, order blocks, barridas, flujo) para BTC 5m/15m.
Todo usa solo velas ya cerradas en el momento evaluado (sin mirar el futuro). Solo estudio: no toca el servidor."""
import math

SIGMA_MIN, EW_LAMBDA, EW_N = 0.0004, 0.94, 60
PIVOTE = 2            # velas a cada lado para confirmar un máximo/mínimo
VENTANA_ESTR = 120    # velas que mira la estructura
RECIENTE = {"1m": 15, "5m": 6, "15m": 4}   # cuántas velas atrás cuenta un evento como "reciente"


def phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def sigma1(closes):
    c = closes[-(EW_N + 1):]
    lr = [math.log(c[i + 1] / c[i]) for i in range(len(c) - 1)]
    if len(lr) < 5:
        return SIGMA_MIN
    s2 = wt = 0.0
    for i, x in enumerate(reversed(lr)):
        s2 += (EW_LAMBDA ** i) * x * x
        wt += EW_LAMBDA ** i
    return max(math.sqrt(s2 / wt), SIGMA_MIN)


def minutos_efectivos(seg_restantes):
    m = seg_restantes / 60
    return max(0.002, m - 2 / 3 if m >= 1 else m ** 3 / 3)


def prob_up(px, objetivo, sigma, seg_restantes):
    return phi(math.log(px / objetivo) / (sigma * math.sqrt(minutos_efectivos(seg_restantes))))


def agrupar(V, n):
    """velas de 1 min -> velas de n min (solo las completas)"""
    out = []
    inicio = next(i for i, b in enumerate(V) if b["t"] % (n * 60) == 0)
    for i in range(inicio, len(V) - n + 1, n):
        g = V[i:i + n]
        out.append({"t": g[0]["t"], "o": g[0]["o"], "h": max(b["h"] for b in g), "l": min(b["l"] for b in g),
                    "c": g[-1]["c"], "v": sum(b["v"] for b in g)})
    return out


def pivotes(B):
    """(índice, precio) de máximos y mínimos confirmados"""
    hs, ls = [], []
    for i in range(PIVOTE, len(B) - PIVOTE):
        vec = B[i - PIVOTE:i] + B[i + 1:i + 1 + PIVOTE]
        if B[i]["h"] > max(b["h"] for b in vec):
            hs.append((i, B[i]["h"]))
        if B[i]["l"] < min(b["l"] for b in vec):
            ls.append((i, B[i]["l"]))
    return hs, ls


def estructura(B):
    """tendencia (+1 HH+HL, -1 LH+LL, 0 mixto), último BOS (+1/-1), velas desde el BOS y si fue CHoCH."""
    hs, ls = pivotes(B)
    tend = 0
    if len(hs) >= 2 and len(ls) >= 2:
        if hs[-1][1] > hs[-2][1] and ls[-1][1] > ls[-2][1]:
            tend = 1
        elif hs[-1][1] < hs[-2][1] and ls[-1][1] < ls[-2][1]:
            tend = -1
    bos, hace, choch, previo = 0, 999, 0, 0
    ih = il = 0
    nivel_h = nivel_l = None
    roto_h = roto_l = False
    for j in range(len(B)):
        # un pivote en i solo se conoce en i + PIVOTE
        while ih < len(hs) and hs[ih][0] + PIVOTE <= j:
            nivel_h, roto_h = hs[ih][1], False
            ih += 1
        while il < len(ls) and ls[il][0] + PIVOTE <= j:
            nivel_l, roto_l = ls[il][1], False
            il += 1
        c = B[j]["c"]
        if nivel_h is not None and not roto_h and c > nivel_h:
            roto_h, previo = True, bos
            bos, hace, choch = 1, len(B) - 1 - j, int(previo == -1)
        if nivel_l is not None and not roto_l and c < nivel_l:
            roto_l, previo = True, bos
            bos, hace, choch = -1, len(B) - 1 - j, int(previo == 1)
    return tend, bos, hace, choch


def order_blocks(B):
    """OB como en sombra.py: (tipo ±1, lo, hi, índice, índice de ruptura o None)"""
    if len(B) < 25:
        return []
    rng = sum(b["h"] - b["l"] for b in B) / len(B)
    res = []
    for i in range(6, len(B) - 1):
        imp, ob, prev = B[i + 1], B[i], B[i - 5:i + 1]
        if abs(imp["c"] - imp["o"]) < 1.5 * rng:
            continue
        if imp["c"] > imp["o"] and imp["c"] > max(b["h"] for b in prev) and ob["c"] < ob["o"]:
            tipo, lo, hi = 1, ob["l"], max(ob["o"], ob["c"])
        elif imp["c"] < imp["o"] and imp["c"] < min(b["l"] for b in prev) and ob["c"] > ob["o"]:
            tipo, lo, hi = -1, min(ob["o"], ob["c"]), ob["h"]
        else:
            continue
        rot = next((k for k in range(i + 2, len(B)) if (B[k]["c"] < lo if tipo == 1 else B[k]["c"] > hi)), None)
        res.append((tipo, lo, hi, i, rot))
    return res


def eventos_ob(B, reciente):
    """ruptura reciente de OB (+1: se rompió un OB bajista hacia arriba) y rebote reciente en OB vigente (+1: rebote en OB alcista)"""
    n = len(B)
    ruptura = rebote = 0
    for tipo, lo, hi, i, rot in order_blocks(B):
        if rot is not None and n - 1 - rot < reciente:
            ruptura = -tipo
        if rot is None:
            for k in range(max(i + 2, n - reciente), n):
                b = B[k]
                toca = b["l"] <= hi and b["h"] >= lo
                if toca and ((tipo == 1 and b["c"] > hi) or (tipo == -1 and b["c"] < lo)):
                    rebote = tipo
    return ruptura, rebote


def barrida(B, reciente=3):
    """+1: mecha bajo un mínimo de swing y cierre arriba (barrida alcista); -1 al revés"""
    hs, ls = pivotes(B[:-1])
    out = 0
    for b in B[-reciente:]:
        if ls and b["l"] < ls[-1][1] < b["c"]:
            out = 1
        if hs and b["h"] > hs[-1][1] > b["c"]:
            out = -1
    return out


def flujo(B):
    """presión compradora aproximada con las velas: suma de v*(2c-h-l)/(h-l) / suma de v, en [-1, 1]"""
    num = den = 0.0
    for b in B:
        r = b["h"] - b["l"]
        if r > 0:
            num += b["v"] * (2 * b["c"] - b["h"] - b["l"]) / r
        den += b["v"]
    return num / den if den else 0.0


def contexto(V1, V5, V15, px, sigma):
    """todas las variables en dirección del precio (+ = alcista)"""
    out = {}
    for nom, B in (("1m", V1[-VENTANA_ESTR:]), ("5m", V5[-VENTANA_ESTR:]), ("15m", V15[-VENTANA_ESTR:])):
        tend, bos, hace, choch = estructura(B)
        out[f"tend_{nom}"] = tend
        out[f"bos_{nom}"] = bos
        out[f"bos_rec_{nom}"] = bos if hace < RECIENTE[nom] else 0
        out[f"choch_rec_{nom}"] = bos if (choch and hace < RECIENTE[nom]) else 0
        if nom != "15m":
            rup, reb = eventos_ob(B[-60:], RECIENTE[nom])
            out[f"ob_rup_{nom}"], out[f"ob_reb_{nom}"] = rup, reb
            out[f"barrida_{nom}"] = barrida(B[-40:])
    out["flujo_15"] = flujo(V1[-15:])
    out["flujo_60"] = flujo(V1[-60:])
    for n in (5, 15, 60):
        out[f"mom_{n}"] = math.log(px / V1[-n]["c"]) / (sigma * math.sqrt(n))
    return out
