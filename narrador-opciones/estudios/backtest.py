"""Backtest del ciclo de 15 min (después de 9:45), cambio de hora y disparo 3m sobre máximo/mínimo de 15m anterior.
Datos: velas de 1 min con volumen de Tradier (19 días). Solo lectura. Resultado en ATR de 3 min."""
import json, math, statistics as st, datetime as D
from collections import defaultdict
from zoneinfo import ZoneInfo
ET = ZoneInfo("America/New_York")
TKS = ["SPY","QQQ","IWM","TSLA","NVDA","AAPL","AMZN","GOOGL","MSFT","META","AMD","MRVL","MSTR","PLTR","MU"]
OBJ, STOP, VENT = 1.0, 0.6, 15          # objetivo +1 ATR, stop -0.6 ATR, ventana 15 min

def cargar(tk):
    dias = defaultdict(list)
    for t, o, h, l, c, v in json.load(open(tk + ".json")):
        d = D.datetime.fromtimestamp(t, ET); m = d.hour * 60 + d.minute
        if 570 <= m < 960: dias[d.date()].append((m, o, h, l, c, v))
    return {k: v for k, v in sorted(dias.items()) if len(v) >= 380}   # días completos (sin medio día)

def agrupar(rows, n):
    out = {}
    for m, o, h, l, c, v in rows:
        k = 570 + (m - 570) // n * n
        if k in out: a = out[k]; out[k] = (k, a[1], max(a[2], h), min(a[3], l), c, a[5] + v)
        else: out[k] = (k, o, h, l, c, v)
    return [out[k] for k in sorted(out)]

def ema(xs, n):
    k, e, out = 2 / (n + 1), None, []
    for x in xs: e = x if e is None else x * k + e * (1 - k); out.append(e)
    return out

