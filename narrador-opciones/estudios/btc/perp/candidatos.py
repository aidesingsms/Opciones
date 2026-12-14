"""Compara la original con cambios candidatos, promediando los 4 desfases de la vela de 4 h. Uso: python candidatos.py velas.csv"""
import sys
import numpy as np
import confluencia_v2 as V

h1 = V.cargar_1h(sys.argv[1])
er = lambda d: np.where(d["er"] >= 0.35, "TREND", "NEUTRAL")
CAND = [("A. original (tendencia + rango)", None, {}),
        ("B. solo tendencia", None, {"regimenes": ("TREND",)}),
        ("C. solo tendencia, régimen solo ER", er, {"regimenes": ("TREND",)}),
        ("D. solo tendencia, solo LONG", None, {"regimenes": ("TREND",), "lados": ("LONG",)}),
        ("E. original con riesgo 1 %", None, {"risk": 0.01})]
dfs = {}
for nombre, fn, kw in CAND:
    res = []
    for off in range(4):
        k = (off, fn is not None)
        if k not in dfs:
            dfs[k] = V.preparar(h1, off, fn)
        res.append(V.metricas(*V.correr(dfs[k], h1, **kw)))
    an = [r["anual"] for r in res]; dd = [r["dd"] for r in res]
    print(f"{nombre:<38} anual por desfase {' '.join(f'{x:+5.1f}%' for x in an)} · media {np.mean(an):+5.1f}% · "
          f"peor caída {min(dd):6.1f}% · R medio {np.mean([r['r_medio'] for r in res]):+.2f} · ops/año ≈{res[0]['ops'] / 5.1:.0f}")
