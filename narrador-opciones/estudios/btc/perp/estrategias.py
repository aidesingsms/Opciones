"""Prueba estrategias long/short de BTC en perpetuos con velas de 1 h de Coinbase (solo lectura, sin órdenes).

Costos: comisión+deslizamiento COSTO_LADO por lado y funding FUNDING_8H cada 8 h cobrado a cualquier posición
(conservador: en la realidad los shorts a veces cobran). Resultados en % del capital sin apalancamiento
(con apalancamiento x, multiplicar retornos y caídas por x, aproximadamente).
Uso: python3 estrategias.py velas_1h.csv
"""
import csv
import math
import sys
from datetime import datetime, timezone

COSTO_LADO = 0.0006      # 0.06 % por lado (comisión taker ~0.05 % + deslizamiento)
FUNDING_8H = 0.0001      # 0.01 % cada 8 h


def cargar(ruta):
    return [{k: float(v) for k, v in f.items()} for f in csv.DictReader(open(ruta))]


def agrupar(h1, horas):
    """Velas de N horas alineadas a UTC."""
    grupos, out = {}, []
    for b in h1:
        k = int(b["t"]) // (horas * 3600)
        grupos.setdefault(k, []).append(b)
    for k in sorted(grupos):
        g = grupos[k]
        if len(g) < horas * 0.8:
            continue
        out.append({"t": k * horas * 3600, "o": g[0]["o"], "h": max(x["h"] for x in g),
                    "l": min(x["l"] for x in g), "c": g[-1]["c"], "v": sum(x["v"] for x in g)})
    return out


def ema(vals, n):
    a, out, e = 2 / (n + 1), [], None
    for v in vals:
        e = v if e is None else e + a * (v - e)
        out.append(e)
    return out


def atr(bars, n=14):
    out, a = [], None
    for i, b in enumerate(bars):
        tr = b["h"] - b["l"] if i == 0 else max(b["h"] - b["l"], abs(b["h"] - bars[i - 1]["c"]), abs(b["l"] - bars[i - 1]["c"]))
        a = tr if a is None else a + (tr - a) / n
        out.append(a)
    return out


def anio(t):
    return datetime.fromtimestamp(t, timezone.utc).year


