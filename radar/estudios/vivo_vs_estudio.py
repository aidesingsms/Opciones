"""¿Por qué el radar en vivo confirmó más señales que el recálculo? Compara la base con el cálculo sobre toda la historia y sobre la ventana de 800 velas."""
import sqlite3
from collections import Counter
import seis_meses as S
R = S.R
conf, D = R.cfg(), S.cargar()
c = sqlite3.connect("file:/opt/opciones/radar/datos/radar.db?mode=ro", uri=True)
V = {(tk, t): dict(zip(("dia", "lado", "estado", "r", "volr", "ext", "obd", "atr", "tipo", "precio"), x)) for tk, t, *x in c.execute(
    "SELECT tk,t_ign,dia,lado,estado,r,volr,ext,obd,atr,tipo,precio FROM senales WHERE dia>='2026-12-14'")}
todo, vent = {}, {}
for tk, m1 in D.items():
    B = R.velas_3m(m1)
    todo.update({(tk, s["t_ign"]): s for s in R.calcular(B, conf, 9e9)[0] if s["dia"] >= "2026-12-14"})
    ix = {x[0]: i for i, x in enumerate(m1)}
    for (t2, t) in V:
        if t2 == tk and t + 300 in ix:                       # lo que se ve justo al cerrar la 2.ª vela, con 800 velas de 1 min
            w = m1[max(0, ix[t + 300] - 799):ix[t + 300] + 1]
            s = next((q for q in R.calcular(R.velas_3m(w), conf, t + 360)[0] if q["t_ign"] == t), None)
            if s:
                vent[(tk, t)] = s
S_ = lambda x: x is not None and x["tipo"] == "SEÑAL" and x["estado"] == "CONFIRMADA"       # noqa: E731
viv = {k: v for k, v in V.items() if S_(v)}
est = {k for k, s in todo.items() if S_(s)}
print("confirmadas en vivo", len(viv), "· en el estudio", len(est), "· en las dos", len(est & set(viv)), "· solo estudio", len(est - set(viv)))
print("de las de vivo, el cálculo con ventana de 800 también las da:", sum(S_(vent.get(k)) for k in viv))
print("de vivo que no están en el estudio, qué dice el estudio:", Counter((todo[k]["tipo"], todo[k]["estado"]) if k in todo else "no aparece" for k in viv if k not in est))
for k, v in sorted(viv.items(), key=lambda x: x[0][1]):
    s, w = todo.get(k), vent.get(k)
    f = lambda q: "—" if q is None else f"{q['tipo'][:3]} {q['estado'][:4]} vol {q['volr']:.2f} ext {q['ext']:.2f} ob {q['obd']:.1f}"        # noqa: E731
    print(v["dia"], R.hora(k[1]), k[0], v["lado"], f"r {v['r']:+.2f} | vivo vol {v['volr']:.2f} ext {v['ext']:.2f} ob {v['obd']:.1f} | estudio {f(s)} | ventana {f(w)}")
m = lambda L: sum(L) / len(L) if L else 0        # noqa: E731
print("R en vivo (antes de costo): todas", round(m([v["r"] for v in viv.values()]), 2), "· también en estudio", round(m([v["r"] for k, v in viv.items() if k in est]), 2), "· solo en vivo", round(m([v["r"] for k, v in viv.items() if k not in est]), 2))
