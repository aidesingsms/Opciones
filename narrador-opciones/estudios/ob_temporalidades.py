"""¿En qué temporalidad reaccionan más los Order Blocks del indicador "Aidesing Probabilistic Order Blocks Pro"?
Réplica en Python de su lógica (BOS externo cruce del máx/mín de 5 velas o interno 3 velas + desplazamiento ≥0.6 ATR,
vela origen en 2×swing, score, duplicados ≥75%, máx 12 por tipo, invalidación por cierre, primer retesteo = TOMADO)
en 3m, 5m, 15m y 1h. Para cada primer retesteo se mide con velas de 1 min qué hizo el precio desde el borde del bloque.
Datos (solo lectura): /tmp/tvtest/bt/<TK>.json (1 min, 19 días) y <TK>_15.json (15 min, 40 días, para armar 15m y 1h).
"""
import json, math, statistics as st, datetime as D, random
from collections import defaultdict
from zoneinfo import ZoneInfo
ET = ZoneInfo("America/New_York")
BT = "/tmp/tvtest/bt/"
TKS = ["SPY","QQQ","IWM","TSLA","NVDA","AAPL","AMZN","GOOGL","MSFT","META","AMD","MRVL","MSTR","PLTR","MU"]
SWING, INTERNAL, MINSCORE, MAXB, ORIGIN = 5, 3, 60.0, 12, 10
DPCT = 0.0025          # prueba simétrica: ±0.25 % desde el borde del bloque
VENT = 60              # minutos para medir la reacción

def velas(path, n_min):
    out = {}
    for t, o, h, l, c, v in json.load(open(path)):
        d = D.datetime.fromtimestamp(t, ET); m = d.hour * 60 + d.minute
        if not 570 <= m < 960: continue
        k = (d.date(), 570 + (m - 570) // n_min * n_min)
        if k in out: a = out[k]; out[k] = [a[0], max(a[1], h), min(a[2], l), c, a[4] + v]
        else: out[k] = [o, h, l, c, v]
    return [(k, *out[k]) for k in sorted(out)]

def ema(x, n):
    k = 2 / (n + 1); e = None; r = []
    for v in x: e = v if e is None else v * k + e * (1 - k); r.append(e)
    return r

def rma(x, n):
    r = []; a = None
    for i, v in enumerate(x):
        if i < n - 1: r.append(None); continue
        a = sum(x[:n]) / n if i == n - 1 else (a * (n - 1) + v) / n; r.append(a)
    return r

def order_blocks(B):
    """B: lista (k, o, h, l, c, v). Devuelve los primeros retesteos: (índice de la vela, alcista?, top, bottom, score, externo?)"""
    o = [b[1] for b in B]; h = [b[2] for b in B]; l = [b[3] for b in B]; c = [b[4] for b in B]; v = [b[5] for b in B]
    tr = [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, len(B))]
    atr = rma(tr, 14); e20 = ema(c, 20); e50 = ema(c, 50)
    up = [0] + [max(0, c[i] - c[i - 1]) for i in range(1, len(c))]; dn = [0] + [max(0, c[i - 1] - c[i]) for i in range(1, len(c))]
    ru, rd = rma(up, 14), rma(dn, 14)
    rsi = [None if a is None or b is None else (100 if b == 0 else 100 - 100 / (1 + a / b)) for a, b in zip(ru, rd)]
    hh = lambda i, n: max(h[i - n + 1: i + 1]); ll = lambda i, n: min(l[i - n + 1: i + 1])
    act = {True: [], False: []}; toques = []
    for i in range(60, len(B)):
        if atr[i] is None or rsi[i] is None: continue
        disp = abs(c[i] - o[i]) / atr[i] if atr[i] else 0
        vavg = sum(v[i - 19: i + 1]) / 20; rv = v[i] / vavg if vavg else 0
        ext_up = c[i] > hh(i - 1, SWING) and c[i - 1] <= hh(i - 2, SWING)
        ext_dn = c[i] < ll(i - 1, SWING) and c[i - 1] >= ll(i - 2, SWING)
        ih, il = max(h[i - INTERNAL: i]), min(l[i - INTERNAL: i])
        int_up = c[i] > ih and c[i - 1] <= ih and disp >= 0.6
        int_dn = c[i] < il and c[i - 1] >= il and disp >= 0.6
        for bull, bos, ext in ((True, ext_up or int_up, ext_up), (False, ext_dn or int_dn, ext_dn)):
            if not bos: continue
            org = 1
            for j in range(1, ORIGIN + 1):
                if bull and c[i - j] < o[i - j] and l[i - j] < l[i - org]: org = j
                if not bull and c[i - j] > o[i - j] and h[i - j] > h[i - org]: org = j
            if bull and not c[i - org] < o[i - org]: continue
            if not bull and not c[i - org] > o[i - org]: continue
            top, bot = h[i - org], l[i - org]
            trend_b = c[i] > e20[i] > e50[i]; trend_s = c[i] < e20[i] < e50[i]
            sc = 48 + (13 if rv >= 1.25 else 6 if rv >= 1 else -4)
            sc += (13 if trend_b else -10 if trend_s else 0) if bull else (13 if trend_s else -10 if trend_b else 0)
            sc += (6 if rsi[i] >= 52 else -5 if rsi[i] < 45 else 0) if bull else (6 if rsi[i] <= 48 else -5 if rsi[i] > 55 else 0)
            sc += 10 if disp >= 1 else 5 if disp >= 0.6 else 0
            sc += 8 if (bull and l[i] > h[i - 2]) or (not bull and h[i] < l[i - 2]) else 0
            sc = max(1, min(99, sc))
            if not (ext or sc >= MINSCORE): continue
            hgt = max(top - bot, 1e-9)
            if any(max(0, min(top, a["top"]) - max(bot, a["bot"])) / max(hgt, a["top"] - a["bot"]) >= 0.75 for a in act[bull]): continue
            act[bull].append({"top": top, "bot": bot, "sc": sc, "ext": ext, "birth": i, "taken": False})
            if len(act[bull]) > MAXB: act[bull].pop(0)
        for bull in (True, False):
            keep = []
            for a in act[bull]:
                inval = c[i] < a["bot"] if bull else c[i] > a["top"]
                if i > a["birth"] and not a["taken"] and not inval and l[i] <= a["top"] and h[i] >= a["bot"]:
                    a["taken"] = True; toques.append((i, bull, a["top"], a["bot"], a["sc"], a["ext"]))
                if not inval: keep.append(a)
            act[bull] = keep
    return toques

