"""26-dic: ventajas de segundos en KXBTCPERP (grabador pm-perp). 1) ¿Coinbase/BRTI adelantan al perpetuo?
2) órdenes límite: qué queda tras llenarse. Costos nivel 0: maker 2 pb, taker 12 pb por lado. Llenado conservador: el otro lado
del libro tiene que cruzar nuestro precio."""
import glob, sys
import numpy as np, pandas as pd
D = []
for f in sorted(glob.glob(sys.argv[1] + "/*.csv.gz")):
    try: D.append(pd.read_csv(f))
    except EOFError: print("archivo aún abierto, omitido", f)
x = pd.concat(D).dropna(subset=["k_bid", "k_ask", "cb_bid", "cb_ask", "k_ref"]).drop_duplicates("ts_ms")
x.index = pd.to_datetime(x.ts_ms, unit="ms"); x = x.sort_index()
x = x[["k_bid", "k_ask", "cb_bid", "cb_ask", "k_ref"]].resample("1s").last().ffill(limit=3)
k = np.log((x.k_bid + x.k_ask) / 2); cb = np.log((x.cb_bid + x.cb_ask) / 2)
print("segundos", len(x), "válidos", f"{k.notna().mean():.0%}", "spread mediano pb", round(((x.k_ask - x.k_bid) / x.k_bid * 1e4).median(), 2))
dia = x.index.date
S = {"Coinbase − perp (desvío vs media 5 min)": (cb - k) - (cb - k).rolling(300).mean(),
     "BRTI − perp (desvío vs media 5 min)": (np.log(x.k_ref) - k) - (np.log(x.k_ref) - k).rolling(300).mean(),
     "Coinbase últimos 5 s": cb.diff(5), "Coinbase últimos 60 s": cb.diff(60), "perp últimos 60 s": k.diff(60)}
print("\n1) movimiento medio del perp a favor (pb) cuando la señal está en su 0.1 % / 1 % más extremo · hace falta > 24 tomando, > 4 con límite")
for n, s in S.items():
    for q in (0.999, 0.99):
        m = s.abs() >= s.abs().quantile(q); out = []
        for h in (1, 5, 15, 60, 300, 900):
            f = (k.shift(-h) - k) * np.sign(s) * 1e4; v = f[m].dropna(); dd = v.groupby(v.index.date).mean()
            out.append(f"{h}s {v.mean():+.2f} ({(dd > 0).sum()}/{len(dd)}d)")
        print(f"  {n:<42} {(1-q)*100:.1f}%  señal {s.abs()[m].mean()*1e4:.1f} pb | " + " · ".join(out))
print("\n2) orden límite al mejor precio, espera 30 s; resultado bruto contra el precio medio (pb), antes de comisión de 2 pb por lado")
kb, ka = x.k_bid, x.k_ask
minask = ka[::-1].rolling(30).min()[::-1].shift(-1); maxbid = kb[::-1].rolling(30).max()[::-1].shift(-1)
sig = S["Coinbase − perp (desvío vs media 5 min)"]; u = sig.abs().quantile(.99)
for n, L, C in (("siempre", sig.notna(), sig.notna()), ("solo con Coinbase a favor (1 % extremo)", sig >= u, sig <= -u)):
    for h in (60, 300, 900):
        lo = (L & (minask <= kb)); sh = (C & (maxbid >= ka))
        a = ((k.shift(-h) - np.log(kb)) * 1e4)[lo].dropna(); b = ((np.log(ka) - k.shift(-h)) * 1e4)[sh].dropna(); v = pd.concat([a, b])
        dd = v.groupby(v.index.date).mean()
        print(f"  {n:<42} {h}s: se llena {(lo.sum()+sh.sum())/(L.sum()+C.sum()):.0%} · bruto {v.mean():+.2f} · neto con salida límite {v.mean()-4:+.2f} · días brutos positivos {(dd>0).sum()}/{len(dd)}")
