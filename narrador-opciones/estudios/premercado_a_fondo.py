"""Estudio (solo lectura): ruptura del premercado (pm-gatillo v1) a fondo — tickers, hora, salida, R y US$.
Señal: velas de 5 min (banco). Resultado: velas de 1 min desde la entrada (stop antes que objetivo si tocan en la misma vela).
Tickers y stops se eligieron con datos hasta el 9-dic-2026: ANTES = dentro de muestra; DESDE el 10-dic = fuera de muestra.
Control: los 9 tickers no elegidos (stop al otro lado del rango). US$: Black-Scholes 0DTE con IV/spread del Registro; se contrasta con el simulador.
Uso: python3 premercado_a_fondo.py"""
import contextlib, io, os, sqlite3, statistics as st, sys, datetime as D
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
with contextlib.redirect_stdout(io.StringIO()):
    import backtest_0dte as M0
from revision_ab_parcial import ic_dias, SIM
B = M0.banco
NUEVO, FIN = "2026-12-10", 630
REC = B.RECETAS["premercado_motor"]; ELEGIDOS = REC["tks"]
SALIDAS = {"1R": (1, None), "2R": (2, None), "motor (1R→entrada→2R)": (2, 1), "10:30 o stop": (99, None)}


def salida(M, m0, up, ent, stop, k, be):
    """(precio, minuto). be: al tocar be·R el stop pasa a la entrada desde la vela siguiente."""
    R = abs(ent - stop); s = 1 if up else -1; obj, prot, ult, mu = ent + s * k * R, stop, ent, m0
    for m in range(m0, FIN):
        b = M.get(m)
        if not b: continue
        if (b[2] <= prot) if up else (b[1] >= prot): return prot, m
        if (b[1] >= obj) if up else (b[2] <= obj): return obj, m
        if be and ((b[1] >= ent + be * R) if up else (b[2] <= ent - be * R)): prot = ent
        ult, mu = b[3], m
    return ult, mu


def dolares(tk, dia, up, ent, m0, px, m1):
    iv, sp = M0.IVMED.get(tk), (M0.SPMED.get(tk) or 2.0) / 100
    if not iv: return None
    T = lambda m: (960 - m) / (365 * 1440)
    paga = M0.bs(ent, ent, T(m0), iv, up) * (1 + sp / 2)
    return (M0.bs(px, ent, T(m1), iv, up) * (1 - sp / 2) - paga) * 100


def operaciones():
    L = []
    for tk in B.TKS:
        rec = dict(REC, stop="rango"); uno = B.dias(tk, 1)
        for dia, M5 in B.dias(tk, 5).items():
            M1 = uno.get(dia, {})
            if sum(570 <= m < FIN for m in M1) < 50: continue
            for m0, up, ent, stop in B.senales_ruptura_premercado(M5, rec, tk):
                R = abs(ent - stop)
                if R <= ent * 0.0003: continue
                o = {"dia": str(dia), "tk": tk, "m0": m0, "up": up, "eleg": tk in ELEGIDOS, "nuevo": str(dia) >= NUEVO, "rpct": 100 * R / ent}
                for n, (k, be) in SALIDAS.items():
                    px, m1 = salida(M1, m0, up, ent, stop, k, be)
                    o[n] = (px - ent) * (1 if up else -1) / R - B.COSTO_R; o["$" + n] = dolares(tk, dia, up, ent, m0, px, m1)
                    o["pct" + n] = (px / ent - 1) * 100 * (1 if up else -1)
                L.append(o)
    return L


def fila(n, X, k="1R"):
    if len(X) < 5: print(f"  {n:<34} n={len(X):>3} · muy pocos"); return
    a, b = ic_dias(X, k); us = [o["$" + k] for o in X if o["$" + k] is not None]
    print(f"  {n:<34} n={len(X):>3} en {len({o['dia'] for o in X}):>2} días · gana {sum(o[k] > 0 for o in X) / len(X):>4.0%} · R {st.mean(o[k] for o in X):+.3f} IC95 [{a:+.2f},{b:+.2f}]"
          f" · acción {st.mean(o['pct' + k] for o in X):+.3f}% · modelo {st.mean(us):+6.1f} US$")


