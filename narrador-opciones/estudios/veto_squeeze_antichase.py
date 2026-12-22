"""Estudio (solo lectura): ¿mejoran los gatillos del motor con un veto por squeeze o con AntiChase?
Idea tomada de Megazord AI-PRO (22-dic-2026). Reglas fijadas ANTES de ver resultados; * = principal de cada filtro.
Rasgos con velas de 3 min cerradas ANTES de la vela de activación y el precio de entrada real (sin mirar el futuro):
  S1* ancho de Bollinger(20,2) en el 20 % más bajo de las últimas 100 velas de 3 min
  S2  Bollinger(20,2) dentro de Keltner(20, 1.5 ATR) en 3 min     S3  lo mismo en 15 min     S0  bandera squeeze del motor
  C1* entrada a más de 2 ATR(3 min) del VWAP, a favor             C2  a más de 1.5 ATR de la EMA20 de 3 min, a favor
  C3  el precio ya corrió 2 ATR o más a favor en los últimos 15 min
Resultado: r_final del motor menos COSTO_R. IC95 y azar: por días completos / quitando al azar la misma cantidad.
Uso: LAB_VELAS=/opt/opciones/lab/datos/velas NARRADOR_DB=/opt/opciones/narrador-opciones/datos/narrador_opciones.db python3 veto_squeeze_antichase.py"""
import json, math, random, sqlite3, statistics as st, sys, datetime as D
from bisect import bisect_left
from collections import defaultdict

sys.path.insert(0, "/opt/opciones/lab")
import banco as B

REG = "file:/opt/opciones/registro/datos/registro.db?mode=ro"
APERTURA, CIERRE, HISTORIA, REPETICIONES = 570, 960, 100, 2000


