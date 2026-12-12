"""Diagnóstico de los gatillos del motor con el backtest 0DTE (1 contrato, venta en la parcial; backtest_0dte_corte.py).
Pregunta: ¿qué tienen en común los gatillos que pierden? Para cada característica: casos, % que llega a la parcial,
US$ por trade y las dos mitades del período (si no se sostiene en las dos, es ruido).
Características: cómo cerró el motor, MFE (cuánto fue a favor), minutos hasta salir, distancia a la parcial en R y en ATR,
tamaño del stop en ATR, ruta, convicción, régimen GEX, squeeze, volumen relativo, puntaje, muro de GEX en el camino,
hora, dirección, prima, spread y delta del contrato.
Uso: python3 diagnostico_gatillos.py
"""
import contextlib, io, json, sqlite3, statistics as st, datetime as D
from collections import defaultdict

with contextlib.redirect_stdout(io.StringIO()):
    import backtest_0dte_corte as C

g = sqlite3.connect("file:/opt/opciones/registro/datos/registro.db?mode=ro", uri=True); g.row_factory = sqlite3.Row
REG = {r["id"]: dict(r) for r in g.execute("select * from gatillos where estado='CERRADO'")}
OPS = []
for x in C.B.G:
    o = C.simular(x)
    if not o:
        continue
    r = REG[x["id"]]
    try:
        snap = json.loads(r["snapshot"] or "{}")
    except ValueError:
        snap = {}
    try:
        gx = json.loads(r["gex"] or "{}")
    except ValueError:
        gx = {}
    up = r["direccion"] == "CALL"; R = abs(r["entrada"] - r["stop"]) or None; atr = r["atr"] or None
    rp = abs(r["parcial"] - r["entrada"]) / R if R else None
    muro = gx.get("call") if up else gx.get("put")
    en_camino = muro is not None and ((r["entrada"] < muro <= r["parcial"]) if up else (r["parcial"] <= muro < r["entrada"]))
    score = ((snap.get("scoreObj") or {}).get("score"))
    OPS.append(dict(o, res_motor=r["resultado"], mfe=r["mfe_r"], ruta=r["ruta"], conv=r["conviccion"], regimen=r["regimen"],
                    squeeze=r["squeeze"], volx=r["volx"], score=score, rp=rp, stop_atr=(R / atr) if R and atr else None,
                    parcial_atr=abs(r["parcial"] - r["entrada"]) / atr if atr else None, muro_camino=en_camino,
                    hora=o["m0"] // 60, lado=r["direccion"], prima=r["et_ask"] or r["prima"], spread=r["et_spread_pct"],
                    delta=abs(r["et_delta"]) if r["et_delta"] is not None else None, minutos=o["msal"] - o["m0"]))
dias = sorted({o["dia"] for o in OPS}); MITAD = dias[len(dias) // 2]


def tabla(titulo, clave, cortes=None, minimo=15):
    G = defaultdict(list)
    for o in OPS:
        v = o.get(clave)
        if v is None:
            continue
        if cortes:
            et = next((f"{a}–{b}" for a, b in zip(cortes, cortes[1:]) if a <= v < b), None)
            if et is None:
                continue
        else:
            et = str(v)
        G[et].append(o)
    print(f"\n— {titulo}")
    filas = []
    for k, L in G.items():
        if len(L) < minimo:
            continue
        a = [o["r"] for o in L if o["dia"] < MITAD]; b = [o["r"] for o in L if o["dia"] >= MITAD]
        filas.append((st.mean(o["r"] for o in L), k, L, a, b))
    orden = (lambda f: [str(c) for c in cortes].index(f[1].split("–")[0])) if cortes else (lambda f: -f[0])
    for m, k, L, a, b in sorted(filas, key=orden):
        firme = "✔" if a and b and (st.mean(a) > 0) == (st.mean(b) > 0) else "·"
        print(f"   {k:<22} n={len(L):>3} · parcial {sum(o['toca'] for o in L) / len(L):>4.0%} · {m:>+7.1f} US$/trade · total {sum(o['r'] for o in L):>+7,.0f}"
              f" · mitades {st.mean(a) if a else float('nan'):>+6.1f} / {st.mean(b) if b else float('nan'):>+6.1f} {firme}")


if __name__ == "__main__":
    tot = sum(o["r"] for o in OPS)
    print(f"Diagnóstico · {len(OPS)} gatillos 0DTE · {len(dias)} días · venta en la parcial · total {tot:+,.0f} US$ ({tot / len(OPS):+.1f} por trade)"
          f" · llegan a la parcial {sum(o['toca'] for o in OPS) / len(OPS):.0%}")
    print("✔ = mismo signo en las dos mitades del período (más confiable)")
    no = [o for o in OPS if not o["toca"]]
    print(f"\nCÓMO FALLAN los {len(no)} que NO llegan a la parcial: pierden {sum(o['r'] for o in no):+,.0f} US$ "
          f"({st.mean(o['r'] for o in no):+.1f} cada uno) · nunca fueron a favor (MFE<0.1R): {sum(1 for o in no if (o['mfe'] or 0) < 0.1) / len(no):.0%}"
          f" · salen en ≤10 min: {sum(1 for o in no if o['minutos'] <= 10) / len(no):.0%} · mediana {st.median(o['minutos'] for o in no):.0f} min")
    si = [o for o in OPS if o["toca"]]
    print(f"Los {len(si)} que SÍ llegan ganan {sum(o['r'] for o in si):+,.0f} US$ ({st.mean(o['r'] for o in si):+.1f} cada uno) · tardan mediana {st.median(o['minutos'] for o in si):.0f} min")
    tabla("Cómo cerró el motor", "res_motor", minimo=10)
    tabla("Cuánto fue a favor (MFE en R)", "mfe", [-1, 0.1, 0.3, 0.5, 1, 99], minimo=10)
    tabla("Distancia a la parcial en R (parcial ÷ riesgo)", "rp", [0, 0.25, 0.4, 0.6, 1, 99])
    tabla("Distancia a la parcial en ATR de 3 min", "parcial_atr", [0, 0.5, 1, 1.5, 2.5, 99])
    tabla("Tamaño del stop en ATR de 3 min", "stop_atr", [0, 1, 1.5, 2.5, 4, 99])
    tabla("Ruta del motor", "ruta", minimo=10)
    tabla("Convicción", "conv")
    tabla("Régimen GEX", "regimen")
    tabla("Squeeze", "squeeze")
    tabla("Volumen relativo (volx)", "volx", [0, 0.7, 1, 1.5, 99])
    tabla("Puntaje del motor", "score", [0, 50, 65, 75, 85, 101])
    tabla("Muro de GEX entre la entrada y la parcial", "muro_camino")
    tabla("Hora de entrada (ET)", "hora", [9, 10, 11, 12, 13, 14, 15, 16])
    tabla("Dirección", "lado")
    tabla("Prima pagada (US$ por acción)", "prima", [0, 0.5, 1, 2, 4, 99])
    tabla("Spread del contrato (%)", "spread", [0, 1, 2, 4, 8, 999])
    tabla("Delta del contrato", "delta", [0, 0.3, 0.45, 0.55, 1.01])