if __name__ == "__main__":
    L = operaciones(); E = [o for o in L if o["eleg"]]; V, N = [o for o in E if not o["nuevo"]], [o for o in E if o["nuevo"]]
    print(f"{len(L)} rupturas · {L[0]['dia']} a {max(o['dia'] for o in L)} · costo {B.COSTO_R}R\n== 1) ¿Aguanta fuera de muestra? (salida 1R)")
    fila("7 elegidos, ANTES del 10-dic", V); fila("7 elegidos, DESDE el 10-dic", N)
    fila("9 no elegidos, ANTES", [o for o in L if not o["eleg"] and not o["nuevo"]]); fila("9 no elegidos, DESDE", [o for o in L if not o["eleg"] and o["nuevo"]])
    fila("los 16, todo el período", L)
    ds = sorted({o["dia"] for o in L}); mit = ds[len(ds) // 2]
    buenos = [tk for tk in B.TKS if len(X := [o["1R"] for o in L if o["tk"] == tk and o["dia"] < mit]) >= 5 and st.mean(X) > 0]
    print(f"  Elegir tickers con la 1.ª mitad ({', '.join(buenos)}) y medir en la 2.ª:"); fila("   elegidos así", [o for o in L if o["tk"] in buenos and o["dia"] >= mit]); fila("   el resto", [o for o in L if o["tk"] not in buenos and o["dia"] >= mit])
    print("\n== 2) Salidas")
    for n in SALIDAS: fila(f"{n} · ANTES", V, n); fila(f"{n} · DESDE", N, n); fila(f"{n} · no elegidos, todo", [o for o in L if not o["eleg"]], n)
    print("\n== 3) Hora de entrada y dirección (7 elegidos, 1R)")
    for m in (575, 580, 585): fila(f"entra 9:{m - 540} · ANTES", [o for o in V if o["m0"] == m]); fila(f"entra 9:{m - 540} · DESDE", [o for o in N if o["m0"] == m])
    for u, n in ((True, "CALL"), (False, "PUT")): fila(f"{n} · ANTES", [o for o in V if o["up"] == u]); fila(f"{n} · DESDE", [o for o in N if o["up"] == u])
    print("\n== 4) Por ticker (1R)")
    for tk in B.TKS:
        a, b = [[o for o in L if o["tk"] == tk and o["nuevo"] == q] for q in (False, True)]
        f = lambda X: f"n={len(X):>2} R {st.mean(o['1R'] for o in X):+.2f} modelo {st.mean(o['$1R'] or 0 for o in X):+6.1f} US$" if X else "sin casos"
        print(f"  {tk:<6}{'*' if tk in ELEGIDOS else ' '} stop medio {st.mean(o['rpct'] for o in a + b):.2f}% · ANTES {f(a)} · DESDE {f(b)}")
    print("\n== 5) Tamaño del stop (los 16, 1R)")
    for a, b in ((0, .15), (.15, .3), (.3, .6), (.6, 1.2), (1.2, 99)): fila(f"stop {a}–{b}%", [o for o in L if a <= o["rpct"] < b])
    print("\n== 6) Primas reales (simulador)")
    c = sqlite3.connect(SIM, uri=True); c.row_factory = sqlite3.Row; S = []
    for r in c.execute("select * from posiciones where modo='PREMERCADO' and estado='CERRADA' and entrada>0"):
        sale = r["parcial_prima"] if r["parcial_prima"] is not None else r["cierre_prima"]
        S.append({"dia": r["dia"], "tk": r["tk"], "par": (sale - r["entrada"]) * 100, "mot": (r["cierre_prima"] - r["entrada"]) * 100, "costo": r["entrada"] * 100, "lado": r["lado"], "ap": r["aproximada"]})
    for n, f in [("todos", lambda o: 1), ("índices SPY/QQQ/IWM", lambda o: o["tk"] in ("SPY", "QQQ", "IWM")), ("acciones", lambda o: o["tk"] not in ("SPY", "QQQ", "IWM"))] + [(t, lambda o, t=t: o["tk"] == t) for t in ELEGIDOS]:
        X = [o for o in S if f(o)]; ci = {k: ic_dias(X, k) for k in ("par", "mot")}
        print(f"  {n:<22} n={len(X):>2} · parcial {st.mean(o['par'] for o in X):+6.1f} [{ci['par'][0]:+.0f},{ci['par'][1]:+.0f}] · motor {st.mean(o['mot'] for o in X):+6.1f} [{ci['mot'][0]:+.0f},{ci['mot'][1]:+.0f}] US$ · {100 * sum(o['mot'] for o in X) / sum(o['costo'] for o in X):+.0f}% de la prima (motor)")
    dd = defaultdict(float)
    for o in S: dd[o["dia"]] += o["mot"]
    print("  por día (motor):", " · ".join(f"{d[5:]} {v:+.0f}" for d, v in sorted(dd.items())))
    print("\n== 7) ¿Índices? (hallado mirando los resultados: hay que confirmarlo con días nuevos)")
    IDX = ("SPY", "QQQ", "IWM")
    for k in ("1R", "motor (1R→entrada→2R)"):
        for n, f in (("índices", lambda o: o["tk"] in IDX), ("acciones elegidas", lambda o: o["eleg"] and o["tk"] not in IDX)):
            fila(f"{n} {k[:5]} · ANTES", [o for o in V if f(o)], k); fila(f"{n} {k[:5]} · DESDE", [o for o in N if f(o)], k)
    I = [o for o in E if o["tk"] in IDX]; por = defaultdict(list)
    for o in I: por[o["dia"]].append(o["1R"])
    dia = sorted((sum(v), d) for d, v in por.items()); sin = {d for _, d in dia[-3:]}
    print(f"  días con señal {len(por)} · positivos {sum(s > 0 for s, _ in dia)} · sin los 3 mejores días: R {st.mean(o['1R'] for o in I if o['dia'] not in sin):+.3f}")
    # contraria: misma entrada, dirección opuesta y mismo tamaño de stop
    cache, contra = {}, []
    for o in I:
        tk = o["tk"]; cache.setdefault(tk, ({str(d): m for d, m in B.dias(tk, 1).items()}, {str(d): m for d, m in B.dias(tk, 5).items()}))
        (m0, up, ent, stop), = B.senales_ruptura_premercado(cache[tk][1][o["dia"]], dict(REC, stop="rango"), tk)
        px, _ = salida(cache[tk][0][o["dia"]], m0, not up, ent, 2 * ent - stop, 1, None)
        contra.append((px - ent) * (-1 if up else 1) / abs(ent - stop) - B.COSTO_R)
    print(f"  dirección contraria: R {st.mean(contra):+.3f} · azar (promedio de las dos): R {(st.mean(contra) + st.mean(o['1R'] for o in I)) / 2:+.3f}")
    X = [o for o in S if o["tk"] in IDX]; q = sorted(o["mot"] for o in X); d3 = defaultdict(float)
    for o in X: d3[o["dia"]] += o["mot"]
    print(f"  simulador, índices: total {sum(q):+.0f} US$ · sin las 3 mejores {sum(q[:-3]):+.0f} · prima media {st.mean(o['costo'] for o in X):.0f} · por día", {d[5:]: round(v) for d, v in sorted(d3.items())})
    print("  capital por día (primas de índices sumadas):", {d[5:]: round(sum(o["costo"] for o in X if o["dia"] == d)) for d in sorted(d3)})