# ---------- Estrategia A: gatillo swing 4 h (adaptación simplificada de BTC SWING del panel) ----------
def gatillo_swing(b4, d1, n_swing=20, solo=None):
    """Ruptura con cierre de 4 h del máximo/mínimo de las últimas n_swing velas, a favor de la tendencia diaria
    (cierre D vs EMA 50 D) y de la EMA 50 de 4 h; vela fuerte (cuerpo ≥ 50 % del rango); volumen ≥ 1.1×;
    a ≤ 0.6 ATR D del nivel. Stop: extremo de las últimas 6 velas de 4 h, acotado a 0.75–2.5 ATR D.
    Parcial 50 % en 1R, stop a la entrada, luego móvil al extremo de 3 velas de 4 h. FALLIDA con 2 cierres
    de 4 h del otro lado del nivel. Salida a los 7 días sin parcial."""
    dc = [x["c"] for x in d1]
    ema_d, atr_d = ema(dc, 50), atr(d1)
    dia_idx = {int(x["t"]) // 86400: i for i, x in enumerate(d1)}
    e4 = ema([x["c"] for x in b4], 50)
    ops, pos = [], None
    for i in range(60, len(b4)):
        b = b4[i]
        di = dia_idx.get(int(b["t"]) // 86400 - 1)          # día cerrado anterior (sin mirar el futuro)
        if di is None or di < 50:
            continue
        ad = atr_d[di]
        if pos:
            lado, hecho = pos["lado"], None
            adverso, favor = (b["l"], b["h"]) if lado > 0 else (b["h"], b["l"])
            if (adverso - pos["stop"]) * lado <= 0:
                hecho = (pos["stop"], "stop")
            elif not pos["parcial"] and (favor - pos["obj1"]) * lado >= 0:
                pos["parcial"] = True
                pos["pnl_parcial"] = 0.5 * lado * (pos["obj1"] - pos["ent"]) / pos["ent"] - COSTO_LADO * 0.5
                pos["stop"] = pos["ent"]
            if not hecho:
                cierre_malo = (b["c"] - pos["nivel"]) * lado < 0
                pos["malos"] = pos["malos"] + 1 if cierre_malo else 0
                if not pos["parcial"] and pos["malos"] >= 2:
                    hecho = (b["c"], "fallida")
                elif not pos["parcial"] and i - pos["i"] >= 42:
                    hecho = (b["c"], "tiempo")
                elif pos["parcial"]:
                    ext = min(x["l"] for x in b4[i - 2:i + 1]) if lado > 0 else max(x["h"] for x in b4[i - 2:i + 1])
                    pos["stop"] = max(pos["stop"], ext) if lado > 0 else min(pos["stop"], ext)
            if hecho:
                px, motivo = hecho
                frac = 0.5 if pos["parcial"] else 1.0
                pnl = pos.get("pnl_parcial", 0) + frac * lado * (px - pos["ent"]) / pos["ent"] - COSTO_LADO * (1 + frac)
                pnl -= FUNDING_8H * (i - pos["i"]) * 4 / 8
                riesgo = abs(pos["ent"] - pos["stop0"]) / pos["ent"]
                ops.append({"t": pos["t"], "lado": lado, "pnl": pnl, "r": pnl / riesgo, "motivo": motivo, "riesgo": riesgo})
                pos = None
            continue
        prev = b4[i - n_swing:i]
        alto, bajo = max(x["h"] for x in prev), min(x["l"] for x in prev)
        rango = b["h"] - b["l"]
        fuerte = rango > 0 and abs(b["c"] - b["o"]) / rango >= 0.5
        volx = b["v"] / (sum(x["v"] for x in prev) / n_swing or 1)
        tend = 1 if d1[di]["c"] > ema_d[di] else -1
        for lado, nivel in ((1, alto), (-1, bajo)):
            if solo and lado != solo:
                continue
            if (b["c"] - nivel) * lado <= 0 or tend != lado or (b["c"] - e4[i]) * lado <= 0:
                continue
            if not fuerte or volx < 1.1 or abs(b["c"] - nivel) > 0.6 * ad or (b["c"] - b["o"]) * lado <= 0:
                continue
            ext = min(x["l"] for x in b4[i - 5:i + 1]) if lado > 0 else max(x["h"] for x in b4[i - 5:i + 1])
            dist = min(max(abs(b["c"] - ext), 0.75 * ad), 2.5 * ad)
            stop = b["c"] - lado * dist
            pos = {"lado": lado, "ent": b["c"], "stop": stop, "stop0": stop, "obj1": b["c"] + lado * dist,
                   "nivel": nivel, "i": i, "t": b["t"], "parcial": False, "malos": 0}
            break
    return ops


# ---------- Estrategias B, C, D: diarias, posición -1/0/+1 ----------
def posiciones_diarias(d1, regla):
    pos, out = 0, []
    for i in range(len(d1)):
        out.append(pos)
        pos = regla(d1, i, pos)       # decide al cierre del día i, se aplica al día i+1
    return out


def mom_regla(n, solo_largo=False):
    def r(d1, i, pos):
        if i < n:
            return 0
        s = 1 if d1[i]["c"] > d1[i - n]["c"] else -1
        return max(s, 0) if solo_largo else s
    return r


def donchian_regla(n_in=20, n_out=10):
    def r(d1, i, pos):
        if i < n_in:
            return 0
        hi_in, lo_in = max(x["h"] for x in d1[i - n_in:i]), min(x["l"] for x in d1[i - n_in:i])
        hi_out, lo_out = max(x["h"] for x in d1[i - n_out:i]), min(x["l"] for x in d1[i - n_out:i])
        c = d1[i]["c"]
        if pos > 0 and c < lo_out or pos < 0 and c > hi_out:
            pos = 0
        if pos == 0:
            pos = 1 if c > hi_in else -1 if c < lo_in else 0
        return pos
    return r


def evaluar_diario(d1, pos):
    """Serie diaria de retornos con costo al cambiar de posición y funding diario."""
    rets = []
    for i in range(1, len(d1)):
        p, p_ant = pos[i], pos[i - 1]
        r = p * (d1[i]["c"] / d1[i - 1]["c"] - 1)
        r -= COSTO_LADO * abs(p - p_ant) + FUNDING_8H * 3 * abs(p)
        rets.append((d1[i]["t"], r))
    return rets


def resumen(nombre, rets, ops=None):
    eq, pico, dd = 1.0, 1.0, 0.0
    por_anio = {}
    for t, r in rets:
        eq *= 1 + r
        pico = max(pico, eq)
        dd = min(dd, eq / pico - 1)
        por_anio.setdefault(anio(t), []).append(r)
    dias = len(rets)
    media = sum(r for _, r in rets) / dias
    sd = math.sqrt(sum((r - media) ** 2 for _, r in rets) / dias) or 1e-9
    anual = eq ** (365 / dias) - 1
    anios = " ".join(f"{a}:{(math.prod(1 + r for r in v) - 1) * 100:+.0f}%" for a, v in sorted(por_anio.items()))
    extra = ""
    if ops:
        gan = sum(1 for o in ops if o["pnl"] > 0) / len(ops) * 100
        extra = f" · ops {len(ops)} · ganan {gan:.0f}% · R medio {sum(o['r'] for o in ops) / len(ops):+.2f}"
    print(f"{nombre:<34} anual {anual * 100:+6.1f}% · caída máx {dd * 100:6.1f}% · Sharpe {media / sd * math.sqrt(365):+.2f}{extra}")
    print(f"{'':<34} {anios}")


def ops_a_diario(ops, d1):
    """Reparte el pnl de cada operación en su día de entrada (aproximación para curva y Sharpe)."""
    por_dia = {}
    for o in ops:
        k = int(o["t"]) // 86400
        por_dia[k] = por_dia.get(k, 0) + o["pnl"]
    return [(x["t"], por_dia.get(int(x["t"]) // 86400, 0)) for x in d1[1:]]


def main():
    h1 = cargar(sys.argv[1])
    b4, d1 = agrupar(h1, 4), agrupar(h1, 24)
    print(f"Datos: {len(h1)} velas 1 h · {len(d1)} días · {datetime.fromtimestamp(d1[0]['t'], timezone.utc):%Y-%m-%d} a "
          f"{datetime.fromtimestamp(d1[-1]['t'], timezone.utc):%Y-%m-%d} · costo {COSTO_LADO * 100:.2f}%/lado · funding {FUNDING_8H * 100:.2f}%/8h\n")
    resumen("D. Mantener long (referencia)", evaluar_diario(d1, [1] * len(d1)))
    for n in (20, 30, 60):
        resumen(f"B. Momentum {n} d long/short", evaluar_diario(d1, posiciones_diarias(d1, mom_regla(n))))
        resumen(f"B. Momentum {n} d solo long", evaluar_diario(d1, posiciones_diarias(d1, mom_regla(n, True))))
    resumen("C. Ruptura Donchian 20/10 d", evaluar_diario(d1, posiciones_diarias(d1, donchian_regla())))
    for n in (12, 20, 30):
        ops = gatillo_swing(b4, d1, n)
        resumen(f"A. Gatillo swing 4h (swing {n})", ops_a_diario(ops, d1), ops)
        for lado, txt in ((1, "solo long"), (-1, "solo short")):
            o2 = [o for o in ops if o["lado"] == lado]
            if o2:
                print(f"{'':<34} {txt}: {len(o2)} ops · R medio {sum(o['r'] for o in o2) / len(o2):+.2f} · "
                      f"suma {sum(o['pnl'] for o in o2) * 100:+.0f}%")
    ops = gatillo_swing(b4, d1, 20)
    mot = {}
    for o in ops:
        mot[o["motivo"]] = mot.get(o["motivo"], 0) + 1
    riesgo = sorted(o["riesgo"] for o in ops)
    print(f"\nGatillo swing 20: salidas {mot} · riesgo por operación (distancia al stop) mediana {riesgo[len(riesgo) // 2] * 100:.1f}%")


if __name__ == "__main__":
    main()
