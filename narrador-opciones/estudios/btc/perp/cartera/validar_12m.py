"""Validacion limpia: tendencia de 12 meses (250 dias), CONGELADA, en mercados no usados antes. Costo ETF 3 pb por lado (x0.2) y 6 pb (x0.4)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from cartera_tendencia import ANO, CLASES, correr, datos, fila, met, senal
NUEVOS = {"bonos": ["TLT", "IEF", "LQD", "HYG", "TIP", "EMB"], "paises": ["EFA", "EEM", "EWJ", "EWG", "EWU", "EWZ", "EWA", "EWC", "FXI", "EWY", "EWW", "INDA"],
          "agricolas": ["DBA", "CORN", "WEAT", "SOYB"], "sectores": ["XLE", "XLF", "XLK", "XLV", "XLU", "XLP", "XLI", "XLB", "VNQ"]}
rng = np.random.default_rng(7)
for nom, cl in (("NUEVOS (31 mercados sin tocar)", NUEVOS), ("USADOS (18 + BTC, ETH)", CLASES), ("JUNTOS", {**NUEVOS, **CLASES})):
    P, rf = datos(sys.argv[1], cl)
    S = senal(P, (250,))
    n, W, C = correr(P, rf, S, cl, mult_costo=.2)
    t = n.sum(axis=1)
    print(f"\n=== {nom} {t.index[0].date()} a {t.index[-1].date()} | costo {C.mean()*ANO*100:.1f} %/ano | nocional {W.abs().sum(axis=1).mean():.1f}x")
    fila("12 meses LONG y SHORT", t)
    fila("  costo 6 pb", correr(P, rf, S, cl, mult_costo=.4)[0].sum(axis=1))
    fila("  financiamiento con estres", correr(P, rf, S, cl, mult_costo=.2, estres=True)[0].sum(axis=1))
    fila("  un dia de retraso", correr(P, rf, S, cl, mult_costo=.2, retraso=1)[0].sum(axis=1))
    fila("  solo LONG (o en efectivo)", correr(P, rf, S.clip(lower=0), cl, mult_costo=.2)[0].sum(axis=1))
    L = correr(P, rf, S.notna().astype(float).where(S.notna()), cl, mult_costo=.2)[0].sum(axis=1)
    fila("  siempre LONG (sin senal)", L)
    pl = [met(correr(P, rf, pd.DataFrame(np.roll(S.values, int(z), axis=0), S.index, S.columns).where(S.notna()), cl, mult_costo=.2)[0].sum(axis=1))[1] for z in rng.integers(250, len(S) - 250, 60)]
    print(f"  le gana al placebo {np.mean(np.array(pl) < met(t)[1]):.0%}")
    print(f"  sin los 10 mejores dias: {met(t.sort_values().iloc[:-10])[0]:+.1f} %/ano")
    print("  por ano:", " ".join(f"{y%100:02d}:{((1+v).prod()-1)*100:+.0f}" for y, v in t.groupby(t.index.year)))
sp = P["SPY"].pct_change(fill_method=None).fillna(0) - rf
fila("\nSPY en exceso de la letra del Tesoro", sp.loc[t.index[0]:])
