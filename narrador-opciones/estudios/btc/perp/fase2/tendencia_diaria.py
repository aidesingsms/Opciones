"""26-dic: tendencia de varios días en BTC con costos del perpetuo de Kalshi. Reglas fijadas ANTES de ver resultados.
D  = conjunto Donchian (5,10,20,30,60,90,150 d): entra al cerrar en el máximo de N días, sale bajo un stop que sube con la mitad del canal.
M  = conjunto de momentum: promedio de sign(retorno) de 20, 60 y 120 días.
Tamaño: volatilidad objetivo 25 % anual, máximo 1.5x. Señal al cierre diario UTC, se aplica al día siguiente. Solo cambia si el ajuste > 10 % del capital.
Costos: taker 12 pb + 3 pb de deslizamiento por lado; funding 1 pb cada 8 h (lo paga el LONG, lo cobra el SHORT). ETH = validación sin tocar nada."""
import sys
import numpy as np, pandas as pd
RUTAS = {"BTC": sys.argv[1], "ETH": sys.argv[2]}
VOL, TOPE, UMBRAL, FUND_DIA = 0.25, 1.5, 0.10, 0.0003
rng = np.random.default_rng(7)

def diario(r):
    d = pd.read_csv(r); d.index = pd.to_datetime(d.t, unit="s", utc=True)
    x = d.resample("1D").agg({"o": "first", "h": "max", "l": "min", "c": "last"}).dropna()
    return x.iloc[:-1]                                   # el día de hoy está incompleto

def donchian(c, n):
    c = c.values; pos = np.zeros(len(c)); p = 0; stop = 0
    for i in range(n, len(c)):
        v = c[i - n + 1:i + 1]; hi, lo = v.max(), v.min(); mid = (hi + lo) / 2
        if p == 1:
            stop = max(stop, mid); p = 0 if c[i] < stop else 1
        elif p == -1:
            stop = min(stop, mid); p = 0 if c[i] > stop else -1
        if p == 0:
            if c[i] >= hi: p, stop = 1, mid
            elif c[i] <= lo: p, stop = -1, mid
        pos[i] = p
    return pos

def senal(x, regla):
    if regla == "D": return pd.Series(np.mean([donchian(x.c, n) for n in (5, 10, 20, 30, 60, 90, 150)], axis=0), x.index)
    if regla == "M": return sum(np.sign(x.c.pct_change(n)) for n in (20, 60, 120)).fillna(0) / 3
    return pd.Series(1.0, x.index)                       # mantener LONG con la misma volatilidad

def correr(x, s, costo=0.0015):
    r = x.c.pct_change().fillna(0)
    vol = r.rolling(30).std() * np.sqrt(365)
    obj = (s * (VOL / vol).clip(upper=TOPE)).fillna(0).values
    w = np.zeros(len(x)); a = 0.0
    for i in range(len(x)):
        if abs(obj[i] - a) > UMBRAL or (obj[i] == 0 and a != 0): a = obj[i]
        w[i] = a
    prev = np.r_[0, w[:-1]]
    giro = np.abs(np.diff(np.r_[0, w]))
    neto = prev * r.values - prev * FUND_DIA - giro * costo
    return pd.Series(neto, x.index).iloc[150:], pd.Series(w, x.index).iloc[150:], giro[150:].sum()

def met(n):
    eq = (1 + n).cumprod(); a = len(n) / 365
    return (eq.iloc[-1] ** (1 / a) - 1) * 100, n.mean() / n.std() * np.sqrt(365), (eq / eq.cummax().clip(lower=1) - 1).min() * 100

for act, ruta in RUTAS.items():
    x = diario(ruta); print(f"\n== {act} {x.index[150]:%Y-%m-%d} a {x.index[-1]:%Y-%m-%d}")
    base, _, _ = correr(x, senal(x, "L")); hold = x.c.pct_change().iloc[150:]
    print("  %-22s %%/año %+6.1f  Sharpe %5.2f  caída %6.1f" % (("mantener sin apalancar",) + met(hold)))
    print("  %-22s %%/año %+6.1f  Sharpe %5.2f  caída %6.1f" % (("mantener vol 25 %",) + met(base)))
    for regla in ("D", "M"):
        s0 = senal(x, regla)
        for lado, s in (("LONG y SHORT", s0), ("solo LONG", s0.clip(lower=0)), ("solo SHORT", s0.clip(upper=0))):
            n, w, g = correr(x, s); a, sh, dd = met(n); h = len(n) // 2; k = int(len(n) * .7)
            nm, _, _ = correr(x, s, 0.0002)
            # placebo: la misma señal corrida en el tiempo (conserva duración y mezcla LONG/SHORT)
            pl = [met(correr(x, pd.Series(np.roll(s.values, int(z)), s.index))[0])[1] for z in rng.integers(60, len(s) - 60, 200)]
            top = n.sort_values(ascending=False).iloc[10:]
            yr = " ".join(f"{y}:{((1+v).prod()-1)*100:+.0f}" for y, v in n.groupby(n.index.year))
            print(f"  {regla} {lado:<13} %/año {a:+6.1f} (maker {met(nm)[0]:+5.1f})  Sharpe {sh:5.2f}  caída {dd:6.1f}  mitades {met(n[:h])[0]:+.1f}/{met(n[h:])[0]:+.1f}  últ30% {met(n[k:])[0]:+.1f}"
                  f"  t {n.mean()/n.std()*np.sqrt(len(n)):.2f}  le gana al placebo {np.mean(np.array(pl)<sh):.0%}  sin 10 mejores días {((1+top).prod()**(365/len(n))-1)*100:+.1f}  giro/año {g/(len(n)/365):.0f}x\n      {yr}")
