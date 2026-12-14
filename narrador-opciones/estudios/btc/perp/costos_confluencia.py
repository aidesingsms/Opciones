"""Costo real: stops y salidas por tiempo como taker (0.05 %) y funding 0.01 %/8 h sobre el nocional mientras dura la operación."""
import random
import pandas as pd
import confluencia as C

h = pd.read_csv("velas_1h.csv"); h["timestamp"] = pd.to_datetime(h["t"], unit="s", utc=True); h = h.set_index("timestamp")
agg = {"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}; ren = {"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"}
a = lambda r: h.resample(r).agg(agg).dropna().reset_index().rename(columns=ren)
df = C.compute_indicators(a("4h"), a("1D"))
for nombre, fee, kw in (("maker en todo (como el original)", 0.0002, {}), ("taker en todo (peor caso)", 0.0005, {})):
    for semilla in (None,):
        r = C.run_backtest(df, "full", fee, True, **kw)
        t = pd.DataFrame(r["trades"])
        dias = (pd.to_datetime(t["exit_time"]) - pd.to_datetime(t["entry_time"])).dt.total_seconds() / 86400
        nocional = t["pnl"] / (t["ret_pct"] / 100)
        funding = (nocional * dias * 0.0003).sum()
        final = 10000 * (1 + r["total_return_pct"] / 100)
        print(f"{nombre:<34} retorno {r['total_return_pct']:+.1f}% · días medios por operación {dias.mean():.1f} · "
              f"funding aprox ${funding:,.0f} → retorno con funding ≈ {(final - funding) / 100 - 100:+.1f}%")
