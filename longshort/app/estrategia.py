"""Estrategia "confluencia" en Python puro (sin pandas), idéntica a estudios/btc/perp/confluencia_v2.py.
Señal al cierre de la vela de 4 h, entrada a la apertura de la siguiente, salidas resueltas con velas de 1 h.
Solo calcula: no envía órdenes.  longshort v1
"""
import math

NAN = float("nan")
H4 = 4 * 3600
DIA = 86400

BASE = dict(sl_mult=1.5, tp_mult=3.0, trail_mult=1.0, time_stop_bars=5, risk=0.01, max_lev=2.0,
            maker=0.0002, taker=0.0005, slip=0.0003, funding_8h=0.0001, capital=10000.0)

VERSIONES = {
    "original": {"nombre": "Original (tendencia + rango)", "regimenes": ("TREND", "RANGE"), "solo_er": False},
    "C": {"nombre": "C (solo tendencia, filtro ER)", "regimenes": ("TREND",), "solo_er": True},
}


def nan(x):
    return x != x


def _rolling(vals, n, fn):
    out = [NAN] * len(vals)
    for i in range(n - 1, len(vals)):
        w = vals[i - n + 1:i + 1]
        if any(nan(x) for x in w):
            continue
        out[i] = fn(w)
    return out


def _mean(w):
    return sum(w) / len(w)


def _var(w):
    m = _mean(w)
    return sum((x - m) ** 2 for x in w) / (len(w) - 1)


def ema(vals, n):
    a, e, out = 2 / (n + 1), None, []
    for v in vals:
        e = v if e is None else e + a * (v - e)
        out.append(e)
    return out


