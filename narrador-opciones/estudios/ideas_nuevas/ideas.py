"""Ideas nuevas para SPY/QQQ/IWM (28-dic-2026). Reglas escritas ANTES de ver resultados; no se ajustan. Solo lectura.
Intradía: 1 min Webull jul-dic 2026, señal al cierre de la vela y entrada en la apertura de la siguiente; stop primero si hay duda.
 I1 zona de ruido (Zarattini 2024, SSRN 4824172): cada media hora, fuera de la banda (movimiento medio de 14 días a esa hora) -> entra; sale si vuelve a max(banda, VWAP) o 15:59
 I2 1.ª media hora -> última media hora (Gao 2018): signo(10:00 vs cierre previo), 15:30->15:59
 I3 día -> última media hora (Baltussen 2021): signo(15:30 vs cierre previo), 15:30->15:59
 I4 cierre de hueco: hueco 0.2-1.0 %, 9:35 hacia el cierre previo; objetivo = cierre previo, stop = misma distancia, sale 12:00
 I5 hueco que sigue: hueco >=0.5 % y a las 10:00 el precio va más allá de la apertura; stop = apertura, sale 15:55
 I6 los 3 índices rompen su rango de 30 min al mismo lado (cierre de 5 min, 10:00-12:00); stop = mitad del rango, sale 15:55
 I7 primer regreso al VWAP en día de tendencia (>=10:30, 80 % de cierres a un lado, hasta 14:30); stop 0.25 del rango medio diario, objetivo 2R, sale 15:55
Diario: cierres 2007-2026, entra al cierre de la señal.
 D1 RSI(2)<10 sobre SMA200 -> CALL, sale cierre>SMA5 o 10 días · D2 RSI(2)>90 bajo SMA200 -> PUT, sale cierre<SMA5 o 10 días
 D3 cambio de mes (penúltimo día -> 3.er día) CALL · D4 3 días bajando sobre SMA200 -> CALL, sale 1.er día arriba o 5 días
 D5 VIX >=15 % sobre su SMA10 y precio sobre SMA200 -> CALL, 5 días
"""
import gzip, json, math, random
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo
ET, IDX = ZoneInfo("America/New_York"), ("SPY", "QQQ", "IWM")
COSTO = 2.0      # puntos básicos del subyacente ida y vuelta (spread + comisión de una opción ATM ~ delta .5)
DD = "/opt/opciones/narrador-opciones/estudios/rueda/datos/v2_"
med = lambda x: sum(x) / len(x) if x else float("nan")

def dias():
    crudo = json.load(gzip.open("/root/analisis_radar/webull_6m.json.gz")); X = {}
    for tk in IDX:
        d = defaultdict(dict)
        for t, o, h, l, c, v in crudo[tk]:
            z = datetime.fromtimestamp(t, ET); m = z.hour * 60 + z.minute - 570
            if 0 <= m < 390: d[z.date().isoformat()][m] = (o, h, l, c, v)
        L, prev, pf = [], None, None
        for f in sorted(d):
            b = d[f]; n = max(b) + 1; B, u = [], None
            for m in range(n):
                if m in b: u = b[m]; B.append(u)
                elif u: B.append((u[3],) * 4 + (0,))
            pv = vv = 0; W = []
            for o, h, l, c, v in B:
                pv += (h + l + c) / 3 * v; vv += v; W.append(pv / vv if vv else c)
            L.append(dict(f=f, B=B, W=W, prev=prev, n=len(B), rng=max(x[1] for x in B) - min(x[2] for x in B)))
            prev = B[-1][3]
        X[tk] = L
    return X

def sal(D, m0, s, stop=None, obj=None, fin=385, ent=None):
    B = D["B"]; e = ent or B[m0][0]
    for m in range(m0, fin + 1):
        o, h, l, c, _ = B[m]
        if stop is not None and (l <= stop if s > 0 else h >= stop):
            x = stop if ent and m == m0 else (min(o, stop) if s > 0 else max(o, stop)); break
        if obj is not None and (h >= obj if s > 0 else l <= obj): x = obj; break
        x = c
    return s * (x / e - 1) * 1e4
sg = lambda x: (x > 0) - (x < 0)

