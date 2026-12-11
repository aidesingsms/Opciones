"""Qué hacer con la 2.ª mitad DESPUÉS de tocar la parcial (gatillos reales del Registro, precios de Vigía cada 15 s).
Todas: 50 % sale en la parcial; stop −1R antes de la parcial; objetivo final del plan. Cambia solo la 2.ª mitad:
  actual       stop en la entrada (lo que hace el motor hoy)
  mitad        el stop sube a la mitad entre la entrada y la parcial
  en_parcial   si vuelve a la parcial, sale (asegura la parcial completa)
  devuelve40   trailing: sale si devuelve el 40 % de lo máximo ganado
  cierre3m     sale con el primer cierre de vela de 3 min por debajo de la parcial (CALL) / encima (PUT)
  todo         sale 100 % en la parcial
Uso (dentro del lab): python tras_parcial.py
"""
import statistics as st, sys
sys.path.insert(0, "/app")
from lab import cargar, camino, r_de, vela_idx, COSTO_R

def sim(t, precios, v):
    cam = camino(t, precios)
    if len(cam) < 20 or not t.get("parcial"): return None
    rp, rf = r_de(t, float(t["parcial"])), (r_de(t, float(t["final"])) if t.get("final") else None)
    if not rp or rp <= 0: return None
    tocada, mx, kact, ult = False, 0.0, None, None
    for d, p in cam:
        r = r_de(t, p)
        if r is None: return None
        k = vela_idx(d)
        if tocada and v == "cierre3m" and kact is not None and k != kact and r_de(t, ult) < rp:
            return 0.5 * rp + 0.5 * r_de(t, ult)
        kact, ult = k, p
        if not tocada:
            if r <= -1: return -1.0
            if r >= rp:
                tocada, mx = True, r
                if v == "todo": return rp
            continue
        mx = max(mx, r)
        tope = {"actual": 0.0, "mitad": 0.5 * rp, "en_parcial": rp * 0.999, "devuelve40": 0.6 * mx, "cierre3m": 0.0}[v]
        if r <= tope: return 0.5 * rp + 0.5 * tope
        if rf and r >= rf: return 0.5 * rp + 0.5 * rf
    return (0.5 * rp + 0.5 * r_de(t, cam[-1][1])) if tocada else r_de(t, cam[-1][1])

trades, precios, _ = cargar()
V = ["actual", "mitad", "en_parcial", "devuelve40", "cierre3m", "todo"]
res = {v: {} for v in V}
for t in trades:
    for v in V:
        r = sim(t, precios, v)
        if r is not None: res[v][t["id"]] = max(-1.5, min(10.0, r)) - COSTO_R
