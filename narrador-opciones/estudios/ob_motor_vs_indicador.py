"""Compara los order blocks del MOTOR de Gatillos (vela contraria seguida en ≤3 velas de 3 min por un cierre ≥1.5 ATR más allá,
ancho ≥0.08 %, sin cierre del otro lado) contra los del indicador Aidesing OB Pro en 3m, con la misma prueba en R."""
import statistics as st
import ob_temporalidades as E   # reutiliza velas, order_blocks del indicador y operacion_r / reaccion (corre su estudio al importar)

def motor_obs(B):
    """Primeros retesteos de los OB del motor en velas de 3 min (ATR = rango medio de las 14 velas anteriores)."""
    o = [b[1] for b in B]; h = [b[2] for b in B]; l = [b[3] for b in B]; c = [b[4] for b in B]; act = []; toques = []
    for i in range(20, len(B)):
        A = sum(h[j] - l[j] for j in range(i - 14, i)) / 14
        # nace en i-3 si en las 3 velas siguientes hubo desplazamiento ≥1.5 ATR (se conoce al cierre de i)
        k = i - 3
        if (h[k] - l[k]) / c[k] >= 0.0008:
            if c[k] < o[k] and any(c[n] >= h[k] + 1.5 * A for n in range(k + 1, i + 1)): act.append({"bull": True, "top": h[k], "bot": l[k], "birth": i, "t": False})
            if c[k] > o[k] and any(c[n] <= l[k] - 1.5 * A for n in range(k + 1, i + 1)): act.append({"bull": False, "top": h[k], "bot": l[k], "birth": i, "t": False})
        keep = []
        for a in act:
            inv = c[i] < a["bot"] if a["bull"] else c[i] > a["top"]
            if i > a["birth"] and not a["t"] and not inv and l[i] <= a["top"] and h[i] >= a["bot"]:
                a["t"] = True; toques.append((i, a["bull"], a["top"], a["bot"]))
            if not inv: keep.append(a)
        act = keep[-24:]
    return toques

res = {"motor": [], "indicador": []}
for tk in E.TKS:
    b1 = E.velas(E.BT + tk + ".json", 1); m1 = {b[0]: b[1:] for b in b1}; B = E.velas(E.BT + tk + ".json", 3)
    for nom, toq in (("motor", motor_obs(B)), ("indicador", [(i, bu, t, b) for i, bu, t, b, sc, ex in E.order_blocks(B) if sc >= 70])):
        vistos = set()
        for i, bull, top, bot in toq:
            if (i, bull, round(top, 2)) in vistos: continue
            vistos.add((i, bull, round(top, 2))); dia, m0 = B[i][0]
            r = E.reaccion(m1, dia, m0, min(960, m0 + 3), bull, top, bot)
            if r: res[nom].append(dict(r, bull=bull))
print("\n=== MOTOR de Gatillos vs indicador (score ≥ 70), order blocks de 3 min, misma prueba ===")
print("  origen       retesteos  alto med   llega 1R  R medio 1R | llega 2R  R medio 2R | +0.25% antes de −0.25%")
for nom, L in res.items():
    n = len(L); a = [e for e in L if e["gano"] is not None]
    print(f"  {nom:<12} {n:>8}   {st.median(e['alt'] for e in L):.2f}%     {sum(e['r1'] >= 1 for e in L)/n:4.0%}    {st.mean(e['r1'] for e in L):+.3f}  |  {sum(e['r2'] >= 2 for e in L)/n:4.0%}    {st.mean(e['r2'] for e in L):+.3f}  |  {sum(e['gano'] for e in a)/len(a):4.0%}")