def intradia(X):
    T = defaultdict(list)            # (dia, tk, lado, pb)
    for tk in IDX:
        L = X[tk]
        for i, D in enumerate(L):
            if D["n"] < 389 or not D["prev"] or i < 14: continue
            B, W, p, f = D["B"], D["W"], D["prev"], D["f"]; op = B[0][0]; ult = D["n"] - 1
            ant = [q for q in L[i - 14:i] if q["n"] >= 389]; pos = None
            for m in range(29, 390, 30):
                m = min(m, ult); c = B[m][3]; sd = med([abs(q["B"][min(m, q["n"] - 1)][3] / q["B"][0][0] - 1) for q in ant])
                up, dn = max(op, p) * (1 + sd), min(op, p) * (1 - sd)
                if pos and (m >= 388 or (c < max(up, W[m]) if pos[0] > 0 else c > min(dn, W[m]))):
                    x = c if m >= 388 else B[m + 1][0]; T["I1"].append((f, tk, pos[0], pos[0] * (x / pos[1] - 1) * 1e4)); pos = None
                if not pos and m < 388 and (c > up or c < dn): pos = (1 if c > up else -1, B[m + 1][0])
            for k, m in (("I2", 29), ("I3", 359)):
                s = sg(B[m][3] / p - 1)
                if s: T[k].append((f, tk, s, sal(D, 360, s, fin=ult)))
            g = op / p - 1; e = B[5][0]
            if .002 <= abs(g) <= .01 and sg(p - e) == -sg(g):
                T["I4"].append((f, tk, -sg(g), sal(D, 5, -sg(g), stop=2 * e - p, obj=p, fin=150)))
            if abs(g) >= .005 and sg(B[29][3] - op) == sg(g) and sg(B[30][0] - op) == sg(g):
                T["I5"].append((f, tk, sg(g), sal(D, 30, sg(g), stop=op)))
            r = med([q["rng"] for q in ant]) * .25
            for m in range(60, 300):
                lado = med([sg(B[j][3] - W[j]) for j in range(m)])
                s = sg(lado)
                if abs(lado) >= .6 and sg(B[m - 1][3] - W[m - 1]) == s and sg(B[m - 1][3] - op) == s and (B[m][2] <= W[m - 1] if s > 0 else B[m][1] >= W[m - 1]):
                    e = min(B[m][0], W[m - 1]) if s > 0 else max(B[m][0], W[m - 1])
                    # la vela de entrada solo puede contar para el stop
                    if (B[m][2] <= e - r if s > 0 else B[m][1] >= e + r): pb = -r / e * 1e4
                    else: pb = sal(D, m + 1, s, stop=e - s * r, obj=e + 2 * s * r, ent=e)
                    T["I7"].append((f, tk, s, pb)); break
    M = {tk: {D["f"]: D for D in X[tk]} for tk in IDX}
    for f in sorted(set.intersection(*(set(M[t]) for t in IDX)))[14:]:
        D = {t: M[t][f] for t in IDX}
        if min(d["n"] for d in D.values()) < 389: continue
        R = {t: (max(b[1] for b in D[t]["B"][:30]), min(b[2] for b in D[t]["B"][:30])) for t in IDX}
        for m in range(34, 150, 5):
            for s in (1, -1):
                if all((D[t]["B"][m][3] > R[t][0]) if s > 0 else (D[t]["B"][m][3] < R[t][1]) for t in IDX):
                    for t in IDX: T["I6"].append((f, t, s, sal(D[t], m + 1, s, stop=sum(R[t]) / 2)))
                    break
            else: continue
            break
    return T