ids = sorted(set.intersection(*(set(res[v]) for v in V)), key=lambda i: next(t["_dia"] for t in trades if t["id"] == i))
dia = {t["id"]: t["_dia"] for t in trades}; dias = sorted({dia[i] for i in ids}); mitad = dias[len(dias) // 2]; corte = dias[int(len(dias) * 0.7)]
tocan = [i for i in ids if res["todo"][i] > -1 - COSTO_R + 1e-9 and res["todo"][i] != res["actual"][i] or res["actual"][i] >= 0]
print(f"Gatillos con precios para simular: {len(ids)} · {len(dias)} días ({dias[0]} a {dias[-1]}) · costo {COSTO_R}R\n")
print(f"{'variante':<12} {'R medio':>8} {'1ª mitad':>9} {'2ª mitad':>9} {'días nuevos':>12}")
for v in V:
    m = lambda L: st.mean(res[v][i] for i in L) if L else float('nan')
    print(f"{v:<12} {m(ids):+8.3f} {m([i for i in ids if dia[i] < mitad]):+9.3f} {m([i for i in ids if dia[i] >= mitad]):+9.3f} {m([i for i in ids if dia[i] >= corte]):+12.3f}")

# solo los que tocaron la parcial (ahí es donde cambian las variantes)
toc = [i for i in ids if len({round(res[v][i], 6) for v in V}) > 1]
rpm = st.mean(r_de(t, float(t["parcial"])) for t in trades if t["id"] in set(toc))
print(f"\nSolo los que tocaron la parcial: {len(toc)} gatillos · la parcial queda en promedio a {rpm:.2f}R de la entrada")
for v in V:
    L = [res[v][i] for i in toc]
    print(f"  {v:<12} R medio {st.mean(L):+.3f} · total {sum(L):+6.1f}R")

# ---- con 1 contrato (no se puede partir): toda la posición sale junta
def sim1(t, precios, v):
    cam = camino(t, precios)
    if len(cam) < 20 or not t.get("parcial"): return None
    rp, rf = r_de(t, float(t["parcial"])), (r_de(t, float(t["final"])) if t.get("final") else None)
    if not rp or rp <= 0: return None
    tocada, mx = False, 0.0
    for d, p in cam:
        r = r_de(t, p)
        if r is None: return None
        if not tocada:
            if r <= -1: return -1.0
            if r >= rp:
                if v == "sale_en_parcial": return rp
                tocada, mx = True, r
            continue
        mx = max(mx, r)
        tope = {"aguanta_be": 0.0, "aguanta_dev40": 0.6 * mx, "aguanta_mitad": 0.5 * rp}[v]
        if r <= tope: return tope
        if rf and r >= rf: return rf
    return r_de(t, cam[-1][1])

V1 = ["sale_en_parcial", "aguanta_be", "aguanta_dev40", "aguanta_mitad"]
R1 = {v: {} for v in V1}
for t in trades:
    for v in V1:
        r = sim1(t, precios, v)
        if r is not None: R1[v][t["id"]] = max(-1.5, min(10.0, r)) - COSTO_R
ids1 = sorted(set.intersection(*(set(R1[v]) for v in V1)))
print(f"\n1 CONTRATO · {len(ids1)} gatillos (todos, no solo los que tocan la parcial)")
print(f"{'variante':<16} {'R medio':>8} {'1ª mitad':>9} {'2ª mitad':>9} {'días nuevos':>12} {'total':>7} {'% gana':>7}")
for v in V1:
    m = lambda L: st.mean(R1[v][i] for i in L) if L else float('nan')
    L = ids1
    print(f"{v:<16} {m(L):+8.3f} {m([i for i in L if dia[i] < mitad]):+9.3f} {m([i for i in L if dia[i] >= mitad]):+9.3f} "
          f"{m([i for i in L if dia[i] >= corte]):+12.3f} {sum(R1[v][i] for i in L):+7.1f} {sum(R1[v][i] > 0 for i in L) / len(L):7.0%}")

# ---- 1 contrato, regla mixta: si la parcial vale >= K R, sale todo ahí; si no, aguanta con stop en la entrada
print("\n1 CONTRATO · regla mixta (sale todo en la parcial solo si la parcial vale ≥ K R)")
rp_de = {t["id"]: r_de(t, float(t["parcial"])) for t in trades if t.get("parcial") and t.get("entrada") and t.get("stop")}
for K in (0.75, 1.0, 1.5, 2.0):
    mix = {i: (R1["sale_en_parcial"][i] if (rp_de.get(i) or 0) >= K else R1["aguanta_be"][i]) for i in ids1}
    n_k = sum(1 for i in ids1 if (rp_de.get(i) or 0) >= K)
    m = lambda L: st.mean(mix[i] for i in L) if L else float('nan')
    print(f"  K={K:<4} ({n_k:>3} gatillos con parcial ≥K) R medio {m(ids1):+.3f} · mitades {m([i for i in ids1 if dia[i] < mitad]):+.3f} / "
          f"{m([i for i in ids1 if dia[i] >= mitad]):+.3f} · días nuevos {m([i for i in ids1 if dia[i] >= corte]):+.3f} · total {sum(mix.values()):+.1f}")
big = [i for i in ids1 if (rp_de.get(i) or 0) >= 1.0]
print(f"  solo los {len(big)} con parcial ≥1R: sale en parcial {st.mean(R1['sale_en_parcial'][i] for i in big):+.3f} vs aguanta {st.mean(R1['aguanta_be'][i] for i in big):+.3f}")
