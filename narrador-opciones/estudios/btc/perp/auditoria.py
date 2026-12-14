"""Auditoría de la estrategia confluencia antes de la sombra. Uso: python auditoria.py velas_1h.csv [ETIQUETA]"""
import random
import sys
import numpy as np
import pandas as pd
import confluencia_v2 as V

h1 = V.cargar_1h(sys.argv[1]); et = sys.argv[2] if len(sys.argv) > 2 else "BTC"
df = V.preparar(h1)
L = lambda n, **k: print(V.linea(n, V.metricas(*V.correr(df, h1, **k))))
print(f"===== {et}: {df.timestamp.iloc[250]:%Y-%m-%d} a {df.timestamp.iloc[-1]:%Y-%m-%d} =====")
print("\n-- 1. Orden real dentro de la vela y costos --")
L("como el original (maker, sin funding)", taker=0.0002, slip=0, funding_8h=0)
L("realista (taker+desliz. en stops, funding)")
L("estrés: desliz. 0.10 %, taker 0.06 %", slip=0.001, taker=0.0006)
tr, cu = V.correr(df, h1); base = V.metricas(tr, cu); T = pd.DataFrame(tr)
print("\n-- 2. Control al azar (misma señal, dirección al azar, costos realistas, 30 semillas) --")
az = sorted(V.metricas(*V.correr(df, h1, azar=random.Random(s)))["total"] for s in range(30))
print(f"base {base['total']:+.1f}% · azar mediana {az[15]:+.1f}% · p90 {az[27]:+.1f}% · azar ≥ base en {sum(x >= base['total'] for x in az) / 30 * 100:.0f}%")
print("\n-- 3. Inicio de la vela de 4 h desplazado (0 h es el estándar UTC) --")
for off in (1, 2, 3):
    d2 = V.preparar(h1, off); print(V.linea(f"desfase {off} h", V.metricas(*V.correr(d2, h1))))
print("\n-- 4. Qué aporta cada pieza --")
L("solo TENDENCIA", regimenes=("TREND",))
L("solo RANGO", regimenes=("RANGE",))
L("sin filtro macro EMA 200 D", macro=False)
L("solo LONG", lados=("LONG",))
L("solo SHORT", lados=("SHORT",))
L("tendencia sin ER (solo ADX ≥ 26)", regimenes=("TREND",)) if False else None
d3 = V.preparar(h1, 0, lambda d: np.where(d["adx"] >= 26, "TREND", "NEUTRAL")); print(V.linea("tendencia solo con ADX ≥ 26 (sin ER)", V.metricas(*V.correr(d3, h1))))
d4 = V.preparar(h1, 0, lambda d: np.where(d["er"] >= 0.35, "TREND", "NEUTRAL")); print(V.linea("tendencia solo con ER ≥ 0.35 (sin ADX)", V.metricas(*V.correr(d4, h1))))
d5 = V.preparar(h1, 0, lambda d: np.full(len(d), "TREND")); print(V.linea("señal de tendencia siempre (sin régimen)", V.metricas(*V.correr(d5, h1))))
print("\n-- 5. Años y rachas (realista) --")
T["anio"] = pd.to_datetime(T["exit"]).dt.year
print(T.groupby("anio").agg(ops=("r", "size"), R=("r", "sum"), R_medio=("r", "mean"), gana=("pnl", lambda x: (x > 0).mean() * 100)).round(2).to_string())
perd = (T["pnl"] <= 0).astype(int); racha = (perd.groupby((perd != perd.shift()).cumsum()).cumsum() * perd).max()
eq = pd.Series([v for _, v in cu], index=[t for t, _ in cu]); bajo = eq < eq.cummax(); g = (bajo != bajo.shift()).cumsum()
dur = max((grp.index[-1] - grp.index[0]).days for _, grp in eq[bajo].groupby(g[bajo])) if bajo.any() else 0
print(f"peor racha de pérdidas seguidas: {racha} · período más largo bajo el máximo: {dur} días")
print(f"salidas: {T['motivo'].value_counts().to_dict()} · con parcial {T['half'].mean() * 100:.0f}%")
print("\n-- 6. Monte Carlo (5,000 órdenes al azar de las mismas operaciones, en R; riesgo 1.5 %) --")
rng = np.random.default_rng(1); R = T["r"].to_numpy(); dds, fin = [], []
for _ in range(5000):
    x = rng.choice(R, size=len(R), replace=True); e = np.cumprod(1 + 0.015 * x); dds.append((e / np.maximum.accumulate(e) - 1).min() * 100); fin.append((e[-1] - 1) * 100)
dds, fin = np.array(dds), np.array(fin)
print(f"caída máx: mediana {np.median(dds):.1f}% · peor 5 % {np.percentile(dds, 5):.1f}% · peor 1 % {np.percentile(dds, 1):.1f}%")
print(f"resultado total: mediana {np.median(fin):+.0f}% · peor 5 % {np.percentile(fin, 5):+.0f}% · prob. de terminar perdiendo {(fin < 0).mean() * 100:.1f}%")
n52 = 52; f1 = np.array([(np.prod(1 + 0.015 * rng.choice(R, n52)) - 1) * 100 for _ in range(5000)])
print(f"un año (~52 operaciones): mediana {np.median(f1):+.1f}% · prob. de año perdedor {(f1 < 0).mean() * 100:.0f}% · peor 5 % {np.percentile(f1, 5):+.1f}%")