def velas_4h(h1):
    """h1: lista de dicts {t,o,h,l,c,v} ordenada (t = inicio en segundos UTC). Velas de 4 h alineadas a UTC."""
    out, cur = [], None
    for b in h1:
        k = b["t"] // H4 * H4
        if cur and cur["t"] == k:
            cur["h"], cur["l"], cur["c"], cur["v"] = max(cur["h"], b["h"]), min(cur["l"], b["l"]), b["c"], cur["v"] + b["v"]
            cur["n"] += 1
        else:
            cur = {"t": k, "o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b["v"], "n": 1}
            out.append(cur)
    return out


def macro_por_dia(d1):
    """d1: velas diarias ordenadas. Devuelve {día: True/False/None} = cierre del día ANTERIOR sobre su EMA 200."""
    e = ema([x["c"] for x in d1], 200)
    out, prev = {}, None
    for x, ev in zip(d1, e):
        out[x["t"] // DIA] = prev
        prev = x["c"] > ev
    return out, e


def indicadores(b4, d1, solo_er=False):
    n = len(b4)
    c = [b["c"] for b in b4]
    tr = [NAN] * n
    for i, b in enumerate(b4):
        tr[i] = b["h"] - b["l"] if i == 0 else max(b["h"] - b["l"], abs(b["h"] - b4[i - 1]["c"]), abs(b["l"] - b4[i - 1]["c"]))
    atr = _rolling(tr, 14, _mean)
    pdm, mdm = [0.0] * n, [0.0] * n
    for i in range(1, n):
        up, dn = b4[i]["h"] - b4[i - 1]["h"], b4[i - 1]["l"] - b4[i]["l"]
        pdm[i] = up if up > dn and up > 0 else 0.0
        mdm[i] = dn if dn > up and dn > 0 else 0.0
    trs, ps, ms = _rolling(tr, 14, sum), _rolling(pdm, 14, sum), _rolling(mdm, 14, sum)
    dx = [NAN] * n
    for i in range(n):
        if nan(trs[i]) or trs[i] == 0:
            continue
        pdi, mdi = 100 * ps[i] / trs[i], 100 * ms[i] / trs[i]
        if pdi + mdi != 0:
            dx[i] = 100 * abs(pdi - mdi) / (pdi + mdi)
    adx = _rolling(dx, 14, _mean)
    dif = [NAN] + [abs(c[i] - c[i - 1]) for i in range(1, n)]
    sdif = _rolling(dif, 20, sum)
    er = [NAN] * n
    for i in range(20, n):
        if not nan(sdif[i]) and sdif[i] != 0:
            er[i] = abs(c[i] - c[i - 20]) / sdif[i]
    r1 = [NAN] + [math.log(c[i] / c[i - 1]) for i in range(1, n)]
    r4 = [NAN] * 4 + [math.log(c[i] / c[i - 4]) for i in range(4, n)]
    v1, v4 = _rolling(r1, 40, _var), _rolling(r4, 40, _var)
    hur = [NAN] * n
    for i in range(n):
        if nan(v1[i]) or nan(v4[i]) or v1[i] == 0:
            continue
        vr = min(max(v4[i] / (4.0 * v1[i]), 0.2), 5.0)
        hur[i] = 0.5 + 0.5 * math.log(vr) / math.log(4.0)
    sma = _rolling(c, 20, _mean)
    std = _rolling(c, 20, lambda w: math.sqrt(_var(w)))
    delta = [NAN] + [c[i] - c[i - 1] for i in range(1, n)]
    gain = _rolling([max(d, 0.0) if not nan(d) else NAN for d in delta], 14, _mean)
    loss = _rolling([max(-d, 0.0) if not nan(d) else NAN for d in delta], 14, _mean)
    e9, e21 = ema(c, 9), ema(c, 21)
    hi20 = [NAN] + _rolling([b["h"] for b in b4], 20, max)[:-1]
    lo20 = [NAN] + _rolling([b["l"] for b in b4], 20, min)[:-1]
    vm = _rolling([b["v"] for b in b4], 20, _mean)
    macro, ema_d = macro_por_dia(d1)
    ema_dia = {x["t"] // DIA: ev for x, ev in zip(d1, ema_d)}
    filas, ult = [], True
    for i, b in enumerate(b4):
        m = macro.get(b["t"] // DIA)
        if m is None:
            m = ult
        ult = m
        rsi = NAN
        if not nan(gain[i]) and not nan(loss[i]) and loss[i] != 0:
            rsi = 100 - 100 / (1 + gain[i] / loss[i])
        if solo_er:
            reg = "TREND" if (not nan(er[i]) and er[i] >= 0.35) else "NEUTRAL"
        elif not nan(adx[i]) and not nan(er[i]) and adx[i] >= 26 and er[i] >= 0.35:
            reg = "TREND"
        elif not nan(adx[i]) and not nan(er[i]) and not nan(hur[i]) and adx[i] < 25 and er[i] < 0.32 and hur[i] <= 0.52:
            reg = "RANGE"
        else:
            reg = "NEUTRAL"
        sd = std[i]
        filas.append({**b, "atr": atr[i], "adx": adx[i], "er": er[i], "hurst": hur[i], "regime": reg,
                      "sma20": sma[i], "bb_up": sma[i] + 2 * sd if not nan(sd) else NAN, "bb_lo": sma[i] - 2 * sd if not nan(sd) else NAN,
                      "z": (c[i] - sma[i]) / sd if not nan(sd) and sd != 0 else NAN, "rsi": rsi, "ema9": e9[i], "ema21": e21[i],
                      "don_hi": hi20[i], "don_lo": lo20[i], "volx": b["v"] / vm[i] if not nan(vm[i]) and vm[i] else NAN,
                      "macro_bull": bool(m), "ema200d": ema_dia.get(b["t"] // DIA - 1)})
    return filas


def puntajes(r):
    """Puntos de cada lado (0–3) según el régimen, como el código original."""
    if r["regime"] == "RANGE":
        lp = int(r["c"] < r["bb_lo"]) + int(r["z"] <= -1.8) + int(r["rsi"] < 34)
        sp = int(r["c"] > r["bb_up"]) + int(r["z"] >= 1.8) + int(r["rsi"] > 66)
    elif r["regime"] == "TREND":
        lp = int(r["c"] > r["don_hi"]) + int(r["ema9"] > r["ema21"]) + int(r["rsi"] > 55 and r["volx"] > 1.1)
        sp = int(r["c"] < r["don_lo"]) + int(r["ema9"] < r["ema21"]) + int(r["rsi"] < 45 and r["volx"] > 1.1)
    else:
        lp = sp = 0
    return lp, sp


def senal(r, regimenes):
    if r["regime"] not in regimenes:
        return None
    lp, sp = puntajes(r)
    s = "LONG" if lp >= 2 else "SHORT" if sp >= 2 else None
    if s and (s == "LONG") != r["macro_bull"]:
        return None
    return s


def simular(filas, h1, desde, version, p=None, eventos=None):
    """Recorre las velas de 4 h y devuelve (operaciones, posición abierta, curva). Solo opera desde `desde` (segundos).
    La última vela de 4 h puede estar en formación: no se evalúa como señal ni se cierra con ella."""
    p = {**BASE, **(p or {})}
    reg = VERSIONES[version]["regimenes"]
    ht = [x["t"] for x in h1]
    import bisect
    cap, pos, ops, curva = p["capital"], None, [], []
    ev = eventos if eventos is not None else []
    for i in range(250, len(filas) - 1):
        row, nxt = filas[i], filas[i + 1]
        cerrada = row["t"] + H4 <= h1[-1]["t"] + 3600
        if not cerrada:
            break
        if row["t"] < desde and pos is None:
            continue
        if pos is not None:
            lado = 1 if pos["side"] == "LONG" else -1
            a, b = bisect.bisect_left(ht, row["t"]), bisect.bisect_left(ht, row["t"] + H4)
            fin = None
            for k in range(a, b):
                x = h1[k]
                if (x["l"] <= pos["sl"]) if lado > 0 else (x["h"] >= pos["sl"]):
                    fin = (pos["sl"] * (1 - lado * p["slip"]), "STOP" if not pos["half"] else ("ENTRADA" if pos["sl"] == pos["ent"] else "TRAILING"), p["taker"], x["t"] + 3600)
                    break
                if not pos["half"] and ((x["h"] >= pos["tp1"]) if lado > 0 else (x["l"] <= pos["tp1"])):
                    sz = pos["size"] * 0.5
                    g = lado * (pos["tp1"] - pos["ent"]) * sz - pos["tp1"] * sz * p["maker"]
                    cap += g
                    pos["real"] += g
                    pos["size"] -= sz
                    pos["half"] = True
                    pos["t_parcial"] = x["t"] + 3600
                    pos["sl"] = max(pos["sl"], pos["ent"]) if lado > 0 else min(pos["sl"], pos["ent"])
                    ev.append({"tipo": "PARCIAL", "t": x["t"] + 3600, "pos": dict(pos)})
            fund = pos["size"] * row["c"] * p["funding_8h"] / 2
            cap -= fund
            pos["real"] -= fund
            pos["funding"] += fund
            if not fin:
                pos["best"] = max(pos["best"], row["h"]) if lado > 0 else min(pos["best"], row["l"])
                if pos["half"]:
                    t = pos["best"] - lado * pos["trail"]
                    pos["sl"] = max(pos["sl"], t) if lado > 0 else min(pos["sl"], t)
                if pos["bars"] >= p["time_stop_bars"] and pos["regime"] == "RANGE":
                    fin = (nxt["o"] * (1 - lado * p["slip"]), "TIEMPO", p["taker"], nxt["t"])
            if fin:
                px, motivo, fee, tfin = fin
                d = lado * (px - pos["ent"]) * pos["size"] - px * pos["size"] * fee
                cap += d
                op = {**{k: pos[k] for k in ("side", "t", "ent", "sl0", "tp1", "regime", "half", "riesgo_usd", "nocional", "funding", "puntos")},
                      "t_fin": tfin, "salida": px, "motivo": motivo, "pnl": pos["real"] + d, "r": (pos["real"] + d) / pos["riesgo_usd"],
                      "capital": cap}
                ops.append(op)
                ev.append({"tipo": "SALIDA", "t": tfin, "op": op})
                pos = None
            else:
                pos["bars"] += 1
        if pos is None and row["t"] >= desde and not nan(row["atr"]) and row["atr"] > 0:
            s = senal(row, reg)
            if s:
                ent, atr = nxt["o"], row["atr"]
                lado = 1 if s == "LONG" else -1
                dist = p["sl_mult"] * atr
                size = min(cap * p["risk"] / dist, cap * p["max_lev"] / ent)
                fee = ent * size * p["maker"]
                cap -= fee
                pos = {"side": s, "ent": ent, "t": nxt["t"], "size": size, "real": -fee, "sl": ent - lado * dist, "sl0": ent - lado * dist,
                       "tp1": ent + lado * p["tp_mult"] * atr, "trail": p["trail_mult"] * atr, "half": False, "best": ent,
                       "regime": row["regime"], "bars": 0, "riesgo_usd": size * dist, "nocional": size * ent, "funding": 0.0,
                       "puntos": puntajes(row), "atr": atr}
                ev.append({"tipo": "ENTRADA", "t": nxt["t"], "pos": dict(pos)})
        m = cap
        if pos is not None:
            m += (1 if pos["side"] == "LONG" else -1) * (row["c"] - pos["ent"]) * pos["size"]
        curva.append((row["t"] + H4, m))
    return ops, pos, curva, cap
