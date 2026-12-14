"""1) Prueba original (Binance.US 4h desde 2025-08-11). 2) Mismas reglas en oct-2021 a ago-2025 (Coinbase 1h → 4h/1d),
período que la prueba original no ve. 3) Control: mismas señales con dirección al azar (10 semillas)."""
import random
import pandas as pd
import confluencia as C

def resumen(nombre, r):
    print(f"{nombre:<46} ops {r['total_trades']:4d} · gana {r.get('win_rate', 0):5.1f}% · PF {r.get('profit_factor', 0):5.2f} · "
          f"retorno {r['total_return_pct']:+7.1f}% · caída {r['max_drawdown_pct']:6.1f}% · Sharpe {r.get('sharpe', 0):+.2f}"
          f" · long {r.get('long', {}).get('pnl', 0):+.0f} short {r.get('short', {}).get('pnl', 0):+.0f}"
          f" · tendencia {r.get('trend', {}).get('pnl', 0):+.0f} rango {r.get('range', {}).get('pnl', 0):+.0f}")

def bloque(df, titulo):
    bh = (df.iloc[-1]["close"] / df.iloc[250]["close"] - 1) * 100
    print(f"\n=== {titulo}: {df.iloc[250]['timestamp']:%Y-%m-%d} a {df.iloc[-1]['timestamp']:%Y-%m-%d} · comprar y mantener {bh:+.1f}% ===")
    resumen("Confluencia + Régimen + Macro (maker 0.02%)", C.run_backtest(df, "full", 0.0002, True))
    resumen("Confluencia + Régimen + Macro (taker 0.05%)", C.run_backtest(df, "full", 0.0005, True))
    resumen("Confluencia sin Macro (maker)", C.run_backtest(df, "full", 0.0002, False))
    resumen("Cruce SMA 20 (taker)", C.run_backtest(df, "sma20", 0.0005, False))
    az = [C.run_backtest(df, "full", 0.0002, True, azar=random.Random(s))["total_return_pct"] for s in range(10)]
    az.sort()
    print(f"{'  control: misma señal, dirección al azar':<46} retorno mediano {az[5]:+.1f}% (rango {az[0]:+.1f}% a {az[-1]:+.1f}%)")

def recortar(df, desde):
    idx = df.index[df["timestamp"] >= pd.Timestamp(desde)].tolist()
    s = max(250, idx[0]) if idx else 250
    return df.iloc[s - 250:].reset_index(drop=True)

# 1) original
df4 = C.fetch_binance_us_klines("BTCUSD", "4h", 3250)
df1 = C.fetch_binance_us_klines("BTCUSD", "1d", 900)
bloque(recortar(C.compute_indicators(df4, df1), "2025-08-11 16:00:00+00:00"), "ORIGINAL Binance.US")

# 2) validación con Coinbase, antes de la ventana original
h = pd.read_csv("velas_1h.csv")
h["timestamp"] = pd.to_datetime(h["t"], unit="s", utc=True)
h = h.set_index("timestamp")
agg = {"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}
def a(regla):
    x = h.resample(regla).agg(agg).dropna().reset_index()
    return x.rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
cb4, cb1 = a("4h"), a("1D")
ind = C.compute_indicators(cb4, cb1)
antes = ind[ind["timestamp"] < pd.Timestamp("2025-08-11 16:00:00+00:00")].reset_index(drop=True)
bloque(antes, "VALIDACIÓN Coinbase (antes de la ventana)")
bloque(recortar(ind, "2025-08-11 16:00:00+00:00"), "MISMA VENTANA con Coinbase (control de fuente)")
