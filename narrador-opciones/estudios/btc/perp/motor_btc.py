"""Réplica del motor de gatillos de opciones (app/private/index.html) aplicada a BTC, para probar en papel (solo lectura).

Igual que el motor: plan por lado desde niveles clave (máx/mín/cierre de ayer UTC, máx/mín del día, apertura UTC,
apertura semanal, ORB de la apertura de EE. UU., VWAP, OB, redondos), entrada = primer nivel ≥0.5 ATR más allá del
precio, parcial ≥1 ATR más allá de la entrada, final ≥0.75 ATR más allá de la parcial, stop = nivel detrás del precio
(0.5–3 ATR del precio y ≥1 ATR de la entrada). Activación con cierre más allá de la entrada, lado correcto del VWAP,
no perseguir (≤1 ATR), vela fuerte, volumen ≥1.5× (2× con liquidez baja), media de 15 min a favor. Modo RUPTURA o
RETESTEO (±0.25 ATR, hasta 10 velas). Salidas: STOP, FALLIDA (cierre de vuelta antes de la parcial), TIEMPO (30 velas
sin parcial, regla BTC), parcial → stop a la entrada, 50 % en parcial y 50 % en final.
Sin GEX (en BTC solo hay el proxy de IBIT en horario de mercado) ni delta de agresores (no hay histórico).
Uso: python3 motor_btc.py velas_1m.csv [minutos_por_vela]
"""
import csv
import random
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
MERGE = 0.0008
OB_MIN_WIDTH = 0.0008


def cargar(ruta):
    return [(int(f["t"]), float(f["o"]), float(f["h"]), float(f["l"]), float(f["c"]), float(f["v"])) for f in csv.DictReader(open(ruta))]


def velas(m1, tf):
    out, cur = [], None
    for t, o, h, l, c, v in m1:
        k = t // (tf * 60) * tf * 60
        if cur and cur["t"] == k:
            cur["h"], cur["l"], cur["c"], cur["v"] = max(cur["h"], h), min(cur["l"], l), c, cur["v"] + v
        else:
            cur = {"t": k, "o": o, "h": h, "l": l, "c": c, "v": v}
            out.append(cur)
    # contexto por vela: día UTC, VWAP del día, máx/mín del día, apertura del día y de la semana, ORB EE. UU., media 15 min
    dia_info, pv, vv, dia = {}, 0.0, 0.0, None
    cierres15, ult15 = [], None
    for b in out:
        d = b["t"] // 86400
        if d != dia:
            if dia is not None:
                dia_info[dia] = dict(hoy)
            dia, pv, vv = d, 0.0, 0.0
            hoy = {"h": b["h"], "l": b["l"], "o": b["o"], "c": b["c"]}
            orb = []
        hoy["h"], hoy["l"], hoy["c"] = max(hoy["h"], b["h"]), min(hoy["l"], b["l"]), b["c"]
        pv += (b["h"] + b["l"] + b["c"]) / 3 * b["v"]
        vv += b["v"]
        b["vwap"] = pv / vv if vv else b["c"]
        b["dia"], b["hoy_h"], b["hoy_l"], b["hoy_o"] = d, hoy["h"], hoy["l"], hoy["o"]
        et = datetime.fromtimestamp(b["t"], ET)
        m_et = et.hour * 60 + et.minute
        if 570 <= m_et < 585:
            orb.append(b)
        b["orb"] = (max(x["h"] for x in orb), min(x["l"] for x in orb)) if orb and m_et >= 585 else None
        b["m_et"], b["wd"] = m_et, et.weekday()
        k15 = b["t"] // 900
        if ult15 is not None and k15 != ult15:
            cierres15.append(prev_c)
        ult15, prev_c = k15, b["c"]
        b["media15"] = (sum(cierres15[-14:]) + b["c"]) / (len(cierres15[-14:]) + 1) if len(cierres15) >= 8 else None
    dia_info[dia] = hoy
    return out, dia_info


def sesion(b):
    m, wd = b["m_et"], b["wd"]
    if (wd == 4 and m >= 1020) or wd == 5 or (wd == 6 and m < 1140):
        return "FDS", "baja"
    if 570 <= m < 960 and wd < 5:
        return "US", "alta"
    if 180 <= m < 570:
        return "LON", "media"
    if 960 <= m < 1140:
        return "TRANS", "baja"
    return "ASIA", "media"


