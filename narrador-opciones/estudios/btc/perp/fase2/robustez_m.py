"""26-dic: robustez de M (momentum 20/60/120 d, LONG y SHORT). No se elige ninguna variante: se mira si las vecinas aguantan."""
import sys, io, contextlib
import numpy as np, pandas as pd
with contextlib.redirect_stdout(io.StringIO()):
    import tendencia_diaria as T
def dia(ruta, h):
    d = pd.read_csv(ruta); d.index = pd.to_datetime(d.t - h * 3600, unit="s", utc=True)   # el día empieza a las h UTC
    return d.resample("1D").agg({"o": "first", "h": "max", "l": "min", "c": "last"}).dropna().iloc[1:-1]
def M(x, L): return sum(np.sign(x.c.pct_change(n)) for n in L).fillna(0) / len(L)
def lin(n): a, s, d = T.met(n); return f"{a:+5.1f} %/año, Sharpe {s:4.2f}, caída {d:5.1f}"
N = {}
for act, r in T.RUTAS.items():
    x = dia(r, 0); n, w, g = T.correr(x, M(x, (20, 60, 120))); N[act] = n
    print(f"\n== {act}\n  base: {lin(n)}")
    for L in ((10, 30, 60), (15, 45, 90), (25, 75, 150), (30, 90, 150), (20,), (60,), (120,)): print(f"  plazos {L}: {lin(T.correr(x, M(x, L))[0])}")
    for h in (4, 8, 12, 16, 20):
        y = dia(r, h); print(f"  corte {h:02d} UTC: {lin(T.correr(y, M(y, (20, 60, 120)))[0])}")
    print("  un día de retraso:", lin(T.correr(x, M(x, (20, 60, 120)).shift(1).fillna(0))[0]))
    print("  doble costo:", lin(T.correr(x, M(x, (20, 60, 120)), 0.003)[0]))
    for k in (3, 10): print(f"  sin los {k} mejores días:", f"{(((1+n.sort_values().iloc[:-k]).prod())**(365/len(n))-1)*100:+.1f} %/año")
    cambios = (w.diff().abs() > 1e-9).sum() / (len(w) / 365); eq = (1 + n).cumprod(); bajo = (eq < eq.cummax()).astype(int)
    print(f"  ajustes/año {cambios:.0f} · racha más larga bajo el máximo {int(bajo.groupby((bajo == 0).cumsum()).sum().max())} días · tamaño medio {w.abs().mean():.2f}x · ahora: señal {M(x,(20,60,120)).iloc[-1]:+.2f}, tamaño {w.iloc[-1]:+.2f}x (cierre {x.index[-1]:%d-%b} {x.c.iloc[-1]:.0f})")
P = pd.concat(N, axis=1).dropna().mean(axis=1)
print("\nBTC+ETH mitad y mitad:", lin(P), "· t", round(P.mean() / P.std() * np.sqrt(len(P)), 2), "· correlación", round(pd.concat(N, axis=1).corr().iloc[0, 1], 2))
print("  por año:", " ".join(f"{y}:{((1+v).prod()-1)*100:+.0f}" for y, v in P.groupby(P.index.year)))
b = N["BTC"].values; rng = np.random.default_rng(1); B = 20; R = []; C = []
for _ in range(3000):
    i = (rng.integers(0, len(b) - B, 365 // B + 1)[:, None] + np.arange(B)).ravel()[:365]; e = np.cumprod(1 + b[i]); R.append(e[-1] - 1); C.append((e / np.maximum.accumulate(np.r_[1, e])[1:] - 1).min())
print(f"BTC, un año cualquiera (remuestreo): {np.mean(np.array(R)<0):.0%} de años perdedores · mediana {np.median(R):+.0%} · peor 5 % {np.quantile(R,.05):+.0%} · caída peor 5 % {np.quantile(C,.05):.0%}")
