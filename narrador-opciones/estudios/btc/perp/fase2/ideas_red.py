"""26-dic: ideas publicadas en la red para BTC, probadas en el perpetuo de Kalshi. Una sola versión de cada una, fijada antes de ver resultados.
Datos: 1 h Coinbase oct-2021 a dic-2026 (UTC). Costo por lado: tomando 12+3 pb · con límite 2 pb (optimista: supone que siempre se llena).
Funding 1 pb/8 h (LONG paga, SHORT cobra). Posición decidida con datos cerrados y aplicada a la vela siguiente."""
import sys
import numpy as np, pandas as pd
def cargar(r):
    d = pd.read_csv(r); d.index = pd.to_datetime(d.t, unit="s", utc=True); d = d.resample("1h").agg({"o": "first", "h": "max", "l": "min", "c": "last"}).ffill()
    return d
def reglas(d):
    c, i = d.c, d.index; r = c.pct_change(); et = i.tz_convert("America/New_York"); S = {}
    p = lambda m: pd.Series(np.where(m, 1.0, 0.0), i)                       # posición DURANTE la vela que empieza en i
    S["1 Horas 21–23 UTC, LONG"] = p((i.hour == 21) | (i.hour == 22))
    dia = c.resample("1D").last().dropna(); mx, mn = dia.rolling(10).max(), dia.rolling(10).min()
    al_dia = lambda s: s.shift(1).reindex(i, method="ffill").fillna(0).astype(float)   # se decide al cierre UTC y dura el día siguiente
    S["2 Máximo de 10 días, LONG 1 día"] = al_dia((dia >= mx).astype(float))
    S["3 Mínimo de 10 días, LONG 1 día"] = al_dia((dia <= mn).astype(float))
    S["4 Bolsa de EE. UU. cerrada, LONG"] = p((et.weekday < 5) & ((et.hour >= 16) | (et.hour < 9)) & ~((et.weekday == 0) & (et.hour < 9)) & ~((et.weekday == 4) & (et.hour >= 16)))
    vie = dia[dia.index.weekday == 4]; sem = np.sign(vie / dia.shift(5).reindex(vie.index) - 1)     # viernes contra domingo anterior
    w = pd.Series(np.nan, i); fs = i.weekday >= 5
    S["5 Fin de semana sigue a la semana"] = pd.Series(np.where(fs, sem.reindex(i.normalize() - pd.to_timedelta(np.where(i.weekday == 5, 1, 2), unit="D")).values, 0), i).fillna(0)
    S["6 Viernes 16 h a lunes 9 h ET, LONG"] = p(((et.weekday == 4) & (et.hour >= 16)) | (et.weekday >= 5) | ((et.weekday == 0) & (et.hour < 9)))
    S["7 Caída ≥ 3 % en 1 h, LONG 24 h"] = (r <= -.03).astype(float).rolling(24).max().shift(1).fillna(0)
    return S
def medir(d, pos, lado):
    r = d.c.pct_change().fillna(0); giro = pos.diff().abs().fillna(pos.abs())
    return pos * r - giro * lado - pos * .0001 / 8, giro
def anual(x): return ((1 + x).prod() ** (8760 / len(x)) - 1) * 100
rng = np.random.default_rng(3)
for act, ruta in (("BTC", sys.argv[1]), ("ETH", sys.argv[2])):
    d = cargar(ruta); d = d[d.index >= "2021-10-09"]; print(f"\n== {act} · {d.index[0]:%Y-%m-%d} a {d.index[-1]:%Y-%m-%d} · mantener {anual(d.c.pct_change().fillna(0)):+.1f} %/año")
    for n, pos in reglas(d).items():
        tk, giro = medir(d, pos, .0015); mk, _ = medir(d, pos, .0002); br, _ = medir(d, pos, 0.0)
        ops = max(giro.sum() / 2, 1); dd = lambda x: ((1 + x).cumprod() / (1 + x).cumprod().cummax() - 1).min() * 100
        D = mk.resample("1D").sum(); t = D.mean() / D.std() * len(D) ** .5; h = len(mk) // 2
        P = pos.values; az = [anual(medir(d, pd.Series(np.roll(P, int(z)), pos.index), .0002)[0]) for z in rng.integers(200, len(P) - 200, 200)]
        yr = " ".join(f"{str(y)[2:]}:{anual(v):+.0f}" for y, v in mk.groupby(mk.index.year) if len(v) > 4000)
        print(f"{n:<36} ops {ops:5.0f} · bruto/op {br.sum()/ops*1e4:+6.1f} pb · %/año límite {anual(mk):+6.1f} · tomando {anual(tk):+6.1f} · caída {dd(mk):4.0f}% · mitades {anual(mk[:h]):+.0f}/{anual(mk[h:]):+.0f} · t {t:+.2f} · gana al azar {np.mean(np.array(az) < anual(mk)):.0%} · {yr}")
# 8: primera media hora predice la última (Shen, Urquhart y Wang), velas de 15 min
d = pd.read_csv("/root/analisis_perp_btc/velas_15m_previas.csv"); d.index = pd.to_datetime(d.t, unit="s", utc=True)
print(f"\n== 8 Primera media hora predice la última · BTC 15 min {d.index[0]:%Y-%m-%d} a {d.index[-1]:%Y-%m-%d}")
for n, tz, a, b in (("día UTC", "UTC", ("00:00", "00:15"), ("23:30", "23:45")), ("sesión EE. UU.", "America/New_York", ("09:30", "09:45"), ("15:30", "15:45"))):
    x = d.copy(); x.index = x.index.tz_convert(tz); hh = x.index.strftime("%H:%M"); x["d"] = x.index.date
    g = lambda q: x[hh == q[1]].set_index("d").c / x[hh == q[0]].set_index("d").o - 1
    s, f = g(a), g(b); v = (np.sign(s) * f).dropna(); v = v[[pd.Timestamp(k).weekday() < 5 for k in v.index]] if tz != "UTC" else v
    print(f"   {n:<16} n={len(v)} · bruto {v.mean()*1e4:+.2f} pb/op (t {v.mean()/v.std()*len(v)**.5:+.2f}) · cuesta 4 pb con límite, 30 pb tomando")