def operacion_r(m1, dia, ini, bull, top, bot, k, vent=120):
    """Operación típica de order block: entra en el borde cercano, stop si una vela de 1 min cierra más allá del borde
    lejano, objetivo k R (R = alto del bloque). Resultado en R; si no llega a nada en 'vent' min, se cierra al precio."""
    ent = top if bull else bot; R = max(top - bot, ent * 0.0005); obj = ent + k * R if bull else ent - k * R; ult = ent
    for m in range(ini, min(960, ini + vent)):
        r = m1.get((dia, m))
        if not r: continue
        if (r[1] >= obj) if bull else (r[2] <= obj): return k
        if (r[3] < bot) if bull else (r[3] > top): return ((r[3] - ent) if bull else (ent - r[3])) / R
        ult = r[3]
    return ((ult - ent) if bull else (ent - ult)) / R

def reaccion(m1, dia, m_ini, m_fin, bull, top, bot):
    """Con velas de 1 min: desde el primer minuto de la vela del retesteo que toca el borde, ¿qué pasó en los 60 min siguientes?"""
    borde = top if bull else bot; d = borde * DPCT; ini = None
    for m in range(m_ini, m_fin):
        r = m1.get((dia, m))
        if r and ((r[2] <= top) if bull else (r[1] >= bot)): ini = m; break
    if ini is None: return None
    mfe = mae = 0.0; gano = None; roto = False
    for m in range(ini, min(960, ini + VENT)):
        r = m1.get((dia, m))
        if not r: continue
        fav = (r[1] - borde) if bull else (borde - r[2]); adv = (borde - r[2]) if bull else (r[1] - borde)
        mfe = max(mfe, fav); mae = max(mae, adv)
        if gano is None:
            if adv >= d: gano = False
            elif fav >= d: gano = True
        if (r[3] < bot) if bull else (r[3] > top): roto = True
    return {"gano": gano, "mfe": mfe / borde * 100, "mae": mae / borde * 100, "roto": roto, "alt": (top - bot) / borde * 100,
            "r1": operacion_r(m1, dia, ini, bull, top, bot, 1), "r2": operacion_r(m1, dia, ini, bull, top, bot, 2)}