def niveles(B, i, dias, semana_o):
    b, px = B[i], B[i]["c"]
    L = []
    ayer = dias.get(b["dia"] - 1)
    if ayer:
        L += [(ayer["h"], 7), (ayer["l"], 7), (ayer["c"], 4)]
    L += [(b["hoy_h"], 6), (b["hoy_l"], 6), (b["hoy_o"], 6), (b["vwap"], 3)]
    if semana_o:
        L.append((semana_o, 7))
    if b["orb"]:
        L += [(b["orb"][0], 5), (b["orb"][1], 5)]
    A = atr(B, i)
    min_c, max_c = float("inf"), float("-inf")     # mínimo/máximo de cierres desde j+4 hasta i
    for j in range(i - 4, max(0, i - 200) - 1, -1):
        n4 = B[j + 4]
        min_c, max_c = min(min_c, n4["c"]), max(max_c, n4["c"])
        x, nx = B[j], B[j + 1:j + 4]
        if (x["h"] - x["l"]) / x["c"] < OB_MIN_WIDTH:
            continue
        if x["c"] < x["o"] and any(n["c"] >= x["h"] + 1.5 * A for n in nx) and min_c >= x["l"]:
            L.append((x["l"], 7))
        elif x["c"] > x["o"] and any(n["c"] <= x["l"] - 1.5 * A for n in nx) and max_c <= x["h"]:
            L.append((x["h"], 7))
    for k in range(-1, 3):
        L.append(((px // 1000 + k) * 1000, 4))
    cerca = lambda d: sum(1 for v, _ in L if 0.5 * A <= d * (v - px) and abs(v - px) / px <= 0.01)
    up, dn = cerca(1), cerca(-1)
    for k in range(1, 5):
        if up < 3:
            L.append(((px // 250 + k) * 250, 1))
        if dn < 3:
            L.append((((-(-px // 250)) - k) * 250, 1))
    L.sort()
    out = []
    for v, r in L:
        if out and abs(v - out[-1][0]) / px < MERGE:
            if r > out[-1][1]:
                out[-1] = (v, r)
        else:
            out.append((v, r))
    return [v for v, _ in out]


def atr(B, i):
    w = B[max(0, i - 13):i + 1]
    return sum(x["h"] - x["l"] for x in w) / len(w)


def plan(B, i, dias, semana_o, lado):
    px, A = B[i]["c"], atr(B, i)
    K = niveles(B, i, dias, semana_o)
    mas_alla = lambda desde, d: sorted([v for v in K if lado * (v - desde) >= d], key=lambda v: lado * v)
    e = mas_alla(px, 0.5 * A)
    if not e or A <= 0:
        return None
    ent = e[0]
    p = mas_alla(ent, A)
    par = p[0] if p else ent + lado * 1.5 * A
    f = mas_alla(par, 0.75 * A)
    fin = f[0] if f else par + lado * A
    atras = sorted([v for v in K if 0.5 * A <= -lado * (v - px) <= 3 * A and abs(ent - v) >= A], key=lambda v: -lado * v)
    stop = atras[0] if atras else px - lado * A
    return {"ent": ent, "par": par, "fin": fin, "stop": stop, "A": A, "hecho": i}


def vela_fuerte(b, lado):
    r = b["h"] - b["l"]
    if r <= 0 or (b["c"] - b["o"]) * lado <= 0:
        return False
    pos = (b["c"] - b["l"]) / r
    return (pos >= 0.67 if lado > 0 else pos <= 0.33) and abs(b["c"] - b["o"]) / r >= 0.5


def volx(B, i):
    prev = B[max(0, i - 20):i]
    m = sum(x["v"] for x in prev) / len(prev) if prev else 0
    return B[i]["v"] / m if m else None


def filtros(B, i, P, lado):
    b, A = B[i], P["A"]
    if abs(b["c"] - P["ent"]) > A:
        return "perseguir"
    if not vela_fuerte(b, lado):
        return "vela"
    vm = 2.0 if sesion(b)[1] == "baja" else 1.5
    vx = volx(B, i)
    if vx is not None and vx < vm:
        return "volumen"
    if b["media15"] is not None and (b["c"] - b["media15"]) * lado <= 0:
        return "15min"
    return None


def simular(B, dias, modo="MIXTO_RET", seed=None):
    """modo: RUPTURA (entra al cierre), RETESTEO (espera retesteo), MIXTO_RET (como el motor en MIXTO sin GEX:
    filtro débil → retesteo; todo pasa → retesteo, porque sin GEX negativo el motor usa RETESTEO)."""
    rnd = random.Random(seed)
    ops = []
    for lado in (1, -1):
        est, P, tr, semana_o, sem = "V", None, None, None, None
        for i in range(300, len(B)):
            b = B[i]
            wk = (b["dia"] + 3) // 7
            if wk != sem:
                sem, semana_o = wk, b["o"]
            if est == "V":
                if P is None or (b["t"] // 900 != B[P["hecho"]]["t"] // 900):
                    P = plan(B, i - 1, dias, semana_o, lado)
                if P is None:
                    continue
                if (b["c"] - P["stop"]) * lado < 0:
                    P = None
                    continue
                if (b["c"] - P["ent"]) * lado > 0:
                    if (b["c"] - b["vwap"]) * lado <= 0:
                        continue
                    fw = filtros(B, i, P, lado)
                    if fw and fw in ("perseguir", "vela", "volumen") and modo != "RUPTURA":
                        est, tr = "R", {"P": P, "wait": 0, "fw": fw}
                        P = None
                        continue
                    if fw:
                        continue
                    if modo == "RUPTURA":
                        tr = abrir(B, i, P, lado, "ruptura", seed and rnd)
                        est, P = "A", None
                    else:
                        est, tr, P = "R", {"P": P, "wait": 0, "fw": None}, None
                    continue
                if (b["h"] >= P["par"] if lado > 0 else b["l"] <= P["par"]) or (b["c"] - P["ent"]) * lado > P["A"]:
                    P = None
            elif est == "R":
                Q = tr["P"]
                tr["wait"] += 1
                if (b["c"] - Q["stop"]) * lado < 0 or (b["h"] >= Q["par"] if lado > 0 else b["l"] <= Q["par"]) or tr["wait"] > 10:
                    est, tr = "V", None
                    continue
                toca = b["l"] <= Q["ent"] + 0.25 * Q["A"] if lado > 0 else b["h"] >= Q["ent"] - 0.25 * Q["A"]
                if toca and (b["c"] - Q["ent"]) * lado > 0 and vela_fuerte(b, lado):
                    tr = abrir(B, i, Q, lado, "retesteo", seed and rnd)
                    est = "A"
            else:
                fin = paso(B, i, tr)
                if fin:
                    ops.append(fin)
                    est, tr = "V", None
    return ops


def abrir(B, i, P, lado, via, rnd=None):
    b = B[i]
    if rnd:   # azar: misma entrada, stop y objetivos reflejados, dirección al azar
        if rnd.random() < 0.5:
            lado = -lado
            P = {**P, "stop": 2 * b["c"] - P["stop"], "par": 2 * b["c"] - P["par"], "fin": 2 * b["c"] - P["fin"], "ent": b["c"]}
    ses = sesion(b)[0]
    return {"lado": lado, "P": P, "fill": b["c"], "stop": P["stop"], "estado": "ACT", "n": 0, "i": i, "t": b["t"], "via": via,
            "ses": ses, "volx": volx(B, i), "riesgo": abs(b["c"] - P["stop"]) / b["c"],
            "par_atr": abs(P["par"] - b["c"]) / P["A"], "stop_atr": abs(b["c"] - P["stop"]) / P["A"]}


def paso(B, i, tr):
    b, P, lado = B[i], tr["P"], tr["lado"]
    tr["n"] += 1
    rsk = abs(tr["fill"] - P["stop"]) or 1e-9
    r_de = lambda px: lado * (px - tr["fill"]) / rsk
    toca_stop = (b["l"] <= tr["stop"]) if lado > 0 else (b["h"] >= tr["stop"])
    toca_fin = (b["h"] >= P["fin"]) if lado > 0 else (b["l"] <= P["fin"])
    toca_par = (b["h"] >= P["par"]) if lado > 0 else (b["l"] <= P["par"])
    res = None
    if toca_stop:
        res = ("STOP", -1.0) if tr["estado"] == "ACT" else ("ENTRADA", 0.5 * r_de(P["par"]))
    elif toca_fin:
        res = ("FINAL", 0.5 * r_de(P["par"]) + 0.5 * r_de(P["fin"]))
    elif tr["estado"] == "ACT" and not toca_par and (b["c"] - P["ent"]) * lado < 0:
        res = ("FALLIDA", r_de(b["c"]))
    elif tr["estado"] == "ACT" and not toca_par and tr["n"] >= 30:
        res = ("TIEMPO", r_de(b["c"]))
    elif tr["estado"] == "ACT" and toca_par:
        tr["estado"], tr["stop"] = "PAR", P["ent"]
    if res:
        return {**{k: tr[k] for k in ("lado", "t", "via", "ses", "volx", "riesgo", "par_atr", "stop_atr")}, "motivo": res[0], "r": res[1], "i0": tr["i"], "i1": i, "fill": tr["fill"], "ent": P["ent"], "A": P["A"]}
    return None


def examen(nombre, ops, costo_lado, azar=None):
    if len(ops) < 30:
        print(f"{nombre:<44} n={len(ops):4d}  POCOS DATOS")
        return
    neto = [o["r"] - 2 * costo_lado / o["riesgo"] for o in ops]
    ops_t = sorted(zip(ops, neto), key=lambda x: x[0]["t"])
    n = len(ops_t)
    m = lambda xs: sum(xs) / len(xs) if xs else 0
    h1, h2 = [x for _, x in ops_t[:n // 2]], [x for _, x in ops_t[n // 2:]]
    nuevos = [x for _, x in ops_t[int(n * 0.7):]]
    bruto = m([o["r"] for o in ops])
    costo_r = m([2 * costo_lado / o["riesgo"] for o in ops])
    a1 = sum(1 for o in ops if o["motivo"] in ("FINAL", "ENTRADA")) / n * 100
    za = f" azar {m([o['r'] for o in azar]):+.2f}" if azar else ""
    pasa = m(neto) > 0 and m(h1) > 0 and m(h2) > 0 and m(nuevos) > 0 and (azar is None or bruto > m([o["r"] for o in azar]))
    print(f"{nombre:<44} n={n:4d} parcial {a1:3.0f}%  R bruto {bruto:+.2f}  costo {costo_r:.2f}R  R neto {m(neto):+.2f}  "
          f"mitades {m(h1):+.2f}/{m(h2):+.2f}  nuevos {m(nuevos):+.2f}{za}  {'PASA' if pasa else 'NO PASA'}")


def main():
    m1 = cargar(sys.argv[1])
    tf = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    B, dias = velas(m1, tf)
    d0, d1 = datetime.fromtimestamp(B[0]["t"], timezone.utc), datetime.fromtimestamp(B[-1]["t"], timezone.utc)
    print(f"BTC velas de {tf} min: {len(B)} · {d0:%Y-%m-%d} a {d1:%Y-%m-%d}\n")
    for modo in ("RUPTURA", "MIXTO_RET"):
        ops = simular(B, dias, modo)
        az = simular(B, dias, modo, seed=7)
        mot = {}
        for o in ops:
            mot[o["motivo"]] = mot.get(o["motivo"], 0) + 1
        rs = sorted(o["riesgo"] for o in ops)
        print(f"--- modo {modo}: salidas {mot} · distancia al stop mediana {rs[len(rs) // 2] * 100:.2f}% ---")
        examen("tal cual, costo taker 0.06%/lado", ops, 0.0006, az)
        examen("tal cual, costo maker 0.02%/lado", ops, 0.0002, az)
        examen("sin costo (ventaja pura)", ops, 0.0, az)
        examen("+ filtro A+B (parcial<1.5 ATR, stop<2.5)", [o for o in ops if o["par_atr"] < 1.5 and o["stop_atr"] < 2.5 and (o["volx"] or 0) < 1.5], 0.0002)
        for s in ("US", "LON", "ASIA", "TRANS", "FDS"):
            examen(f"  solo sesión {s} (maker)", [o for o in ops if o["ses"] == s], 0.0002)
        examen("  solo CALL (maker)", [o for o in ops if o["lado"] > 0], 0.0002)
        examen("  solo PUT (maker)", [o for o in ops if o["lado"] < 0], 0.0002)
        print()


if __name__ == "__main__":
    main()
