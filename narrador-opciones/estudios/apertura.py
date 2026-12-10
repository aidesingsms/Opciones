"""Estrategias de apertura (entrada entre 9:30 y 9:45, salida a más tardar 10:30) con velas reales de 1 min (Tradier,
19 sesiones, 15 tickers) y máximo/mínimo del premercado. Resultado en R (R = distancia de la entrada al stop).
Stop por toque (mecha) del nivel de stop; objetivo 1R o 2R; si no llega a nada, sale a las 10:30 al precio.
Estrategias:
  ORB5        dirección de la vela 9:30–9:35; entra 9:35; stop al otro lado de esa vela (Zarattini, Barbon y Aziz)
  ORB5+vol    igual, solo si el volumen de los 5 primeros minutos es ≥1.5× el de los días anteriores (acción "en juego")
  GAP-SIGUE   hueco ≥0.3 % y la vela 9:30–9:35 cierra a favor del hueco → entra a favor
  GAP-LLENA   hueco ≥0.3 % y la vela 9:30–9:35 cierra en contra → entra hacia el cierre de ayer (llenar el hueco)
  PM-RUPTURA  primer cierre de 1 min por encima del máx. (o debajo del mín.) del premercado antes de las 9:45; stop al otro lado del rango desde 9:30
  EMPUJE      la vela 9:30–9:35 se mueve ≥0.35 % con cuerpo ≥70 % → continúa
  ORB15       ruptura del rango 9:30–9:45 (primer cierre de 1 min fuera, hasta 10:15); stop al otro lado del rango
"""
import json, statistics as st, datetime as D
from collections import defaultdict
from zoneinfo import ZoneInfo
ET = ZoneInfo("America/New_York")
BT = "/tmp/tvtest/bt/"
TKS = ["SPCX","SPY","QQQ","IWM","TSLA","NVDA","AAPL","AMZN","GOOGL","MSFT","META","AMD","MRVL","MSTR","PLTR","MU"]
FOCO = ["SPCX", "PLTR", "SPY", "QQQ"]
FIN = 630   # 10:30
PRE = json.load(open(BT + "premercado.json"))

def dias_de(tk):
    d = defaultdict(dict)
    for t, o, h, l, c, v in json.load(open(BT + tk + ".json")):
        x = D.datetime.fromtimestamp(t, ET); m = x.hour * 60 + x.minute
        if 570 <= m < 960: d[x.date()][m] = (o, h, l, c, v)
    return {k: v for k, v in sorted(d.items()) if 570 in v and len(v) > 300}

def sim(M, m0, up, ent, stop, k):
    R = abs(ent - stop)
    if R <= ent * 0.0003: return None
    obj = ent + k * R if up else ent - k * R; ult = ent
    for m in range(m0, FIN):
        b = M.get(m)
        if not b: continue
        if (b[2] <= stop) if up else (b[1] >= stop): return -1.0
        if (b[1] >= obj) if up else (b[2] <= obj): return float(k)
        ult = b[3]
    return ((ult - ent) if up else (ent - ult)) / R

def vela(M, a, b):
    xs = [M[m] for m in range(a, b) if m in M]
    return (xs[0][0], max(x[1] for x in xs), min(x[2] for x in xs), xs[-1][3], sum(x[4] for x in xs)) if xs else None

ops = defaultdict(list)
for tk in TKS:
    dias = dias_de(tk); prev_close = None; vols5 = []
    for dia, M in dias.items():
        v5 = vela(M, 570, 575); pre = PRE.get(tk, {}).get(str(dia))
        if not v5: prev_close = M[max(M)][3]; continue
        o5, h5, l5, c5, vol5 = v5; rg = h5 - l5; up5 = c5 > o5; cuerpo = abs(c5 - o5) / rg if rg else 0
        rvol = vol5 / st.mean(vols5[-14:]) if len(vols5) >= 5 else None
        e = M.get(575, (c5,))[0]                      # entrada 9:35 (apertura de la 2.ª vela)
        add = lambda nom, up, ent, stp, m0: ops[nom].append({"tk": tk, "dia": str(dia), "r1": sim(M, m0, up, ent, stp, 1), "r2": sim(M, m0, up, ent, stp, 2)})
        if cuerpo >= 0.1:
            add("ORB5", up5, e, l5 if up5 else h5, 575)
            if rvol and rvol >= 1.5: add("ORB5+vol", up5, e, l5 if up5 else h5, 575)
            if abs(c5 - o5) / o5 >= 0.0035 and cuerpo >= 0.7: add("EMPUJE", up5, e, l5 if up5 else h5, 575)
        if prev_close:
            gap = (M[570][0] - prev_close) / prev_close
            if abs(gap) >= 0.003:
                if (gap > 0) == up5: add("GAP-SIGUE", gap > 0, e, l5 if gap > 0 else h5, 575)
                else: add("GAP-LLENA", gap < 0, e, l5 if gap < 0 else h5, 575)   # contra el hueco: stop al otro lado de la vela 9:30–9:35
        if pre:
            pmh, pml = pre[0], pre[1]
            for m in range(570, 585):
                b = M.get(m)
                if not b: continue
                x = vela(M, 570, m + 1)
                if b[3] > pmh: add("PM-RUPTURA", True, b[3], x[2], m + 1); break
                if b[3] < pml: add("PM-RUPTURA", False, b[3], x[1], m + 1); break
        v15 = vela(M, 570, 585)
        if v15:
            for m in range(585, 615):
                b = M.get(m)
                if not b: continue
                if b[3] > v15[1]: add("ORB15", True, b[3], v15[2], m + 1); break
                if b[3] < v15[2]: add("ORB15", False, b[3], v15[1], m + 1); break
        vols5.append(vol5); prev_close = M[max(M)][3]

def fila(nom, L, k="r1"):
    L = [e for e in L if e[k] is not None]
    if not L: return f"  {nom:<26} n=  0"
    n = len(L); tgt = 1 if k == "r1" else 2
    return f"  {nom:<26} n={n:>3}  llega {tgt}R {sum(e[k] >= tgt for e in L)/n:4.0%}  stop {sum(e[k] <= -1 for e in L)/n:4.0%}  R medio {st.mean(e[k] for e in L):+.3f}  R total {sum(e[k] for e in L):+6.1f}"

dias_tot = len({e["dia"] for L in ops.values() for e in L})
print(f"Estrategias de apertura · {dias_tot} sesiones · {len(TKS)} tickers · salida máx. 10:30\n")
for nom in ("ORB5", "ORB5+vol", "EMPUJE", "GAP-SIGUE", "GAP-LLENA", "PM-RUPTURA", "ORB15"):
    L = ops[nom]; print(f"=== {nom} ===")
    print(fila("todos · objetivo 1R", L)); print(fila("todos · objetivo 2R", L, "r2"))
    for tk in FOCO:
        S = [e for e in L if e["tk"] == tk]
        if S: print(fila(f"{tk} · 1R", S)); print(fila(f"{tk} · 2R", S, "r2"))
    dias = sorted({e["dia"] for e in L}); mitad = dias[len(dias) // 2] if dias else ""
    print(fila("1ª mitad · 1R", [e for e in L if e["dia"] < mitad])); print(fila("2ª mitad · 1R", [e for e in L if e["dia"] >= mitad])); print()