res = defaultdict(list); base = []
for tk in TKS:
    b1 = velas(BT + tk + ".json", 1); m1 = {b[0]: b[1:] for b in b1}; dias1 = {b[0][0] for b in b1}
    series = {3: velas(BT + tk + ".json", 3), 5: velas(BT + tk + ".json", 5), 15: velas(BT + tk + "_15.json", 15), 60: velas(BT + tk + "_15.json", 60)}
    for tf, B in series.items():
        for i, bull, top, bot, sc, ext in order_blocks(B):
            (dia, m0) = B[i][0]
            if dia not in dias1: continue
            r = reaccion(m1, dia, m0, min(960, m0 + tf), bull, top, bot)
            if r: res[tf].append(dict(r, bull=bull, sc=sc, ext=ext, tk=tk, dia=str(dia)))
    # referencia: minutos al azar, misma prueba ±0.25 % (sin bloque)
    rnd = random.Random(7); ks = [k for k in m1 if 600 <= k[1] < 900]
    for k in rnd.sample(ks, min(300, len(ks))):
        p = m1[k][3]; d = p * DPCT; up = rnd.random() < 0.5; g = None
        for m in range(k[1] + 1, min(960, k[1] + VENT)):
            r = m1.get((k[0], m))
            if not r: continue
            fav = (r[1] - p) if up else (p - r[2]); adv = (p - r[2]) if up else (r[1] - p)
            if adv >= d: g = False; break
            if fav >= d: g = True; break
        if g is not None: base.append(g)

def linea(nom, L):
    L2 = [e for e in L if e["gano"] is not None]
    if not L2: return f"  {nom:<26} n=   0"
    n = len(L2); g = sum(e["gano"] for e in L2)
    return (f"  {nom:<26} n={n:>4}  reacciona +0.25% antes de −0.25%: {g/n:4.0%}  · aguanta 60 min sin cerrar del otro lado: "
            f"{sum(not e['roto'] for e in L)/len(L):4.0%}  · recorrido med 60 min {st.median(e['mfe'] for e in L):.2f}%  · alto del bloque med {st.median(e['alt'] for e in L):.2f}%")

print(f"Primeros retesteos (TOMADO) medidos con velas de 1 min · {len({e['dia'] for L in res.values() for e in L})} días · 15 tickers\n")
print(f"  Referencia (minuto al azar, misma prueba ±0.25%): {sum(base)/len(base):.0%} de {len(base)}\n")
for tf in (3, 5, 15, 60):
    L = res[tf]; print(f"=== Order Blocks de {tf if tf < 60 else '1h'}{'m' if tf < 60 else ''} ===")
    print(linea("todos", L)); print(linea("alcistas (CALL)", [e for e in L if e["bull"]])); print(linea("bajistas (PUT)", [e for e in L if not e["bull"]]))
    print(linea("score ≥ 70", [e for e in L if e["sc"] >= 70])); print(linea("score < 70", [e for e in L if e["sc"] < 70]))
    print(linea("BOS externo", [e for e in L if e["ext"]])); print(linea("BOS interno", [e for e in L if not e["ext"]]))
    dias = sorted({e["dia"] for e in L}); mitad = dias[len(dias) // 2] if dias else ""
    print(linea("1ª mitad de los días", [e for e in L if e["dia"] < mitad])); print(linea("2ª mitad de los días", [e for e in L if e["dia"] >= mitad])); print()

print("=== Operación típica de order block (entra en el borde, stop al cerrar del otro lado, ventana 120 min) ===")
print("  temporalidad      n    objetivo 1R: gana  R medio   |  objetivo 2R: gana  R medio")
for tf in (3, 5, 15, 60):
    for nom, L in (("todos", res[tf]), ("score ≥ 70", [e for e in res[tf] if e["sc"] >= 70])):
        n = len(L)
        if not n: continue
        g1 = sum(1 for e in L if e["r1"] >= 1) / n; g2 = sum(1 for e in L if e["r2"] >= 2) / n
        print(f"  {(str(tf) + 'm') if tf < 60 else '1h':<4} {nom:<11} {n:>5}        {g1:4.0%}   {st.mean(e['r1'] for e in L):+.3f}   |        {g2:4.0%}   {st.mean(e['r2'] for e in L):+.3f}")
