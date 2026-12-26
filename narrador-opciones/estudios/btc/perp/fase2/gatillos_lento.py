"""26-dic: la lógica de los gatillos del motor (réplica motor_btc.py) en BTC con velas de 1 h y 4 h y costos del perpetuo de Kalshi.
Versiones fijadas antes de ver resultados:
  1h-dia   velas 1 h, niveles de ayer/hoy (como el motor)      1h-sem   velas 1 h, niveles de semana anterior/actual
  4h-sem   velas 4 h, niveles de semana                       4h-mes   velas 4 h, niveles de mes
Media de tendencia: 15 cierres de 5 velas (en el motor: 15 min sobre velas de 3 min). Stop primero si una vela toca los dos.
Costo: entrada y STOP/FALLIDA/TIEMPO taker 12+3 pb; parcial y final límite 2 pb; funding 1 pb/8 h (LONG paga, SHORT cobra)."""
import functools, sys, statistics as st
from datetime import datetime, timezone
from pathlib import Path
print = functools.partial(print, flush=True)
src = (Path(__file__).resolve().parent.parent / "motor_btc.py").read_text()

def modulo(paso_g, paso_c):
    s = src
    for a, b in (("(px // 1000 + k) * 1000", f"(px // {paso_g} + k) * {paso_g}"), ("(px // 250 + k) * 250", f"(px // {paso_c} + k) * {paso_c}"),
                 ("(-(-px // 250)) - k) * 250", f"(-(-px // {paso_c})) - k) * {paso_c}")):
        assert s.count(a) == 1, a
        s = s.replace(a, b)
    g = {"__name__": "motor"}; exec(compile(s, "motor_btc", "exec"), g)
    nv, at, mem_n, mem_a = g["niveles"], g["atr"], {}, {}   # los niveles y el ATR de una vela no dependen del sorteo
    def niveles(B, i, dias, sem):
        if i not in mem_n: mem_n[i] = nv(B, i, dias, sem)
        return mem_n[i]
    def atr(B, i):
        if i not in mem_a: mem_a[i] = at(B, i)
        return mem_a[i]
    g["niveles"], g["atr"] = niveles, atr
    return g   # un módulo por versión: la memoria no se mezcla

def periodo(t, p):
    d = t // 86400
    if p == "dia": return d
    if p == "sem": return (d + 3) // 7
    f = datetime.fromtimestamp(t, timezone.utc); return f.year * 12 + f.month

def velas(G, m1, tf, per):
    B = []
    for t, o, h, l, c, v in m1:
        k = t // (tf * 3600) * tf * 3600
        if B and B[-1]["t"] == k:
            b = B[-1]; b["h"], b["l"], b["c"], b["v"] = max(b["h"], h), min(b["l"], l), c, b["v"] + v
        else: B.append({"t": k, "o": o, "h": h, "l": l, "c": c, "v": v})
    info, act = {}, None
    for i, b in enumerate(B):
        p = periodo(b["t"], per)
        if p != act:
            act, pv, vv = p, 0.0, 0.0; info[p] = {"h": b["h"], "l": b["l"], "o": b["o"], "c": b["c"]}
        H = info[p]; H["h"], H["l"], H["c"] = max(H["h"], b["h"]), min(H["l"], b["l"]), b["c"]
        pv += (b["h"] + b["l"] + b["c"]) / 3 * b["v"]; vv += b["v"]
        et = datetime.fromtimestamp(b["t"], G["ET"])
        cs = [B[j]["c"] for j in range(i, max(-1, i - 75), -5)]
        b.update(vwap=pv / vv if vv else b["c"], dia=p, hoy_h=H["h"], hoy_l=H["l"], hoy_o=H["o"], orb=None, m_et=et.hour * 60 + et.minute,
                 wd=et.weekday(), media15=sum(cs) / len(cs) if len(cs) >= 8 else None)
    return B, info

def neto(o, tf, taker=.0015, limite=.0002):
    sal = {"FINAL": limite, "ENTRADA": (limite + taker) / 2}.get(o["motivo"], taker)
    be = .5 * o["lado"] * (o["ent"] - o["fill"]) / (o["fill"] * o["riesgo"]) if o["motivo"] == "ENTRADA" else 0   # 2.ª mitad sale en la entrada del plan
    return o["r"] + be - (taker + sal + o["lado"] * .0001 * (o["i1"] - o["i0"]) * tf / 8) / o["riesgo"]

def linea(n, ops, tf, azar=None):
    if len(ops) < 30: print(f"  {n:<24} n={len(ops)} POCOS DATOS"); return
    ops = sorted(ops, key=lambda o: o["t"]); x = [neto(o, tf) for o in ops]; m = st.mean; N = len(x); dias = {}
    for o, r in zip(ops, x): dias.setdefault(o["t"] // 86400, []).append(r)
    peor = sorted(dias, key=lambda d: -sum(dias[d]))[:3]; sin = [r for d in dias if d not in peor for r in dias[d]]
    ex = {"R>0": m(x) > 0, "mitades": m(x[:N // 2]) > 0 and m(x[N // 2:]) > 0, "nuevos": m(x[int(N * .7):]) > 0, "sin 3 mejores": m(sin) > 0}
    if azar: ex["azar"] = sum(a < m(x) for a in azar) / len(azar) >= .9
    f = [k for k, v in ex.items() if not v]
    print(f"  {n:<24} n={N:4d} gana {sum(r > 0 for r in x)/N:3.0%} · R bruto {m([o['r'] for o in ops]):+.2f} · R neto {m(x):+.2f} (±{1.96*st.stdev(x)/N**.5:.2f}) · mitades {m(x[:N//2]):+.2f}/{m(x[N//2:]):+.2f} · nuevos {m(x[int(N*.7):]):+.2f}"
          + (f" · azar {m(azar):+.2f}, le gana al {sum(a < m(x) for a in azar)/len(azar):.0%}" if azar else "") + (" · PASA" if not f else " · NO: " + ", ".join(f)))

for act, ruta, pasos in (("BTC", sys.argv[1], (1000, 250)), ("ETH", sys.argv[2], (50, 10))):
    for nom, tf, per, mult in (("1h-dia", 1, "dia", 1), ("1h-sem", 1, "sem", 1), ("4h-sem", 4, "sem", 2), ("4h-mes", 4, "mes", 2)):
        G = modulo(pasos[0] * mult, pasos[1] * mult); m1 = G["cargar"](ruta); B, info = velas(G, m1, tf, per)
        for modo in ("RUPTURA", "MIXTO_RET"):
            ops = G["simular"](B, info, modo)
            az = [st.mean([neto(o, tf) for o in G["simular"](B, info, modo, seed=s)]) for s in range(1, 21)] if len(ops) >= 30 else None
            mot = {}
            for o in ops: mot[o["motivo"]] = mot.get(o["motivo"], 0) + 1
            print(f"\n== {act} {nom} {modo} · stop mediano {st.median(o['riesgo'] for o in ops)*100:.1f}% · {mot}" if ops else f"\n== {act} {nom} {modo} sin operaciones")
            linea("tal cual", ops, tf, az)
            linea("con filtro A+B", [o for o in ops if o["par_atr"] < 1.5 and o["stop_atr"] < 2.5 and (o["volx"] or 0) < 1.5], tf)
            linea("solo LONG (CALL)", [o for o in ops if o["lado"] > 0], tf); linea("solo SHORT (PUT)", [o for o in ops if o["lado"] < 0], tf)
