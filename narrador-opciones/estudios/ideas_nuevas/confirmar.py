"""2.ª prueba (exploratoria) de I5 y D1/D4: otros tickers, lado al azar, prima 0DTE por modelo, CALL dentro del dinero y peor caso."""
import random, json
import ideas as A
from collections import defaultdict
med = A.med
def i5(L, tk, umbral=.005, fin=385, azar=None, prima=None):
    o = []
    for i, D in enumerate(L):
        if D["n"] < 389 or not D["prev"] or i < 14: continue
        B = D["B"]; op = B[0][0]; g = op / D["prev"] - 1; s = A.sg(g); e = B[30][0]
        if abs(g) < umbral or A.sg(B[29][3] - op) != s or A.sg(e - op) != s: continue
        l = azar.choice((1, -1)) if azar else s; stop = op if l == s else 2 * e - op
        pb = A.sal(D, 30, l, stop=stop, fin=fin)
        if prima:
            v = prima.get(D["f"]);
            if not v: continue
            x = e * (1 + l * pb / 1e4); m1 = next((m for m in range(30, fin + 1) if (B[m][2] <= stop if l > 0 else B[m][1] >= stop)), fin)
            T = lambda m: max(390 - m, 1) / 390 / 252
            p0 = A.bs(e, e, T(30), v, l); p1 = A.bs(x, e, T(m1), v, l); pb = ((p1 - .01 - .0065) / (p0 + .01 + .0065) - 1) * 100
        o.append((D["f"], tk, l, pb))
    return o
X = A.dias(); base = [r for t in A.IDX for r in i5(X[t], t)]
print("I5 base"); A.examen("I5", base, 2, "pb")
r = random.Random(5); z = sorted(med([q[3] - 2 for t in A.IDX for q in i5(X[t], t, azar=r)]) for _ in range(400)); print("  lado al azar: media", round(med(z), 1), " p95", round(z[380], 1))
print("  por mes:", {m: (len(v), round(med(v), 1)) for m in sorted({q[0][:7] for q in base}) for v in [[q[3] - 2 for q in base if q[0][:7] == m]]})
for u in (.003, .004, .006, .008): L = [q for t in A.IDX for q in i5(X[t], t, u)]; print(f"  hueco>={u:.1%} n={len(L)} m={med([q[3]-2 for q in L]):+.1f}pb")
for fin in (120, 210, 330): L = [q for t in A.IDX for q in i5(X[t], t, fin=fin)]; print(f"  salida min {fin}: {med([q[3]-2 for q in L]):+.1f}pb")
J = lambda n: (lambda d: d.get("cierres", d))(json.load(open(A.DD + n + ".json")))
vix, vxn = J("IDX_VIX"), J("IDX_VXN"); print("  VIX hasta", max(vix))
IV = {"SPY": {f: v / 100 for f, v in vix.items()}, "QQQ": {f: v / 100 for f, v in vxn.items()}, "IWM": {f: v * 1.25 / 100 for f, v in vix.items()}}
print("I5 con CALL/PUT ATM del día (modelo), % de la prima"); A.examen("I5", [q for t in A.IDX for q in i5(X[t], t, prima=IV[t])], 0, "%")
A.IDX = ("TSLA", "NVDA", "AAPL", "AMZN", "GOOGL", "MSFT", "META", "AMD", "MRVL", "MSTR", "PLTR", "MU"); Y = A.dias()
for u in (.005, .01): print(f"I5 en 12 acciones (no vistas), hueco>={u:.1%}"); A.examen("I5", [q for t in A.IDX for q in i5(Y[t], t, u)], 5, "pb")
A.IDX = ("SPY", "QQQ", "IWM"); T, O, b = A.diario()
print("REBOTE"); 
for k in ("D1", "D4"):
    for d in ("2007", "2018", "2022"): L = [q for q in T[k] if q[0] >= d]; print(k, "desde", d); A.examen(k, L, 2, "pb")
    v = sorted(q[3] / 100 for q in T[k]); print("  peores %:", [round(x, 1) for x in v[:5]], " 5 % peor:", round(v[len(v) // 20], 2))
# CALL dentro del dinero (strike 5 % abajo, 45 días), costo 1 % de la prima
viejo = A.bs
def itm(S, K, Tt, v, s, r=.02): return viejo(S, K * .95, Tt + 15 / 365, v, s, r)
A.bs = itm; _, O, _ = A.diario()
for k in ("D1", "D4"):
    for d in ("2007", "2018", "2022"): print(k, "CALL 5 % dentro, 45 días, desde", d); A.examen(k, [q for q in O[k] if q[0] >= d], 1, "%")