def velas(tk, paso):
    out = {}
    for dia, M in B.dias(tk, 1).items():
        for m, (o, h, l, c, v) in sorted(M.items()):
            if not APERTURA <= m < CIERRE: continue
            k = (dia, APERTURA + (m - APERTURA) // paso * paso)
            a = out.get(k)
            out[k] = (a[0], max(a[1], h), min(a[2], l), c, a[4] + v) if a else (o, h, l, c, v)
    ks = sorted(out)
    return ks, [out[k] for k in ks]


def indicadores(ks, V):
    """ancho de Bollinger, ATR14, EMA20, squeeze TTM y VWAP del día, por vela."""
    I, ema, trs, pv, vol, dia = [], None, [], 0.0, 0.0, None
    for i, (o, h, l, c, v) in enumerate(V):
        if ks[i][0] != dia: dia, pv, vol = ks[i][0], 0.0, 0.0
        pv += (h + l + c) / 3 * v; vol += v
        # rango de la vela sin el salto nocturno, para que el gap no infle el ATR
        pc = V[i - 1][3] if i and ks[i - 1][0] == dia else o
        trs.append(max(h, pc) - min(l, pc))
        ema = c if ema is None else ema + (c - ema) * 2 / 21
        if i < 19: I.append(None); continue
        w = [x[3] for x in V[i - 19:i + 1]]; mu = sum(w) / 20; sd = st.pstdev(w)
        a20 = sum(trs[-20:]) / 20
        I.append({"ancho": 4 * sd / mu, "atr": sum(trs[-14:]) / 14, "ema": ema, "ttm": 2 * sd < 1.5 * a20,
                  "vwap": pv / vol if vol else c, "c": c})
    return I


def rasgos(T, dia, m, entrada, call):
    ks3, V3, I3 = T[3]; ks15, V15, I15 = T[15]
    i = bisect_left(ks3, (dia, APERTURA + (m - APERTURA) // 3 * 3)) - 1
    j = bisect_left(ks15, (dia, APERTURA + (m - APERTURA) // 15 * 15)) - 1
    if i < 19 + HISTORIA or j < 19 or ks3[i][0] != dia or not I3[i]["atr"]: return None   # exige la vela previa del mismo día
    if m - ks3[i][1] > 9: return None   # hueco en las velas
    x, s = I3[i], 1 if call else -1
    hist = sorted(I3[k]["ancho"] for k in range(i - HISTORIA, i))
    prev = i - 5
    corrida = s * (entrada - I3[prev]["c"]) / x["atr"] if ks3[prev][0] == dia else None
    return {"S1": x["ancho"] <= hist[int(HISTORIA * 0.2)], "S2": x["ttm"], "S3": I15[j]["ttm"],
            "C1": s * (entrada - x["vwap"]) / x["atr"] > 2, "C2": s * (entrada - x["ema"]) / x["atr"] > 1.5,
            "C3": corrida is not None and corrida >= 2}


def cargar():
    c = sqlite3.connect(REG, uri=True); c.row_factory = sqlite3.Row
    G, cache, fuera = [], {}, defaultdict(int)
    for r in c.execute("select * from gatillos where estado='CERRADO' and r_final is not null order by ts"):
        t = D.datetime.fromisoformat(r["ts"]).astimezone(B.ET); m = t.hour * 60 + t.minute; tk = r["ticker"]
        if tk not in B.TKS: fuera["otro ticker (BTC)"] += 1; continue
        if r["modo"] == "PREMERCADO": fuera["premercado"] += 1; continue
        if tk not in cache: cache[tk] = {p: (lambda kv: (*kv, indicadores(*kv)))(velas(tk, p)) for p in (3, 15)}
        f = rasgos(cache[tk], t.date(), m, r["entrada"], r["direccion"] == "CALL")
        if f is None: fuera["sin velas suficientes"] += 1; continue
        f["S0"] = bool(r["squeeze"])
        score = ((json.loads(r["snapshot"] or "{}").get("scoreObj")) or {}).get("score") or 0
        atr = r["atr"] or 0
        ab = not (r["conviccion"] == "ALTA" or (r["volx"] or 0) >= 1.5 or score >= 75 or r["modo"] == "RUPTURA" or not atr
                  or abs(r["parcial"] - r["entrada"]) >= 1.5 * atr or abs(r["entrada"] - r["stop"]) >= 2.5 * atr)
        G.append({"dia": str(t.date()), "tk": tk, "r": r["r_final"] - B.COSTO_R, "ab": ab, **f})
    return G, dict(fuera)


med = lambda L: st.mean(o["r"] for o in L) if L else float("nan")


def evaluar(nombre, L, clave):
    veta = clave if callable(clave) else (lambda o: o[clave])
    q, s = [o for o in L if veta(o)], [o for o in L if not veta(o)]
    if len(q) < 10 or len(s) < B.N_MIN: print(f"  {nombre:<34} POCOS DATOS (vetados {len(q)}, quedan {len(s)})"); return
    ds = sorted({o["dia"] for o in L}); mit, nue = ds[len(ds) // 2], ds[int(len(ds) * .7)]
    mejora = lambda X: med([o for o in X if not veta(o)]) - med(X)
    rnd = random.Random(7); por = defaultdict(list)
    for o in L: por[o["dia"]].append(o)
    difs = []
    for _ in range(REPETICIONES):
        X = [o for d in rnd.choices(ds, k=len(ds)) for o in por[d]]
        if any(not veta(o) for o in X): difs.append(mejora(X))
    difs.sort(); real = mejora(L); rs = [o["r"] for o in L]
    azar = sum(st.mean(rnd.sample(rs, len(s))) - med(L) >= real for _ in range(REPETICIONES)) / REPETICIONES
    a, b, n = (mejora([o for o in L if f(o["dia"])]) for f in (lambda d: d < mit, lambda d: d >= mit, lambda d: d >= nue))
    ok = real > 0 and a > 0 and b > 0 and n > 0 and azar < 0.05
    print(f"  {nombre:<34} veta {len(q):>3} ({med(q):+.3f}R) · quedan {len(s):>3} ({med(s):+.3f}R, total {sum(o['r'] for o in s):+6.1f}) · mejora {real:+.3f} "
          f"IC95 [{difs[int(len(difs)*.025)]:+.3f},{difs[int(len(difs)*.975)]:+.3f}] · mitades {a:+.3f}/{b:+.3f} · nuevos {n:+.3f} · azar p={azar:.2f} · {'MEJORA' if ok else 'NO'}"
          f" · R quedan>0: {'sí' if med(s) > 0 else 'no'}")


if __name__ == "__main__":
    G, fuera = cargar()
    print(f"Gatillos usados {len(G)} · {len({o['dia'] for o in G})} días ({G[0]['dia']} a {G[-1]['dia']}) · fuera: {fuera} · costo {B.COSTO_R}R")
    REGLAS = [("S1* squeeze 3 min (20 % bajo)", "S1"), ("S2  TTM 3 min", "S2"), ("S3  TTM 15 min", "S3"), ("S0  bandera del motor", "S0"),
              ("C1* >2 ATR del VWAP", "C1"), ("C2  >1.5 ATR de EMA20", "C2"), ("C3  corrió >=2 ATR en 15 min", "C3"),
              ("S1* o C1* juntos", lambda o: o["S1"] or o["C1"])]
    for tit, L in (("TODOS (sin premercado)", G), ("Los que pasan el filtro A+B (regla actual, aplicada hacia atrás)", [o for o in G if o["ab"]])):
        print(f"\n== {tit}: n={len(L)} · R medio neto {med(L):+.3f} · total {sum(o['r'] for o in L):+.1f}")
        for n, k in REGLAS: evaluar(n, L, k)
    print("\n== Por ticker (R de vetados S1 / C1 y del resto; solo informativo)")
    for tk in B.TKS:
        L = [o for o in G if o["tk"] == tk]
        if L: print(f"  {tk:<6} n={len(L):>3} {med(L):+.2f} · S1 veta {sum(o['S1'] for o in L):>2} ({med([o for o in L if o['S1']]):+.2f}) · C1 veta {sum(o['C1'] for o in L):>2} ({med([o for o in L if o['C1']]):+.2f})")
