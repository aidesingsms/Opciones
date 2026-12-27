"""Tendencia lenta repartida entre los perpetuos de Kalshi (27-dic-2026). Solo lectura, sin ordenes. Reglas fijadas ANTES de ver resultados.
Senal: promedio de sign(retorno) a 20, 60 y 120 dias habiles (la regla M del 26-dic, sin cambios). Se decide al cierre y se aplica al dia siguiente.
Peso: volatilidad inversa por activo, mismo riesgo por clase, cartera a 10 % de volatilidad anual, nocional total <= 3x.
Se ajusta un activo solo si su peso cambia > 25 % de su tamano normal. Costo por lado: taker 12 + 3 pb (cripto y energia 12 + 6).
Financiamiento: retorno en exceso de la letra del Tesoro (LONG la paga, SHORT la cobra); estres: LONG paga 3 %/ano mas y SHORT no cobra nada.
Historia: ETF equivalentes en Yahoo (el perpetuo de Kalshi existe desde 2026)."""
import sys
import numpy as np, pandas as pd
CLASES = {"metales": ["GLD", "SLV", "CPER", "PPLT", "PALL"], "energia": ["USO", "BNO", "UNG", "UGA"], "indices": ["SPY", "QQQ", "IWM"],
          "divisas": ["FXE", "FXB", "FXF", "FXA", "FXY", "FXC"], "cripto": ["BTC-USD", "ETH-USD"]}
PLAZOS, VOL_OBJ, TOPE, UMBRAL, ANO = (20, 60, 120), 0.10, 3.0, 0.25, 252
rng = np.random.default_rng(7)


def leer(carpeta, s):
    x = pd.read_csv(f"{carpeta}/{s}.csv", header=None, names=["t", "p"])
    return pd.Series(x.p.values, pd.to_datetime(x.t, unit="s")).groupby(level=0).last()


def datos(carpeta, clases):
    cal = leer(carpeta, "SPY").index
    P = pd.DataFrame({s: leer(carpeta, s).reindex(cal, method="ffill", limit=5) for l in clases.values() for s in l})
    rf = leer(carpeta, "IRX").reindex(cal, method="ffill").bfill() / 100 / ANO
    return P, rf


def senal(P, plazos=PLAZOS):
    return sum(np.sign(P / P.shift(n) - 1) for n in plazos) / len(plazos)


def correr(P, rf, S, clases, mult_costo=1.0, estres=False, retraso=0):
    R = P.pct_change(fill_method=None)
    vol = R.rolling(60).std() * ANO ** .5
    hay = S.notna() & vol.notna() & (vol > 0)
    inv = (1 / vol).where(hay)
    base = pd.DataFrame(0.0, P.index, P.columns)
    activas = sum(hay[l].any(axis=1).astype(int) for l in clases.values()).clip(lower=1)
    for l in clases.values():
        base[l] = inv[l].div(hay[l].sum(axis=1).clip(lower=1), axis=0).div(activas, axis=0).fillna(0)
    crudo = (base * S.fillna(0)).shift(retraso).fillna(0)
    pr = (crudo.shift(1) * R.fillna(0)).sum(axis=1)                     # volatilidad de la cartera sin escalar, solo pasado
    esc = (VOL_OBJ / (pr.rolling(120).std() * ANO ** .5)).replace(np.inf, np.nan).fillna(0)
    obj, tam = crudo.mul(esc, axis=0), base.mul(esc, axis=0).values
    obj = obj.mul((TOPE / obj.abs().sum(axis=1).replace(0, np.nan)).clip(upper=1).fillna(1), axis=0).values
    W, a = np.zeros_like(obj), np.zeros(obj.shape[1])
    for i in range(len(obj)):
        cambia = (np.abs(obj[i] - a) > UMBRAL * tam[i]) | ((obj[i] == 0) & (a != 0))
        a = np.where(cambia, obj[i], a)
        W[i] = a
    prev = np.vstack([np.zeros(W.shape[1]), W[:-1]])
    costo = np.array([18 if c in clases.get("cripto", []) + clases.get("energia", []) else 15 for c in P.columns]) / 1e4 * mult_costo
    fin = prev * rf.values[:, None]
    if estres:
        fin = np.where(prev > 0, prev * (rf.values[:, None] + 0.03 / ANO), 0)
    G = prev * R.fillna(0).values - fin
    C = np.abs(np.diff(np.vstack([np.zeros(W.shape[1]), W]), axis=0)) * costo
    n = pd.DataFrame(G - C, P.index, P.columns)
    ini = np.argmax(np.abs(prev).sum(axis=1) > 0)
    return n.iloc[ini:], pd.DataFrame(W, P.index, P.columns).iloc[ini:], C[ini:].sum(axis=1)


