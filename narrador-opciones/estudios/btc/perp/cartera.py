"""Estrategia 3: confluencia (original y candidato C) en BTC, ETH y SOL con el capital repartido en partes iguales
(reequilibrio diario aproximado). Costos realistas, desfase 0 h y desfase 2 h para ver estabilidad."""
import numpy as np
import pandas as pd
import confluencia_v2 as V

er = lambda d: np.where(d["er"] >= 0.35, "TREND", "NEUTRAL")
activos = {"BTC": "velas_1h.csv", "ETH": "velas_1h_eth.csv", "SOL": "velas_1h_sol.csv"}
H = {k: V.cargar_1h(v) for k, v in activos.items()}
for nombre, fn, kw in (("original", None, {}), ("C (solo tendencia, ER)", er, {"regimenes": ("TREND",)})):
    for off in (0, 2):
        rets, filas = {}, []
        for k, h1 in H.items():
            tr, cu = V.correr(V.preparar(h1, off, fn), h1, **kw)
            eq = pd.Series([v for _, v in cu], index=[t for t, _ in cu]).resample("1D").last()
            rets[k] = eq.pct_change()
        R = pd.DataFrame(rets).dropna()
        for combo in (("BTC",), ("BTC", "ETH"), ("BTC", "ETH", "SOL")):
            r = R[list(combo)].mean(axis=1); eq = (1 + r).cumprod()
            anios = (eq.index[-1] - eq.index[0]).days / 365.25
            por = (1 + r).groupby(r.index.year).prod().sub(1).mul(100)
            print(f"{nombre:<24} desfase {off} h · {'+'.join(combo):<11} anual {(eq.iloc[-1] ** (1 / anios) - 1) * 100:+5.1f}% · "
                  f"caída {(eq / eq.cummax() - 1).min() * 100:6.1f}% · Sharpe {r.mean() / r.std() * np.sqrt(365):.2f} · "
                  + " ".join(f"{a}:{v:+.0f}%" for a, v in por.items()))
    print("corr. diaria de resultados (original):" if fn is None else "", R.corr().round(2).to_dict() if fn is None else "")
