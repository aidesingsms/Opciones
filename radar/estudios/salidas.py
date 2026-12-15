"""Compara salidas para las señales CONFIRMADAS del radar (mismas reglas que el servicio), con velas de 1 min de Tradier.
Entrada: cierre de la 2.ª vela (cuando llega la confirmación). Resultados en ATR (el ATR de la vela de la ruptura).
Las salidas por stop se revisan minuto a minuto; si en el mismo minuto tocan stop y objetivo, cuenta el stop.
Uso: python3 salidas.py velas_1m.json"""
import json
import sys
import time
from collections import defaultdict

sys.path.insert(0, "/opt/opciones/radar/app")
import radar as R  # noqa: E402

D = json.load(open(sys.argv[1]))
conf = R.cfg()
LIM = 10            # 30 min = 10 velas de 3 min
COSTO = 0.05        # deslizamiento/spread de referencia por operación, en ATR


def m1_en(m1, t0, t1):
    return [x for x in m1 if t0 <= x[0] < t1]


def salir(s, B, m1, regla):
    d, atr = s["dir"], s["atr"]
    j = next(k for k, b in enumerate(B) if b["t"] == s["t_conf"])
    ent = B[j]["c"]
    vela_stop = regla in ("trail_vela", "conf_contraria", "conf_obj075")
    stop = B[j]["h" if d < 0 else "l"] if vela_stop else s["precio"] - d * conf["stop_atr"] * atr
    obj = ent + d * 0.75 * atr if regla == "conf_obj075" else s["precio"] + d * conf["obj_atr"] * atr
    mejor, be = 0.0, False
    for k in range(j + 1, min(j + 1 + LIM, len(B))):
        b = B[k]
        for t, o, h, l, c, v in m1_en(m1, b["t"], b["t"] + 180):        # dentro de la vela, minuto a minuto
            adv, fav = (h, l) if d < 0 else (l, h)
            if (adv - stop) * d <= 0:
                return (stop - ent) * d / atr, "stop", mejor
            mejor = max(mejor, (fav - ent) * d / atr)
            if regla in ("actual", "be_objetivo", "objetivo_o_contraria", "conf_obj075") and (fav - obj) * d >= 0:
                return (obj - ent) * d / atr, "objetivo", mejor
            if regla == "be_objetivo" and not be and mejor >= 0.75:
                stop, be = ent, True
        contraria_color = (b["c"] > b["o"]) if d < 0 else (b["c"] < b["o"])
        contraria_cierre = (b["c"] > B[k - 1]["c"]) if d < 0 else (b["c"] < B[k - 1]["c"])
        if regla in ("vela_contraria", "objetivo_o_contraria", "conf_contraria", "conf_obj075") and contraria_color:
            return (b["c"] - ent) * d / atr, "vela contraria", mejor
        if regla == "cierre_contrario" and contraria_cierre:
            return (b["c"] - ent) * d / atr, "cierre contrario", mejor
        if regla == "trail_vela":
            nuevo = b["h"] if d < 0 else b["l"]
            stop = min(stop, nuevo) if d < 0 else max(stop, nuevo)
    k = min(j + LIM, len(B) - 1)
    return (B[k]["c"] - ent) * d / atr, "tiempo", mejor


REGLAS = {
    "actual": "Actual: objetivo +1.5 ATR / stop −1 ATR (desde la ruptura) / 30 min",
    "vela_contraria": "Tu regla: salir al cierre de la 1.ª vela de color contrario (stop −1 ATR de protección)",
    "cierre_contrario": "Salir al 1.er cierre que retrocede vs. el cierre anterior",
    "trail_vela": "Stop móvil: máximo (PUT) / mínimo (CALL) de la vela anterior",
    "be_objetivo": "Objetivo +1.5 ATR, stop a la entrada al ir +0.75 ATR",
    "objetivo_o_contraria": "Objetivo +1.5 ATR o 1.ª vela contraria, lo que pase primero",
    "conf_contraria": "Stop en el extremo de la vela de confirmación + salir en la 1.ª vela contraria",
    "conf_obj075": "Igual, pero además objetivo corto +0.75 ATR desde la entrada",
}


