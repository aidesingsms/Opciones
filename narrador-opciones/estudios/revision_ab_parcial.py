"""Estudio (solo lectura): filtro A+B en vivo desde el 14-dic-2026 y distancia a la parcial.
1) Dinero del simulador (Tradier, entra al ask y sale al bid, 1 contrato, sin comisión) por modo y con las dos salidas.
2) Lo que A+B dejó pasar vs lo que descartó (log del motor). El log no guarda el plan completo, así que a los dos grupos se
   les mide lo mismo: +1 ATR antes que −1 ATR (ATR de 3 min, 60 min máx.) y movimiento a favor a los 30 min.
3) Distancia a la parcial en R (parcial ÷ riesgo). Regla principal fijada antes de mirar: vetar si paga < 0.5R.
Uso: python3 revision_ab_parcial.py"""
import contextlib, io, os, random, re, sqlite3, statistics as st, sys, datetime as D
from bisect import bisect_left
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
with contextlib.redirect_stdout(io.StringIO()):
    import backtest_0dte_corte as C
import veto_squeeze_antichase as E
B = C.B.banco

INICIO, RP_MIN, SEPARACION, HORIZONTE = "2026-12-14", 0.5, 30, 60
SIM = "file:/opt/opciones/simulador/datos/simulador.db?mode=ro"


def ic_dias(L, k):
    """IC95 de la media remuestreando días completos."""
    por = defaultdict(list)
    for o in L: por[o["dia"]].append(o[k])
    ds, rnd, m = list(por), random.Random(7), []
    for _ in range(3000): m.append(st.mean(v for d in rnd.choices(ds, k=len(ds)) for v in por[d]))
    m.sort(); return m[75], m[2925]


def simulador():
    c = sqlite3.connect(SIM, uri=True); c.row_factory = sqlite3.Row
    L = []
    for r in c.execute("select * from posiciones where dia>=? and estado='CERRADA' and entrada>0", (INICIO,)):
        sale = r["parcial_prima"] if r["parcial_prima"] is not None else r["cierre_prima"]
        L.append({"dia": r["dia"], "tk": r["tk"], "lado": r["lado"], "modo": r["modo"], "costo": r["entrada"] * 100, "par": (sale - r["entrada"]) * 100,
                  "mot": (r["cierre_prima"] - r["entrada"]) * 100, "toca": r["parcial_ts"] is not None, "min": r["abierta_ts"][11:16],
                  "rp": abs(r["plan_parcial"] - r["sub_entrada"]) / abs(r["sub_entrada"] - r["plan_stop"]), "dte0": r["vence"] == r["dia"]})
    print(f"== 1) SIMULADOR desde {INICIO}: {len(L)} operaciones, {len({o['dia'] for o in L})} días")
    grupos = [("RETESTEO (pasa por A+B)", lambda o: o["modo"] == "RETESTEO"), ("  de esos, 0DTE", lambda o: o["modo"] == "RETESTEO" and o["dte0"]),
              ("  de esos, sin MU", lambda o: o["modo"] == "RETESTEO" and o["tk"] != "MU"), ("PREMERCADO (exento)", lambda o: o["modo"] == "PREMERCADO"),
              ("RE-ENTRADA (exenta)", lambda o: o["modo"] == "RE-ENTRADA"), ("TODO", lambda o: True)]
    for n, f in grupos:
        X = [o for o in L if f(o)]
        if not X: continue
        for k, s in (("par", "vende en parcial"), ("mot", "salida del motor")):
            v = [o[k] for o in X]; a, b = ic_dias(X, k)
            print(f"  {n:<26} {s:<17} n={len(X):>2} · total {sum(v):+7.0f} · por trade {st.mean(v):+6.1f} IC95 [{a:+.0f},{b:+.0f}] · mediana {st.median(v):+5.0f} · gana {sum(x > 0 for x in v) / len(v):.0%}"
                  f" · tocan parcial {sum(o['toca'] for o in X) / len(X):.0%} · {100 * sum(v) / sum(o['costo'] for o in X):+.1f}% de la prima")
    print("  Tocaron la parcial y aun así perdieron vendiendo ahí:", [(o["dia"][5:], o["tk"], round(o["par"]), f"{o['rp']:.2f}R") for o in L if o["toca"] and o["par"] <= 0])
    return L


