"""Ruptura del máximo/mínimo del premercado (4:00–9:29 ET) en la apertura, ticker por ticker.
Velas de 5 min con premercado (Tradier, ~28 sesiones). Regla:
  - entre 9:30 y 9:45, la primera vela de 5 min que CIERRA por encima del máximo del premercado → CALL;
    por debajo del mínimo → PUT (la que ocurra primero)
  - entrada al cierre de esa vela; stop al otro lado del rango desde 9:30 hasta esa vela
  - objetivo 1R o 2R; salida a más tardar 10:30. Si una vela toca stop y objetivo a la vez, cuenta como stop (conservador)
Variantes: con stop en el nivel del premercado (más corto) y con filtro de que el precio abra dentro del rango del premercado.
"""
import json, statistics as st, datetime as D
from collections import defaultdict
from zoneinfo import ZoneInfo
ET = ZoneInfo("America/New_York")
BT = "/tmp/tvtest/bt/"
TKS = ["SPCX","SPY","QQQ","IWM","TSLA","NVDA","AAPL","AMZN","GOOGL","MSFT","META","AMD","MRVL","MSTR","PLTR","MU"]

def dias_de(tk):
    d = defaultdict(dict)
    for t, o, h, l, c, v in json.load(open(BT + tk + "_5all.json")):
        x = D.datetime.fromtimestamp(t, ET); d[x.date()][x.hour * 60 + x.minute] = (o, h, l, c, v)
    return d

def sim(M, m0, up, ent, stop, k):
    R = abs(ent - stop)
    if R <= ent * 0.0003: return None
    obj = ent + k * R if up else ent - k * R; ult = ent
    for m in range(m0, 630, 5):
        b = M.get(m)
        if not b: continue
        if (b[2] <= stop) if up else (b[1] >= stop): return -1.0
        if (b[1] >= obj) if up else (b[2] <= obj): return float(k)
        ult = b[3]
    return ((ult - ent) if up else (ent - ult)) / R

ops = defaultdict(list)
for tk in TKS:
    for dia, M in sorted(dias_de(tk).items()):
        pre = [M[m] for m in M if 240 <= m < 570]
        if len(pre) < 20 or 570 not in M: continue
        pmh, pml = max(b[1] for b in pre), min(b[2] for b in pre); dentro = pml <= M[570][0] <= pmh
        for m in (570, 575, 580):
            b = M.get(m)
            if not b: continue
            rng = [M[x] for x in range(570, m + 5, 5) if x in M]; hi, lo = max(x[1] for x in rng), min(x[2] for x in rng)
            for up, cond in ((True, b[3] > pmh), (False, b[3] < pml)):
                if not cond: continue
                base = {"tk": tk, "dia": str(dia), "up": up, "dentro": dentro}
                for var, stp in (("rango", lo if up else hi), ("nivel", pmh if up else pml)):
                    ops[var].append(dict(base, r1=sim(M, m + 5, up, b[3], stp, 1), r2=sim(M, m + 5, up, b[3], stp, 2)))
                break
            else:
                continue
            break

def fila(nom, L):
    L1 = [e for e in L if e["r1"] is not None]; L2 = [e for e in L if e["r2"] is not None]
    if not L1: return f"  {nom:<14} n=  0"
    n = len(L1)
    return (f"  {nom:<14} n={n:>3}  1R: llega {sum(e['r1'] >= 1 for e in L1)/n:4.0%} stop {sum(e['r1'] <= -1 for e in L1)/n:4.0%} R medio {st.mean(e['r1'] for e in L1):+.2f}"
            f"  |  2R: llega {sum(e['r2'] >= 2 for e in L2)/len(L2):4.0%} R medio {st.mean(e['r2'] for e in L2):+.2f}")

dias = sorted({e["dia"] for e in ops["rango"]}); mitad = dias[len(dias) // 2]
print(f"Ruptura del premercado · {len(dias)} sesiones ({dias[0]} a {dias[-1]}) · velas de 5 min · salida máx. 10:30\n")
for var, txt in (("rango", "stop al otro lado del rango desde 9:30"), ("nivel", "stop en el nivel del premercado (más corto)")):
    L = ops[var]; print(f"=== Variante: {txt} ===")
    print(fila("TODOS", L)); print(fila("  1ª mitad", [e for e in L if e["dia"] < mitad])); print(fila("  2ª mitad", [e for e in L if e["dia"] >= mitad]))
    print(fila("  CALL", [e for e in L if e["up"]])); print(fila("  PUT", [e for e in L if not e["up"]]))
    print(fila("  abre dentro", [e for e in L if e["dentro"]])); print(fila("  abre fuera", [e for e in L if not e["dentro"]]))
    print("  --- por ticker (ordenado por R medio a 1R) ---")
    filas = []
    for tk in TKS:
        S = [e for e in L if e["tk"] == tk and e["r1"] is not None]
        if S: filas.append((st.mean(e["r1"] for e in S), tk, S))
    for _, tk, S in sorted(filas, reverse=True):
        a = [e for e in S if e["dia"] < mitad]; b = [e for e in S if e["dia"] >= mitad]
        ma = st.mean(e["r1"] for e in a) if a else float("nan"); mb = st.mean(e["r1"] for e in b) if b else float("nan")
        print(fila(tk, S) + f"   · mitades {ma:+.2f} / {mb:+.2f}")
    print()