def recorrido(s, B, m1):
    d, atr = s["dir"], s["atr"]
    j = next(k for k, b in enumerate(B) if b["t"] == s["t_conf"])
    ent, mfe, mae = B[j]["c"], 0.0, 0.0
    for b in B[j + 1:j + 1 + LIM]:
        mfe = max(mfe, ((b["l"] if d < 0 else b["h"]) - ent) * d / atr)
        mae = min(mae, ((b["h"] if d < 0 else b["l"]) - ent) * d / atr)
    return mfe, mae, abs(B[j]["c"] - B[j]["h" if d < 0 else "l"]) / atr


def main():
    ahora = time.time()
    res = defaultdict(list)
    casos = []
    for tk, m1 in D.items():
        m1 = sorted(tuple(x) for x in m1)
        B = R.velas_3m(m1)
        sen, _ = R.calcular(B, conf, ahora)
        for s in sen:
            if s["estado"] != "CONFIRMADA" or not any(b["t"] == s["t_conf"] for b in B):
                continue
            s["tk"] = tk
            fila = {"tk": tk, "dia": s["dia"], "hora": R.hora(s["t_ign"]), "lado": s["lado"]}
            fila["mfe"], fila["mae"], fila["riesgo_conf"] = recorrido(s, B, m1)
            for r in REGLAS:
                rr, motivo, _ = salir(s, B, m1, r)
                res[r].append((rr - COSTO, s["dia"], tk))
                fila[r] = (rr, motivo)
            casos.append(fila)
    dias = sorted({c["dia"] for c in casos})
    mitad = dias[len(dias) // 2]
    print(f"Señales confirmadas: {len(casos)} en {len(dias)} sesiones ({dias[0]} a {dias[-1]}) · costo de referencia {COSTO} ATR por operación\n")
    print(f"{'Regla':<84} {'ganan':>6} {'R medio':>8} {'total':>7} {'1.ª mitad':>9} {'2.ª mitad':>9}")
    for r, nombre in REGLAS.items():
        v = [x[0] for x in res[r]]
        a = [x[0] for x in res[r] if x[1] < mitad]
        b = [x[0] for x in res[r] if x[1] >= mitad]
        m = lambda xs: sum(xs) / len(xs) if xs else 0
        print(f"{nombre:<84} {sum(1 for x in v if x > 0) / len(v) * 100:5.0f}% {m(v):+8.2f} {sum(v):+7.1f} {m(a):+9.2f} {m(b):+9.2f}")
    mfe = [c["mfe"] for c in casos]
    print(f"\nRecorrido máximo a favor tras la entrada (30 min): mediana {sorted(mfe)[len(mfe) // 2]:.2f} ATR · "
          f"llega a +0.5 ATR {sum(1 for x in mfe if x >= 0.5) / len(mfe) * 100:.0f}% · a +1 ATR {sum(1 for x in mfe if x >= 1) / len(mfe) * 100:.0f}% · "
          f"a +1.5 ATR desde la entrada {sum(1 for x in mfe if x >= 1.5) / len(mfe) * 100:.0f}%")
    rc = sorted(c["riesgo_conf"] for c in casos); ma = sorted(c["mae"] for c in casos)
    print(f"Distancia de la entrada al extremo de la vela de confirmación: mediana {rc[len(rc) // 2]:.2f} ATR (stop actual desde la entrada: 1 + 2.ª vela ≈ 1.5–2 ATR)")
    print(f"Peor momento en contra en 30 min: mediana {ma[len(ma) // 2]:.2f} ATR")
    print("\nCaso por caso (R en ATR antes de costo):")
    print(f"{'día':<11}{'hora':<6}{'tk':<6}{'lado':<5}{'máx a favor':>12}{'máx contra':>11}" + "".join(f"{k[:14]:>16}" for k in REGLAS))
    for c in sorted(casos, key=lambda c: (c["dia"], c["hora"])):
        print(f"{c['dia']:<11}{c['hora']:<6}{c['tk']:<6}{c['lado']:<5}{c['mfe']:12.2f}{c['mae']:11.2f}" + "".join(f"{c[k][0]:+7.2f} {c[k][1][:8]:>8}" for k in REGLAS))


if __name__ == "__main__":
    main()
