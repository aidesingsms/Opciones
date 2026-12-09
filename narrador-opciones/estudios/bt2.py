"""Variantes: entrada en el cierre vs en el retesteo del nivel; stops y ventanas distintas. Métrica: resultado promedio en ATR por operación."""
import json, math, statistics as st, datetime as D
from collections import defaultdict
from zoneinfo import ZoneInfo
exec(open("backtest.py").read().split("ev = []")[0])  # reutiliza cargar, agrupar, ema
def sim(b1, fin, ent, up, A, obj, stop, vent):
    for x in range(fin, min(960, fin + vent)):
        r = b1.get(x)
        if not r: continue
        if ((ent - r[3]) if up else (r[2] - ent)) >= stop * A: return -stop
        if ((r[2] - ent) if up else (ent - r[3])) >= obj * A: return obj
    last = [b1[x][4] for x in range(fin, min(960, fin + vent)) if x in b1]
    return ((last[-1] - ent) if up else (ent - last[-1])) / A if last else 0.0
R = defaultdict(list)
CONF = [(1.0, 0.6, 15), (1.0, 1.0, 15), (1.0, 1.0, 30), (1.5, 1.0, 30), (2.0, 1.0, 30), (0.5, 0.5, 15)]
for tk in TKS:
    dias = cargar(tk); serie3 = []
    for dia, rows in dias.items():
        b1 = {r[0]: r for r in rows}; b3 = agrupar(rows, 3); b15 = agrupar(rows, 15); base = len(serie3); serie3 += b3
        trs = [max(b[2]-b[3], abs(b[2]-serie3[i-1][4]), abs(b[3]-serie3[i-1][4])) if i else b[2]-b[3] for i, b in enumerate(serie3)]
        atr = lambda i: (lambda w: sum(w)/len(w))(trs[max(0, i-13): i+1])
        def bbu(i):
            w = [x[4] for x in serie3[max(0, i-19): i+1]]; mu = sum(w)/len(w); sd = math.sqrt(sum((x-mu)**2 for x in w)/len(w)); return mu+2*sd, mu-2*sd
        usado = set()
        for i, b in enumerate(b3):
            k0 = b[0]; fin = k0 + 3
            if k0 < 585: continue
            ciclo = 570 + (k0-570)//15*15; jj = (ciclo-570)//15; p15 = b15[jj-1]; gi = base+i; A = atr(gi-1) or 1e-9
            prev_c = b3[i-1][4] if i else b[1]
            for up in (True, False):
                lvl = p15[2] if up else p15[3]
                if (ciclo, up) in usado or not ((b[4] > lvl and prev_c <= lvl) if up else (b[4] < lvl and prev_c >= lvl)): continue
                usado.add((ciclo, up))
                bu, bl = bbu(gi); vol20 = [x[5] for x in serie3[max(0, gi-20): gi]]; rv = b[5]/(sum(vol20)/len(vol20)) if vol20 else 1
                fuerte = ((b[4] > bu) if up else (b[4] < bl)) and rv >= 1.5
                for c in CONF:
                    R[("cierre", "todos", c)].append(sim(b1, fin, b[4], up, A, *c))
                    if fuerte: R[("cierre", "fuerte", c)].append(sim(b1, fin, b[4], up, A, *c))
                # retesteo: en los 9 min siguientes toca el nivel (±0.1 ATR) sin cerrar 1m al otro lado; entra en el nivel
                for x in range(fin, min(960, fin + 9)):
                    r = b1.get(x)
                    if not r: continue
                    if (r[4] < lvl - 0.2*A) if up else (r[4] > lvl + 0.2*A): break
                    if (r[3] <= lvl + 0.1*A) if up else (r[2] >= lvl - 0.1*A):
                        e = lvl + 0.1*A if up else lvl - 0.1*A
                        for c in CONF:
                            R[("retesteo", "todos", c)].append(sim(b1, x+1, e, up, A, *c))
                            if fuerte: R[("retesteo", "fuerte", c)].append(sim(b1, x+1, e, up, A, *c))
                        break
print(f"{'entrada':<9} {'filtro':<7} {'obj/stop/ventana':<18} {'n':>5} {'acierto':>8} {'prom ATR':>9}  (positivo = ventaja; sin comisiones ni spread)")
for k in sorted(R, key=lambda k: (k[0], k[1], k[2])):
    L = R[k]; n = len(L); g = sum(1 for x in L if x > 0)
    print(f"{k[0]:<9} {k[1]:<7} +{k[2][0]}/−{k[2][1]}/{k[2][2]}min{'':<5} {n:>5} {g/n:8.0%} {sum(L)/n:+9.3f}")