ev = []          # eventos de disparo
horas = []       # estudio de cambio de hora y de cada cuarto
orr = []         # rango de apertura
for tk in TKS:
    dias = cargar(tk); prev_cierre = None; serie3 = []
    for dia, rows in dias.items():
        b1 = {r[0]: r for r in rows}
        b3 = agrupar(rows, 3); b15 = agrupar(rows, 15)
        # ATR 3m y Bollinger 20,2 con historia continua entre días
        base = len(serie3); serie3 += b3
        trs = [max(b[2] - b[3], abs(b[2] - serie3[i - 1][4]), abs(b[3] - serie3[i - 1][4])) if i else b[2] - b[3] for i, b in enumerate(serie3)]
        def atr(i): w = trs[max(0, i - 13): i + 1]; return sum(w) / len(w)
        def bb(i):
            w = [x[4] for x in serie3[max(0, i - 19): i + 1]]; mu = sum(w) / len(w); sd = math.sqrt(sum((x - mu) ** 2 for x in w) / len(w)); return mu, mu + 2 * sd, mu - 2 * sd, (4 * sd / mu if mu else 0)
        anchos = [bb(i)[3] for i in range(len(serie3))]
        e9, e21 = ema([b[4] for b in b15], 9), ema([b[4] for b in b15], 21)
        pv = vv = 0; vwap = {}
        for m, o, h, l, c, v in rows: pv += (h + l + c) / 3 * v; vv += v; vwap[m] = pv / vv if vv else c
        # rango de apertura 9:30-9:45
        orh, orl = b15[0][2], b15[0][3]
        # cuartos de hora: dirección del cuarto anterior vs el siguiente
        for j in range(2, len(b15)):
            a, b = b15[j - 1], b15[j]; k = b[0]
            da, db = a[4] - a[1], b[4] - b[1]; A = atr(base + (k - 570) // 3 - 1) or 1e-9
            horas.append({"tk": tk, "k": k, "hora": k % 60 == 0, "giro": (da > 0) != (db > 0), "mov": abs(db) / A,
                          "rango": (b[2] - b[3]) / A, "rango_prev": (a[2] - a[3]) / A})
        # rotura del rango de apertura después de 9:45
        for m in range(585, 960):
            r = b1.get(m)
            if r and (r[4] > orh or r[4] < orl):
                up = r[4] > orh; A = atr(base + 5); fut = [b1[x] for x in range(m + 1, min(960, m + 31)) if x in b1]
                mfe = max(((x[2] - r[4]) if up else (r[4] - x[3])) for x in fut) / A if fut else 0
                orr.append({"tk": tk, "up": up, "min": m - 585, "mfe30": mfe}); break
        # disparos de 3m sobre el máximo / mínimo de la vela de 15m anterior (uno por lado y ciclo)
        usado = set()
        for i, b in enumerate(b3):
            k0 = b[0]; fin = k0 + 3
            if k0 < 585: continue                                   # solo desde 9:45
            ciclo = 570 + (k0 - 570) // 15 * 15; jj = (ciclo - 570) // 15
            if jj < 1: continue
            p15 = b15[jj - 1]; gi = base + i; A = atr(gi - 1) or 1e-9
            prev_c = b3[i - 1][4] if i else b[1]
            for up in (True, False):
                lvl = p15[2] if up else p15[3]
                if (ciclo, up) in usado: continue
                if not ((b[4] > lvl and prev_c <= lvl) if up else (b[4] < lvl and prev_c >= lvl)): continue
                usado.add((ciclo, up))
                mu, bu, bl, w = bb(gi); w0 = anchos[gi - 1] if gi else w
                hist = anchos[max(0, gi - 100): gi]; pct = sum(1 for x in hist if x <= min(anchos[max(0, gi - 5): gi + 1])) / len(hist) if hist else 1
                rg = b[2] - b[3] or 1e-9; vol20 = [x[5] for x in serie3[max(0, gi - 20): gi]]; rv = b[5] / (sum(vol20) / len(vol20)) if vol20 else 1
                # escalera: velas de 3m dentro del ciclo antes del disparo haciendo máximos (o mínimos) progresivos
                en = [x for x in b3 if ciclo <= x[0] <= k0]
                esc = sum(1 for a2, b2 in zip(en, en[1:]) if (b2[2] > a2[2] and b2[3] >= a2[3]) if up) if up else sum(1 for a2, b2 in zip(en, en[1:]) if (b2[3] < a2[3] and b2[2] <= a2[2]))
                hi_dia = max(x[2] for x in rows if x[0] < fin); lo_dia = min(x[3] for x in rows if x[0] < fin)
                obst = [x for x in ([hi_dia, orh] if up else [lo_dia, orl]) if (x > b[4] if up else x < b[4])]
                room = (min(obst) - b[4] if up else b[4] - max(obst)) / A if obst else 9.0
                t15 = e9[jj - 1] > e21[jj - 1]
                # resultado: +1 ATR antes de -0.6 ATR en los siguientes 15 min (1 min; empate = pérdida)
                ent = b[4]; res = "tiempo"; mfe = mae = 0.0
                for x in range(fin, min(960, fin + VENT)):
                    r = b1.get(x)
                    if not r: continue
                    fav = (r[2] - ent) if up else (ent - r[3]); adv = (ent - r[3]) if up else (r[2] - ent)
                    mfe = max(mfe, fav / A); mae = max(mae, adv / A)
                    if adv >= STOP * A: res = "stop"; break
                    if fav >= OBJ * A: res = "obj"; break
                ev.append({"tk": tk, "dia": str(dia), "up": up, "min_ciclo": fin - ciclo, "hora": k0 // 60, "bb_fuera": (b[4] > bu) if up else (b[4] < bl),
                           "expande": w / w0 >= 1.15 if w0 else False, "squeeze": pct <= 0.2, "cuerpo": abs(b[4] - b[1]) / rg >= 0.6, "rvol": rv,
                           "escalera": esc, "room": room, "tend": t15 == up, "vwap": (ent > vwap.get(fin - 1, ent)) == up,
                           "min_a_hora": 60 - (fin % 60) if fin % 60 else 60, "res": res, "mfe": mfe, "mae": mae})

def tabla(nombre, L):
    n = len(L)
    if not n: return f"{nombre:<44} n=   0"
    w = sum(1 for e in L if e["res"] == "obj"); s = sum(1 for e in L if e["res"] == "stop")
    return f"{nombre:<44} n={n:>4}  objetivo {w/n:5.0%}  stop {s/n:5.0%}  tiempo {(n-w-s)/n:5.0%}  MFE med {st.median(e['mfe'] for e in L):4.2f} ATR"

print("=== DISPARO 3m que cierra sobre máx/mín de 15m anterior (desde 9:45) · objetivo +1 ATR antes de −0.6 ATR en 15 min ===")
print(tabla("Base (sin filtros)", ev))
F = {"Cierra fuera de Bollinger": lambda e: e["bb_fuera"], "Bandas se abren ≥15%": lambda e: e["expande"], "Venía de compresión (≤20%)": lambda e: e["squeeze"],
     "Cuerpo ≥60%": lambda e: e["cuerpo"], "Volumen ≥1.5×": lambda e: e["rvol"] >= 1.5, "Escalera ≥2": lambda e: e["escalera"] >= 2,
     "Recorrido ≥1 ATR": lambda e: e["room"] >= 1, "Tendencia 15m a favor": lambda e: e["tend"], "Lado correcto del VWAP": lambda e: e["vwap"],
     "Más de 5 min para el cambio de hora": lambda e: e["min_a_hora"] > 5}
for k, f in F.items(): print(tabla("  + " + k, [e for e in ev if f(e)]), "| sin:", tabla("", [e for e in ev if not f(e)])[44:70])
combo = lambda e: e["bb_fuera"] and e["rvol"] >= 1.5 and e["room"] >= 1 and e["tend"] and e["vwap"]
print(tabla("COMBO: Bollinger+vol+recorrido+tend+VWAP", [e for e in ev if combo(e)]))
print(tabla("COMBO + cuerpo ≥60%", [e for e in ev if combo(e) and e["cuerpo"]]))
print(tabla("COMBO + expansión", [e for e in ev if combo(e) and e["expande"]]))
print("\n--- por minuto del ciclo en que cierra la vela de 3m (base / combo) ---")
for m in (3, 6, 9, 12, 15): print(tabla(f"  minuto {m}", [e for e in ev if e["min_ciclo"] == m]), "|", tabla("", [e for e in ev if e["min_ciclo"] == m and combo(e)])[44:120])
print("\n--- por hora del día (base) ---")
for h in range(9, 16): print(tabla(f"  {h}:00–{h}:59", [e for e in ev if e["hora"] == h]))
print("\n--- CALL vs PUT (combo) ---")
for up in (True, False): print(tabla("  " + ("CALL" if up else "PUT"), [e for e in ev if e["up"] == up and combo(e)]))
print("\n--- por ticker (combo) ---")
for tk in TKS: print(tabla("  " + tk, [e for e in ev if e["tk"] == tk and combo(e)]))

print("\n=== CAMBIO DE HORA: ¿el cuarto de hora que empieza en :00 gira respecto al cuarto anterior? ===")
for nom, f in (("Cuartos que empiezan en hora en punto", lambda x: x["hora"]), ("Otros cuartos (:15, :30, :45)", lambda x: not x["hora"])):
    L = [x for x in horas if f(x)]
    print(f"{nom:<40} n={len(L):>4}  gira {sum(x['giro'] for x in L)/len(L):5.0%}  movimiento med {st.median(x['mov'] for x in L):.2f} ATR  rango med {st.median(x['rango'] for x in L):.2f} ATR")
for k in range(600, 960, 15):
    L = [x for x in horas if x["k"] == k]
    if L: print(f"  {k//60}:{k%60:02d}  n={len(L):>3}  gira {sum(x['giro'] for x in L)/len(L):5.0%}  rango med {st.median(x['rango'] for x in L):.2f} ATR (cuarto anterior {st.median(x['rango_prev'] for x in L):.2f})")

print("\n=== RANGO DE APERTURA 9:30–9:45: primera ruptura después de 9:45 ===")
print(f"n={len(orr)}  rompe arriba {sum(o['up'] for o in orr)/len(orr):.0%}  minuto mediano {st.median(o['min'] for o in orr):.0f}  recorrido 30 min med {st.median(o['mfe30'] for o in orr):.2f} ATR  ≥1 ATR {sum(o['mfe30']>=1 for o in orr)/len(orr):.0%}")
print("\nDías:", len({e['dia'] for e in ev}), "· tickers:", len(TKS), "· eventos:", len(ev))