def boot(L, n=3000):
    d = defaultdict(list); rnd = random.Random(7)
    for r in L: d[r[0]].append(r[3])
    V = [(sum(v), len(v)) for v in d.values()]; o = []
    for _ in range(n):
        z = rnd.choices(V, k=len(V)); o.append(sum(a for a, _ in z) / sum(b for _, b in z))
    o.sort(); return o[n // 20], o[-n // 20], len(V)

def examen(k, L, costo, uni):
    L = sorted((a, b, s, x - costo) for a, b, s, x in L); D = sorted({r[0] for r in L}); P = lambda a, b: med([r[3] for r in L if a <= r[0] < b])
    h, q = D[len(D) // 2], D[int(len(D) * .7)]; t = defaultdict(float)
    for r in L: t[r[0]] += r[3]
    top = sorted(t, key=lambda z: -t[z])[:3]; lo, hi, nd = boot(L)
    v = dict(n=len(L), dias=nd, gana=med([r[3] > 0 for r in L]), m=med([r[3] for r in L]), lo=lo, hi=hi, m1=P("", h), m2=P(h, "9"), nuevos=P(q, "9"), sin3=med([r[3] for r in L if r[0] not in top]))
    ok = v["n"] >= 30 and min(v[z] for z in ("m", "m1", "m2", "nuevos", "sin3")) > 0
    tk = " ".join(f"{z}:{med([r[3] for r in L if r[1] == z]):+.1f}" for z in IDX); c = med([r[3] for r in L if r[2] > 0]); pu = med([r[3] for r in L if r[2] < 0])
    print(f"{k:4} n={v['n']:4} d={nd:4} gana={v['gana']:.0%} m={v['m']:+7.2f}{uni} IC90[{lo:+.2f},{hi:+.2f}] mit {v['m1']:+.2f}/{v['m2']:+.2f} nuevos {v['nuevos']:+.2f} sin3 {v['sin3']:+.2f} | {tk} | CALL {c:+.1f} PUT {pu:+.1f} | {'PASA' if ok else 'NO'}")

N = lambda x: .5 * (1 + math.erf(x / 2 ** .5))
def bs(S, K, T, v, s, r=.02):
    if T <= 0: return max(0, s * (S - K))
    a = (math.log(S / K) + (r + v * v / 2) * T) / (v * T ** .5); b = a - v * T ** .5
    return s * (S * N(s * a) - K * math.exp(-r * T) * N(s * b))

def diario():
    J = lambda n: json.load(open(DD + n + ".json")); vix = J("IDX_VIX"); vix = vix.get("cierres", vix); vxn = J("IDX_VXN"); vxn = vxn.get("cierres", vxn)
    T, O, base = defaultdict(list), defaultdict(list), defaultdict(list)
    for tk in IDX:
        c = J(tk)["cierres"]; F = [f for f in sorted(c) if f in vix]; C = [c[f] for f in F]; V = [vix[f] for f in F]
        iv = [(vxn.get(f, vix[f] * 1.2) if tk == "QQQ" else vix[f] * (1.25 if tk == "IWM" else 1)) / 100 for f in F]
        ma = lambda A, i, n: sum(A[i - n + 1:i + 1]) / n
        up = dn = 0; rsi = [50]
        for i in range(1, len(C)):
            x = C[i] - C[i - 1]; up = (up + max(x, 0)) / 2; dn = (dn + max(-x, 0)) / 2; rsi.append(100 * up / (up + dn) if up + dn else 50)
        for k in ("D1", "D2", "D3", "D4", "D5"):
            i = 200
            while i < len(C) - 11:
                s, j, a = 0, None, C[i] > ma(C, i, 200)
                if k == "D1" and rsi[i] < 10 and a: s = 1; j = next((q for q in range(i + 1, i + 11) if C[q] > ma(C, q, 5)), i + 10)
                if k == "D2" and rsi[i] > 90 and not a: s = -1; j = next((q for q in range(i + 1, i + 11) if C[q] < ma(C, q, 5)), i + 10)
                if k == "D3" and F[i + 1][:7] == F[i][:7] != F[i + 2][:7]: s, j = 1, i + 4
                if k == "D4" and a and C[i] < C[i - 1] < C[i - 2] < C[i - 3]: s = 1; j = next((q for q in range(i + 1, i + 6) if C[q] > C[q - 1]), i + 5)
                if k == "D5" and a and V[i] >= 1.15 * ma(V, i, 10): s, j = 1, i + 5
                if not s: i += 1; continue
                T[k].append((F[i], tk, s, s * (C[j] / C[i] - 1) * 1e4))
                base[k].append((j - i, s * med([(C[z + j - i] / C[z] - 1) * 1e4 for z in range(200, len(C) - 11, 7)])))
                d = (datetime.fromisoformat(F[j]) - datetime.fromisoformat(F[i])).days
                p0 = bs(C[i], C[i], 30 / 365, iv[i], s); p1 = bs(C[j], C[i], (30 - d) / 365, iv[j], s)
                O[k].append((F[i], tk, s, (p1 / p0 - 1) * 100)); i = j
    return T, O, base

if __name__ == "__main__":
    X = dias(); print({t: (len(X[t]), sum(d["n"] < 389 for d in X[t]), X[t][0]["f"], X[t][-1]["f"]) for t in IDX})
    T = intradia(X); print(f"INTRADÍA · puntos básicos del índice por operación, costo {COSTO}")
    for k in sorted(T): examen(k, T[k], COSTO, "pb")
    rnd = random.Random(3); print("azar (misma ventana, lado al azar):", {k: round(med([rnd.choice((1, -1)) * r[3] - COSTO for r in T[k]]), 2) for k in ("I2", "I3")})
    A, O, b = diario(); print("DIARIO · índice, pb por operación, costo 2")
    for k in sorted(A): examen(k, A[k], 2, "pb"); print("      días en operación", round(med([z[0] for z in b[k]]), 1), "· mantener al azar esos días", round(med([z[1] for z in b[k]]), 1), "pb")
    print("DIARIO · opción ATM 30 días, % de la prima, IV=VIX/VXN, costo 2 %")
    for k in sorted(O): examen(k, O[k], 2, "%")
    print("  desde 2018:"); [examen(k, [r for r in O[k] if r[0] >= "2018"], 2, "%") for k in sorted(O)]
