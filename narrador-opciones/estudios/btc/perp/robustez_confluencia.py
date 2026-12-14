"""Robustez: parámetros vecinos, año por año y control al azar con 50 semillas (Coinbase 4h, nov-2021 a dic-2026)."""
import random
import pandas as pd
import confluencia as C

h = pd.read_csv("velas_1h.csv"); h["timestamp"] = pd.to_datetime(h["t"], unit="s", utc=True); h = h.set_index("timestamp")
agg = {"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}
ren = {"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"}
a = lambda r: h.resample(r).agg(agg).dropna().reset_index().rename(columns=ren)
df = C.compute_indicators(a("4h"), a("1D"))

base = C.run_backtest(df, "full", 0.0002, True)
print(f"BASE completo: ops {base['total_trades']} · retorno {base['total_return_pct']:+.1f}% · caída {base['max_drawdown_pct']:.1f}% · PF {base['profit_factor']} · Sharpe {base['sharpe']}")
az = sorted(C.run_backtest(df, "full", 0.0002, True, azar=random.Random(s))["total_return_pct"] for s in range(50))
pct = sum(1 for x in az if x >= base["total_return_pct"]) / len(az) * 100
print(f"Azar (50): mediana {az[25]:+.1f}% · p90 {az[45]:+.1f}% · máx {az[-1]:+.1f}% · el azar iguala o supera a la base en {pct:.0f}% de los casos")

t = pd.DataFrame(base["trades"]); t["anio"] = pd.to_datetime(t["exit_time"]).dt.year
print("\nPor año (pnl en $ sobre $10,000 iniciales, interés compuesto):")
print(t.groupby("anio").agg(ops=("pnl", "size"), pnl=("pnl", "sum"), gana=("pnl", lambda x: round((x > 0).mean() * 100))).round(0).to_string())

print("\nParámetros vecinos (retorno total %, caída %):")
for nombre, kw in [("SL 1.25", dict(sl_mult=1.25)), ("SL 1.75", dict(sl_mult=1.75)), ("SL 2.0", dict(sl_mult=2.0)),
                   ("TP1 2.5", dict(tp_mult=2.5)), ("TP1 3.5", dict(tp_mult=3.5)), ("TP1 2.0", dict(tp_mult=2.0)),
                   ("trail 0.75", dict(trail_mult=0.75)), ("trail 1.5", dict(trail_mult=1.5)), ("trail 2.0", dict(trail_mult=2.0)),
                   ("tiempo 3", dict(time_stop_bars=3)), ("tiempo 8", dict(time_stop_bars=8)), ("riesgo 1%", dict(risk_per_trade=0.01))]:
    r = C.run_backtest(df, "full", 0.0002, True, **kw)
    print(f"  {nombre:<11} ops {r['total_trades']:4d} · {r['total_return_pct']:+7.1f}% · caída {r['max_drawdown_pct']:6.1f}% · PF {r.get('profit_factor', 0)}")

for adx in (22, 30):
    d2 = df.copy()
    c = [(d2["adx"] >= adx) & (d2["er"] >= 0.35), (d2["adx"] < adx - 1) & (d2["er"] < 0.32) & (d2["hurst_proxy"] <= 0.52)]
    import numpy as np
    d2["regime"] = np.select(c, ["TREND", "RANGE"], default="NEUTRAL")
    r = C.run_backtest(d2, "full", 0.0002, True)
    print(f"  ADX {adx:<7} ops {r['total_trades']:4d} · {r['total_return_pct']:+7.1f}% · caída {r['max_drawdown_pct']:6.1f}% · PF {r.get('profit_factor', 0)}")
d3 = df.copy(); d3["regime"] = d3["regime"].replace("RANGE", "NEUTRAL")
r = C.run_backtest(d3, "full", 0.0002, True)
print(f"  solo TENDENCIA (sin rango) ops {r['total_trades']} · {r['total_return_pct']:+.1f}% · caída {r['max_drawdown_pct']:.1f}% · PF {r.get('profit_factor', 0)}")
