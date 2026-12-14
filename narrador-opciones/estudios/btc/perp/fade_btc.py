"""Barrida: cuando una ruptura del motor sale FALLIDA (cierre de vuelta), entrar al lado contrario.
Stop = extremo alcanzado por la ruptura + 0.1 ATR. Parcial 50 % a 1R (stop a la entrada), final 2R, máx 30 velas.
Uso: python3 fade_btc.py velas_1m.csv minutos"""
import random, sys
import motor_btc as M

def fade(B, ops, rnd=None):
    out = []
    for o in ops:
        if o["motivo"] != "FALLIDA":
            continue
        i0, i1, lado = o["i0"], o["i1"], -o["lado"]
        if rnd and rnd.random() < 0.5:
            lado = -lado
        tramo = B[i0:i1 + 1]
        ext = max(x["h"] for x in tramo) if lado < 0 else min(x["l"] for x in tramo)
        ent = B[i1]["c"]
        stop = ext - lado * 0.1 * o["A"]
        if (ent - stop) * lado <= 0:
            stop = ent - lado * 0.5 * o["A"]
        R = abs(ent - stop)
        par, fin, st, parc, r = ent + lado * R, ent + lado * 2 * R, stop, False, None
        for j in range(i1 + 1, min(i1 + 31, len(B))):
            b = B[j]
            if (b["l"] <= st) if lado > 0 else (b["h"] >= st):
                r = 0.5 if parc else -1.0; break
            if (b["h"] >= fin) if lado > 0 else (b["l"] <= fin):
                r = 0.5 + 1.0; break
            if not parc and ((b["h"] >= par) if lado > 0 else (b["l"] <= par)):
                parc, st = True, ent
        if r is None:
            r = lado * (B[j]["c"] - ent) / R
            r = 0.5 + 0.5 * r if parc else r
        out.append({**o, "lado": lado, "r": r, "riesgo": R / ent, "motivo": "FINAL" if r >= 1.4 else "ENTRADA" if parc else "X"})
    return out

m1 = M.cargar(sys.argv[1]); tf = int(sys.argv[2])
B, dias = M.velas(m1, tf)
ops = M.simular(B, dias, "RUPTURA")
f = fade(B, ops); az = fade(B, ops, random.Random(3))
print(f"velas {tf} min · barridas (rupturas fallidas) {len(f)}")
M.examen("barrida al revés, taker 0.06%", f, 0.0006, az)
M.examen("barrida al revés, maker 0.02%", f, 0.0002, az)
M.examen("barrida al revés, sin costo", f, 0.0, az)
for s in ("US", "LON", "ASIA", "FDS"):
    M.examen(f"  sesión {s} (maker)", [o for o in f if o["ses"] == s], 0.0002)
