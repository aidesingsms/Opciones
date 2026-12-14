"""1) Carry: long spot + short perpetuo, cobra el funding (Deribit, horario). 2) Contrarian a funding extremo.
Uso: python funding_estrategias.py funding_btc.csv ETIQUETA"""
import sys
import numpy as np
import pandas as pd

f = pd.read_csv(sys.argv[1]); et = sys.argv[2]
f["t"] = pd.to_datetime(f["ts"], unit="s", utc=True); f = f.set_index("t").sort_index()
CAPITAL_X = 1.2          # capital = nocional × 1.2 (spot completo + 20 % de margen del short)
COSTO_CAMBIO = 0.002     # abrir+cerrar las dos patas (4 órdenes × 0.05 %)
print(f"===== {et}: funding Deribit {f.index[0]:%Y-%m-%d} a {f.index[-1]:%Y-%m-%d} =====")
anual = f["f1h"].resample("YE").sum() * 100
print("Funding cobrado por un short todo el año (% del nocional): " + " · ".join(f"{i.year}: {v:+.1f}%" for i, v in anual.items()))

def carry(filtro):
    d = f["f1h"].resample("1D").sum()
    media7 = d.rolling(7).mean() * 365
    on, pos, ret = False, [], []
    for i, (dia, fd) in enumerate(d.items()):
        r = fd if on else 0.0
        m = media7.iloc[i]
        nuevo = True if not filtro else (on and m > 0) or (not on and m > 0.05)
        if m != m:
            nuevo = False if filtro else True
        if nuevo != on:
            r -= COSTO_CAMBIO / 2
        on = nuevo
        ret.append(r / CAPITAL_X); pos.append(on)
    s = pd.Series(ret, index=d.index)
    eq = (1 + s).cumprod(); dd = (eq / eq.cummax() - 1).min() * 100
    por = (1 + s).groupby(s.index.year).prod().sub(1).mul(100)
    return eq.iloc[-1], dd, por, np.mean(pos) * 100

for nombre, filtro in (("C0 siempre dentro", False), ("C1 solo si funding 7 d > 5 %/año (sale si < 0)", True)):
    fin, dd, por, act = carry(filtro)
    anios = (f.index[-1] - f.index[0]).days / 365.25
    print(f"{nombre:<46} anual {(fin ** (1 / anios) - 1) * 100:+5.1f}% sobre el capital · caída {dd:5.1f}% · dentro {act:.0f}% del tiempo")
    print(f"{'':<46} " + " · ".join(f"{a}: {v:+.1f}%" for a, v in por.items()))

# 2) contrarian: funding promedio 3 días en el 5 % más alto/bajo del último año → rendimiento posterior
d = f.resample("1D").agg({"f1h": "sum", "px": "last"})
d["f3"] = d["f1h"].rolling(3).mean()
d["p_hi"] = d["f3"].rolling(365, min_periods=180).quantile(0.95).shift(1)
d["p_lo"] = d["f3"].rolling(365, min_periods=180).quantile(0.05).shift(1)
for n in (1, 3, 7, 14):
    d[f"r{n}"] = (d["px"].shift(-n) / d["px"] - 1) * 100
alto = d["f3"] > d["p_hi"]; bajo = d["f3"] < d["p_lo"]
ini_a = alto & ~alto.shift(1, fill_value=False); ini_b = bajo & ~bajo.shift(1, fill_value=False)
print("\nContrarian: rendimiento de BTC/ETH después de un funding extremo (primer día de cada episodio)")
for n in (1, 3, 7, 14):
    base = d[f"r{n}"].mean()
    print(f"  {n:2d} días: normal {base:+.2f}% · tras funding MUY ALTO ({ini_a.sum()} casos) {d.loc[ini_a, f'r{n}'].mean():+.2f}% "
          f"(baja {(d.loc[ini_a, f'r{n}'] < 0).mean() * 100:.0f}%) · tras funding MUY BAJO ({ini_b.sum()} casos) {d.loc[ini_b, f'r{n}'].mean():+.2f}% "
          f"(sube {(d.loc[ini_b, f'r{n}'] > 0).mean() * 100:.0f}%)")
h = len(d) // 2
for nombre, m in (("1.ª mitad", d.index < d.index[h]), ("2.ª mitad", d.index >= d.index[h])):
    print(f"  7 días, {nombre}: tras ALTO {d.loc[ini_a & m, 'r7'].mean():+.2f}% ({(ini_a & m).sum()}) · tras BAJO {d.loc[ini_b & m, 'r7'].mean():+.2f}% ({(ini_b & m).sum()}) · normal {d.loc[m, 'r7'].mean():+.2f}%")