def pasados_vs_descartados():
    c = sqlite3.connect(E.REG, uri=True); T, ev = {}, []
    for clave, seen, tk, txt in c.execute("select clave, ts_visto, ticker, txt from log_motor where txt like '%filtro A+B: retesteo descartado%'"):
        m = re.match(r"(CALL|PUT) filtro A\+B: retesteo descartado a ([\d.]+) \((.*)\)$", txt)
        if m and tk in B.TKS: ev.append((clave[:10], seen, tk, m[1], float(m[2]), "descartado", m[3]))
    for ts, seen, tk, lado, p in c.execute("select ts, coalesce(et_ts, ts), ticker, direccion, entrada from gatillos where ts>=? and modo='RETESTEO'", (INICIO,)):
        if tk in B.TKS: ev.append((ts[:10], (D.datetime.fromisoformat(ts) + D.timedelta(minutes=3)).isoformat(), tk, lado, p, "pasó", ""))
    out, ult, sin = [], {}, 0
    for dia, seen, tk, lado, p, g, why in sorted(ev, key=lambda e: e[1]):
        t = D.datetime.fromisoformat(seen).astimezone(B.ET); m0 = t.hour * 60 + t.minute
        k = (dia, tk, lado, g)
        if k in ult and m0 - ult[k] < SEPARACION: continue   # el mismo aviso repetido cuenta una vez
        if tk not in T: ks, V = E.velas(tk, 3); T[tk] = (ks, E.indicadores(ks, V), {str(d): M for d, M in B.dias(tk, 1).items()})
        ks, I, dias = T[tk]; M = dias.get(dia, {}); i = bisect_left(ks, (t.date(), 570 + (m0 - 570) // 3 * 3)) - 1
        if i < 20 or not I[i] or not I[i]["atr"] or str(ks[i][0]) != dia or m0 > 925: sin += 1; continue
        ult[k] = m0; atr, s, r = I[i]["atr"], 1 if lado == "CALL" else -1, 0
        for m in range(m0, m0 + HORIZONTE):
            b = M.get(m)
            if not b: continue
            fav, con = (b[1] - p, p - b[2]) if s == 1 else (p - b[2], b[1] - p)
            if con >= atr: r = -1; break
            if fav >= atr: r = 1; break
        b30 = M.get(m0 + 29)
        out.append({"dia": dia, "g": g, "r": r, "m30": s * (b30[3] - p) / atr if b30 else 0.0, "why": why})
    print(f"\n== 2) A+B: lo que pasó vs lo que descartó (avisos repetidos en {SEPARACION} min cuentan una vez; fuera por datos u hora: {sin})")
    for g in ("pasó", "descartado"):
        X = [o for o in out if o["g"] == g]; a, b = ic_dias(X, "r"); a3, b3 = ic_dias(X, "m30")
        print(f"  {g:<11} n={len(X):>3} · +1 ATR primero {sum(o['r'] > 0 for o in X) / len(X):.0%} · −1 ATR primero {sum(o['r'] < 0 for o in X) / len(X):.0%} · saldo {st.mean(o['r'] for o in X):+.2f} IC95 [{a:+.2f},{b:+.2f}]"
              f" · a 30 min {st.mean(o['m30'] for o in X):+.2f} ATR IC95 [{a3:+.2f},{b3:+.2f}]")
    dias, rnd = sorted({o["dia"] for o in out}), random.Random(7)
    for k in ("r", "m30"):
        dif = lambda X: st.mean(o[k] for o in X if o["g"] == "pasó") - st.mean(o[k] for o in X if o["g"] == "descartado")
        por = {d: [o for o in out if o["dia"] == d] for d in dias}; bs = []
        while len(bs) < 3000:
            X = [o for d in rnd.choices(dias, k=len(dias)) for o in por[d]]
            if len({o["g"] for o in X}) == 2: bs.append(dif(X))
        bs.sort(); real = dif(out)
        print(f"  diferencia pasó − descartado ({k}): {real:+.2f} IC95 por días [{bs[75]:+.2f},{bs[2925]:+.2f}] · por día: "
              + " ".join(f"{d[5:]} {dif(por[d]):+.1f}" if len({o['g'] for o in por[d]}) == 2 else f"{d[5:]} –" for d in dias))
    for n, pat in (("stop lejos", "stop a"), ("parcial lejos", "parcial a"), ("convicción ALTA", "convicción"), ("volumen", "volumen"), ("puntaje", "puntaje")):
        X = [o for o in out if o["g"] == "descartado" and pat in o["why"]]
        if len(X) >= 10: print(f"     motivo {n:<16} n={len(X):>3} · saldo {st.mean(o['r'] for o in X):+.2f} · a 30 min {st.mean(o['m30'] for o in X):+.2f} ATR")


def distancia_parcial(sim):
    reg = {}
    c = sqlite3.connect(E.REG, uri=True); c.row_factory = sqlite3.Row
    L = []
    for x in C.B.G:
        if x["modo"] == "PREMERCADO" or x["ticker"] not in B.TKS or x["r_final"] is None: continue
        rk = abs(x["entrada"] - x["stop"])
        if not rk: continue
        o = C.simular(x); rp = abs(x["parcial"] - x["entrada"]) / rk
        L.append({"dia": x["ts"][:10], "tk": x["ticker"], "rp": rp, "toca": x["ts_parcial"] is not None, "mot": x["r_final"] - B.COSTO_R,
                  "par": (rp if x["ts_parcial"] else x["r_final"]) - B.COSTO_R, "usd": o["r"] if o else None})
    ds = sorted({o["dia"] for o in L}); mit, nue = ds[len(ds) // 2], ds[int(len(ds) * .7)]
    m = lambda X, k: st.mean([o[k] for o in X if o[k] is not None]) if any(o[k] is not None for o in X) else float("nan")
    print(f"\n== 3) DISTANCIA A LA PARCIAL: {len(L)} gatillos sin premercado ({ds[0]} a {ds[-1]}); 'necesita' = % que debe tocar para empatar si el resto pierde lo que perdió")
    for a, b in zip((0, .25, .5, .75, 1, 1.5), (.25, .5, .75, 1, 1.5, 99)):
        X = [o for o in L if a <= o["rp"] < b]
        if len(X) < 10: continue
        no = [-o["par"] for o in X if not o["toca"]]; si = [o["par"] for o in X if o["toca"]]
        pn, ps = st.mean(no) if no else 0, st.mean(si) if si else 0
        nec = pn / (pn + ps) if pn + ps > 0 else float("nan")
        print(f"  {a:.2f}–{b:<5} n={len(X):>3} · toca {sum(o['toca'] for o in X) / len(X):.0%} (necesita {nec:.0%}) · R vendiendo en parcial {m(X, 'par'):+.3f} · R salida motor {m(X, 'mot'):+.3f} · US$ modelo 0DTE {m(X, 'usd'):+.1f}")
    for u in (0.25, RP_MIN, 0.75, 1.0):
        q, s = [o for o in L if o["rp"] < u], [o for o in L if o["rp"] >= u]
        print(f"  Regla {'*' if u == RP_MIN else ' '} vetar < {u}R: veta {len(q)}, quedan {len(s)}")
        for k, n in (("par", "R en parcial"), ("mot", "R motor"), ("usd", "US$ modelo")):
            d = lambda f: m([o for o in s if f(o["dia"])], k) - m([o for o in L if f(o["dia"])], k)
            print(f"      {n:<13} vetados {m(q, k):+7.3f} · quedan {m(s, k):+7.3f} · antes {m(L, k):+7.3f} · cambio en mitades {d(lambda x: x < mit):+.3f}/{d(lambda x: x >= mit):+.3f} · nuevos {d(lambda x: x >= nue):+.3f}")
    print("  En el simulador real (sin premercado ni re-entradas):")
    X = [o for o in sim if o["modo"] == "RETESTEO"]
    for n, f in (("< 0.5R", lambda o: o["rp"] < .5), (">= 0.5R", lambda o: o["rp"] >= .5)):
        Y = [o for o in X if f(o)]
        if Y: print(f"      {n:<8} n={len(Y)} · toca {sum(o['toca'] for o in Y) / len(Y):.0%} · en parcial {st.mean(o['par'] for o in Y):+.1f} US$ · motor {st.mean(o['mot'] for o in Y):+.1f} US$")


def ab_hacia_atras():
    """¿Se reproduce el backtest que justificó A+B? US$ del modelo, vendiendo en la parcial, antes y después de activarlo."""
    import json
    L = []
    for x in C.B.G:
        if x["modo"] == "PREMERCADO" or x["ticker"] not in B.TKS: continue
        o = C.simular(x)
        if not o: continue
        sc = ((json.loads(x["snapshot"] or "{}").get("scoreObj")) or {}).get("score") or 0; atr = x["atr"] or 0
        ab = bool(atr) and not (x["conviccion"] == "ALTA" or (x["volx"] or 0) >= 1.5 or sc >= 75 or x["modo"] == "RUPTURA"
                                or abs(x["parcial"] - x["entrada"]) >= 1.5 * atr or abs(x["entrada"] - x["stop"]) >= 2.5 * atr)
        L.append(dict(o, ab=ab, vivo=x["ts"] >= INICIO))
    print("\n== 5) A+B en US$ del modelo 0DTE (salida en la parcial)")
    for n, f in (("antes del 14-dic, pasa A+B", lambda o: o["ab"] and not o["vivo"]), ("   lo mismo, sin MU", lambda o: o["ab"] and not o["vivo"] and o["tk"] != "MU"),
                 ("antes del 14-dic, A+B lo quita", lambda o: not o["ab"] and not o["vivo"]), ("desde el 14-dic (en vivo)", lambda o: o["vivo"])):
        X = [o for o in L if f(o)]; a, b = ic_dias(X, "r")
        print(f"  {n:<32} n={len(X):>3} · {st.mean(o['r'] for o in X):+6.1f} US$/trade IC95 [{a:+.0f},{b:+.0f}] · mediana {st.median(o['r'] for o in X):+.0f} · sin los 3 mejores {st.mean(sorted(o['r'] for o in X)[:-3]):+.1f}")


def modelo_vs_real(sim):
    c = sqlite3.connect(SIM, uri=True); P = {(d, t, l, a[:16]): (e, p, z) for d, t, l, a, e, p, z in c.execute(
        "select dia, tk, lado, senal_at, entrada, parcial_prima, cierre_prima from posiciones where vence=dia and estado='CERRADA' and aproximada=0")}
    pares = []
    for x in C.B.G:
        k = (x["ts"][:10], x["ticker"], x["direccion"], x["clave"].split("|")[2][:16]); o = C.simular(x) if k in P else None
        if o: e, p, z = P[k]; pares.append((o["r"], ((p if p is not None else z) - e) * 100, o["costo"], e * 100))
    if pares:
        print(f"\n== 4) MODELO del backtest vs primas reales, mismas operaciones 0DTE (n={len(pares)}): resultado modelo {st.mean(p[0] for p in pares):+.1f} · real {st.mean(p[1] for p in pares):+.1f} US$/trade"
              f" · prima modelo {st.mean(p[2] for p in pares):.0f} · real {st.mean(p[3] for p in pares):.0f}")


if __name__ == "__main__":
    s = simulador(); pasados_vs_descartados(); distancia_parcial(s); modelo_vs_real(s); ab_hacia_atras()