def met(n):
    eq = (1 + n).cumprod()
    return (eq.iloc[-1] ** (ANO / len(n)) - 1) * 100, n.mean() / n.std() * ANO ** .5, (eq / eq.cummax().clip(lower=1) - 1).min() * 100, n.mean() / n.std() * len(n) ** .5


def fila(nom, n):
    a, s, d, t = met(n)
    h = len(n) // 2
    print(f"{nom:44s} %/ano {a:+5.1f} Sharpe {s:+.2f} caida {d:6.1f} t {t:+.1f} | mitades Sharpe {met(n[:h])[1]:+.2f}/{met(n[h:])[1]:+.2f} | desde 2022 {met(n['2022':])[0]:+.1f}%")


def main():
    c = sys.argv[1]
    macro = {k: v for k, v in CLASES.items() if k != "cripto"}
    for nom, cl in (("MACRO (18 mercados)", macro), ("TODO (18 + BTC y ETH)", CLASES)):
        P, rf = datos(c, cl)
        S = senal(P)
        n, W, C = correr(P, rf, S, cl)
        tot = n.sum(axis=1)
        print(f"\n=== {nom}: {tot.index[0].date()} a {tot.index[-1].date()} | costo {C.mean()*ANO*100:.1f} %/ano | nocional medio {W.abs().sum(axis=1).mean():.1f}x")
        fila("REGLA 20/60/120", tot)
        print("   por ano:", " ".join(f"{y%100:02d}:{((1+v).prod()-1)*100:+.0f}" for y, v in tot.groupby(tot.index.year)))
        print("   aporte %/ano por clase:", {k: round(n[l].sum(axis=1).mean() * ANO * 100, 1) for k, l in cl.items()})
        print("   activos con aporte > 0:", int((n.sum() > 0).sum()), "de", n.shape[1])
        pl = [met(correr(P, rf, pd.DataFrame(np.roll(S.values, int(z), axis=0), S.index, S.columns).where(S.notna()), cl)[0].sum(axis=1))[1] for z in rng.integers(250, len(S) - 250, 60)]
        print(f"   le gana al placebo (senal corrida en el tiempo): {np.mean(np.array(pl) < met(tot)[1]):.0%}; Sharpe placebo mediano {np.median(pl):+.2f}")
        for e, k in (("doble costo", dict(mult_costo=2)), ("sin costo", dict(mult_costo=0)), ("financiamiento con estres", dict(estres=True)), ("un dia de retraso", dict(retraso=1))):
            fila("  " + e, correr(P, rf, S, cl, **k)[0].sum(axis=1))
        for pz in ((10, 30, 60), (40, 120, 240), (60,), (120,), (250,)):
            fila(f"  vecino {pz}", correr(P, rf, senal(P, pz), cl)[0].sum(axis=1))
        fila("  solo LONG", correr(P, rf, S.clip(lower=0), cl)[0].sum(axis=1))
        fila("  siempre LONG (sin senal)", correr(P, rf, S.notna().astype(float).where(S.notna()), cl)[0].sum(axis=1))
        sp = P["SPY"].pct_change(fill_method=None).reindex(tot.index)
        print("   correlacion con SPY", round(tot.corr(sp), 2), "| peor mes", round(tot.resample("ME").sum().min() * 100, 1), "% | meses positivos", round((tot.resample('ME').sum() > 0).mean() * 100), "%")
        an = tot.values
        b = [np.prod(1 + np.concatenate([an[j:j + 21] for j in rng.integers(0, len(an) - 21, 12)])) - 1 for _ in range(4000)]
        print(f"   probabilidad de ano perdedor {np.mean(np.array(b) < 0):.0%}, peor 5 % {np.quantile(b, .05)*100:+.1f} %")


if __name__ == "__main__":
    main()
