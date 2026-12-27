"""Reproduce el radar en vivo: en cada cierre de 3 min recalcula con las últimas 800 velas de 1 min y anota CUÁNDO aparece cada señal."""
import sqlite3
import seis_meses as S
R = S.R
conf, D = R.cfg(), S.cargar()
c = sqlite3.connect("file:/opt/opciones/radar/datos/radar.db?mode=ro", uri=True)
V = {(tk, t): r for tk, t, r in c.execute("SELECT tk,t_ign,r FROM senales WHERE tipo='SEÑAL' AND estado='CONFIRMADA' AND dia>='2026-12-14'")}
primera, valores = {}, {}
for tk, m1 in D.items():
    ini = next(i for i, x in enumerate(m1) if x[0] >= 1797258600)                 # 14-dic 9:30 ET
    for e in range(ini + 2, len(m1), 3):
        w = m1[max(0, e - 799):e + 1]
        for s in R.calcular(R.velas_3m(w), conf, w[-1][0] + 60)[0]:
            if s["tipo"] == "SEÑAL" and s["estado"] == "CONFIRMADA" and s["dia"] >= "2026-12-14":
                k = (tk, s["t_ign"])
                primera.setdefault(k, w[-1][0] + 60 - (s["t_conf"] + 180))
                valores.setdefault(k, set()).add(round(s["atr"], 4))
a_t = {k for k, v in primera.items() if v <= 180}
tarde = {k: v for k, v in primera.items() if v > 180}
print("reproducción: a tiempo", len(a_t), "· tardías", len(tarde))
print("en la base:", len(V), "· a tiempo", len(a_t & set(V)), "· tardías", len(set(tarde) & set(V)), "· sin explicar", len(set(V) - set(primera)))
for k in sorted(set(tarde) & set(V), key=lambda k: k[1]):
    print(" ", R.datetime.fromtimestamp(k[1], R.ET).strftime("%d-%b %H:%M"), k[0], f"apareció {tarde[k] / 3600:.1f} h después · R {V[k]:+.2f}")
m = lambda L: (len(L), round(sum(L) / len(L), 2) if L else None)       # noqa: E731
print("R a tiempo", m([V[k] for k in V if k in a_t]), "· tardías", m([V[k] for k in V if k in tarde]))
print("señales a tiempo cuyo ATR cambió al recalcular:", sum(len(valores[k]) > 1 for k in a_t))
