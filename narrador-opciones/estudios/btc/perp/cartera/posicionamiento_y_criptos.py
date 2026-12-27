"""(1) Posicionamiento de futuros BTC (interes abierto, largos/cortos, agresor) contra el retorno siguiente.
(2) Criptos fuertes contra debiles, semanal. OJO: las monedas son las que hoy existen en Kalshi (sesgo de supervivencia, infla el resultado)."""
import glob, sys, zipfile
import numpy as np, pandas as pd


def main():
    y, m = sys.argv[1:3]
    f = []
    for z in sorted(glob.glob(m + "/*.zip")):
        with zipfile.ZipFile(z) as q, q.open(q.namelist()[0]) as h:
            f.append(pd.read_csv(h))
    d = pd.concat(f)
    d.index = pd.to_datetime(d.create_time)
    x = d.sort_index().drop(columns=["create_time", "symbol"]).astype(float).resample("1D").last()
    leer = lambda s: (lambda a: pd.Series(a.p.values, pd.to_datetime(a.t, unit="s")).groupby(level=0).last())(pd.read_csv(f"{y}/{s}.csv", header=None, names=["t", "p"]))
    p = leer("BTC-USD").reindex(x.index)
    z = lambda s, n=30: (s - s.rolling(n).mean()) / s.rolling(n).std()
    oi, lr = x.sum_open_interest, np.log(x.count_long_short_ratio)
    F = {"OI cambio 1d": z(oi.pct_change(fill_method=None)), "OI cambio 7d": z(oi.pct_change(7, fill_method=None)),
         "cuentas largas/cortas": z(lr), "largas/cortas cambio 1d": z(lr.diff()), "grandes: posicion": z(np.log(x.sum_toptrader_long_short_ratio)),
         "grandes menos publico": z(np.log(x.sum_toptrader_long_short_ratio) - lr), "agresor compra/venta": z(np.log(x.sum_taker_long_short_vol_ratio)),
         "OI sube x direccion precio 7d": z(oi.pct_change(7, fill_method=None)).clip(lower=0) * np.sign(p.pct_change(7, fill_method=None))}
    print("BTC", x.index[0].date(), x.index[-1].date(), "| pb medios del dia(s) siguiente(s): senal > +1 menos senal < -1; t con bloques sin traslape")
    for n, s in F.items():
        out = []
        for h in (1, 3, 7):
            r = (p.shift(-h) / p - 1) * 1e4
            g = pd.DataFrame({"s": s, "r": r}).dropna().iloc[::h]
            alto, bajo = g[g.s > 1].r, g[g.s < -1].r
            if len(bajo) < 10:
                bajo = g[g.s <= 0].r
            t = (alto.mean() - bajo.mean()) / (alto.var() / len(alto) + bajo.var() / len(bajo)) ** .5
            k = len(g) // 2
            mit = [q[q.s > 1].r.mean() - q[q.s < (-1 if (g.s < -1).sum() >= 10 else 0)].r.mean() for q in (g[:k], g[k:])]
            out.append(f"{h}d {alto.mean()-bajo.mean():+5.0f} (t {t:+.1f}, mitades {mit[0]:+.0f}/{mit[1]:+.0f}, n {len(alto)}+{len(bajo)})")
        print(f"  {n:32s}", " | ".join(out))
    M = "BTC ETH SOL XRP LTC DOGE BCH LINK ADA AVAX XLM DOT ZEC".split()
    P = pd.DataFrame({s: leer(s + "-USD") for s in M}).loc["2018":]
    R, vol = P.pct_change(fill_method=None), P.pct_change(fill_method=None).rolling(30).std() * 365 ** .5
    print("\nCRIPTOS: 3 mas fuertes LONG y 3 mas debiles SHORT, cambio semanal, costo 20 pb por lado")
    for L in (7, 14, 28, 60):
        rk = (P / P.shift(L) - 1).where(vol.notna())
        s = (rk.rank(axis=1, ascending=False) <= 3).astype(float) - (rk.rank(axis=1) <= 3).astype(float)
        w = (s * (0.5 / vol).clip(upper=1) / 6).fillna(0)
        w = w[np.arange(len(w)) % 7 == 0].reindex(w.index).ffill().fillna(0)
        n = (w.shift(1) * R).sum(axis=1) - w.diff().abs().sum(axis=1) * .002
        sh = lambda a: a.mean() / a.std() * 365 ** .5
        eq = (1 + n).cumprod()
        print(f"  {L:2d} d: Sharpe {sh(n):+.2f} mitades {sh(n[:len(n)//2]):+.2f}/{sh(n[len(n)//2:]):+.2f} %/ano {(eq.iloc[-1]**(365/len(n))-1)*100:+.1f} caida {(eq/eq.cummax()-1).min()*100:.0f}")


if __name__ == "__main__":
    main()
