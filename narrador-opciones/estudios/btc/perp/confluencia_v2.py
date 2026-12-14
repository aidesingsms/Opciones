"""Versión auditada de la estrategia "confluencia" (mismas señales que confluencia.py) con:
- salidas resueltas con velas de 1 h dentro de cada vela de 4 h (orden real stop/objetivo);
- costos realistas: entrada y TP1 maker (orden límite), stop y salida por tiempo taker + deslizamiento,
  funding cobrado cada 4 h sobre el nocional abierto;
- opciones para estudiar cambios (solo tendencia, sin macro, etc.).
Solo lectura de velas; no envía órdenes.
"""
import numpy as np
import pandas as pd

import confluencia as C

BASE = dict(sl_mult=1.5, tp_mult=3.0, trail_mult=1.0, time_stop_bars=5, risk=0.015, max_lev=2.0,
            maker=0.0002, taker=0.0005, slip=0.0003, funding_8h=0.0001, macro=True, regimenes=("TREND", "RANGE"),
            lados=("LONG", "SHORT"))


def cargar_1h(ruta):
    h = pd.read_csv(ruta)
    h["timestamp"] = pd.to_datetime(h["t"], unit="s", utc=True)
    return h.set_index("timestamp")[["o", "h", "l", "c", "v"]]


def preparar(h1, offset_h=0, regimen_fn=None):
    """Velas de 4 h (con desfase opcional del inicio de vela) y diarias, indicadores y señales."""
    agg = {"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}
    ren = {"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"}
    b4 = h1.resample("4h", offset=f"{offset_h}h").agg(agg).dropna().reset_index().rename(columns=ren)
    d1 = h1.resample("1D").agg(agg).dropna().reset_index().rename(columns=ren)
    df = C.compute_indicators(b4, d1)
    if regimen_fn:
        df["regime"] = regimen_fn(df)
    return df


def senal(row, p):
    reg = row["regime"]
    if reg not in p["regimenes"]:
        return None
    s = None
    if reg == "RANGE":
        ls = int(row["close"] < row["bb_lower"]) + int(row["zscore"] <= -1.8) + int(row["rsi"] < 34)
        ss = int(row["close"] > row["bb_upper"]) + int(row["zscore"] >= 1.8) + int(row["rsi"] > 66)
        s = "LONG" if ls >= 2 else "SHORT" if ss >= 2 else None
    elif reg == "TREND":
        ls = int(row["close"] > row["donchian_high"]) + int(row["ema9"] > row["ema21"]) + int(row["rsi"] > 55 and row["vol_ratio"] > 1.1)
        ss = int(row["close"] < row["donchian_low"]) + int(row["ema9"] < row["ema21"]) + int(row["rsi"] < 45 and row["vol_ratio"] > 1.1)
        s = "LONG" if ls >= 2 else "SHORT" if ss >= 2 else None
    if s and p["macro"] and (s == "LONG") != bool(row["macro_bull"]):
        s = None
    if s and s not in p["lados"]:
        s = None
    return s


def correr(df, h1, desde=None, hasta=None, azar=None, **cambios):
    p = {**BASE, **cambios}
    hh, hl, ho = h1["h"].to_numpy(), h1["l"].to_numpy(), h1["o"].to_numpy()
    hidx = h1.index
    cap, pos, trades, curva = 10000.0, None, [], []
    rows = df.to_dict("records")
    ini = 250
    for i in range(ini, len(rows) - 1):
        row, nxt = rows[i], rows[i + 1]
        ts = row["timestamp"]
        if desde is not None and ts < desde:
            continue
        if hasta is not None and ts >= hasta and pos is None:
            break
        if pos is not None:
            lado = 1 if pos["side"] == "LONG" else -1
            a, b = hidx.searchsorted(ts), hidx.searchsorted(nxt["timestamp"])
            cerrado = None
            for k in range(a, b):          # velas de 1 h en orden
                if (hl[k] <= pos["sl"]) if lado > 0 else (hh[k] >= pos["sl"]):
                    px = pos["sl"] * (1 - lado * p["slip"])
                    cerrado = (px, "SL/Trail", p["taker"])
                    break
                if not pos["half"] and ((hh[k] >= pos["tp1"]) if lado > 0 else (hl[k] <= pos["tp1"])):
                    sz = pos["size"] * 0.5
                    cap += lado * (pos["tp1"] - pos["ent"]) * sz - pos["tp1"] * sz * p["maker"]
                    pos["real"] += lado * (pos["tp1"] - pos["ent"]) * sz - pos["tp1"] * sz * p["maker"]
                    pos["size"] -= sz
                    pos["half"] = True
                    pos["sl"] = max(pos["sl"], pos["ent"]) if lado > 0 else min(pos["sl"], pos["ent"])
            fund = pos["size"] * row["close"] * p["funding_8h"] / 2
            cap -= fund
            pos["real"] -= fund
            if not cerrado:
                pos["best"] = max(pos["best"], row["high"]) if lado > 0 else min(pos["best"], row["low"])
                if pos["half"]:
                    t = pos["best"] - lado * pos["trail"]
                    pos["sl"] = max(pos["sl"], t) if lado > 0 else min(pos["sl"], t)
                if pos["bars"] >= p["time_stop_bars"] and pos["regime"] == "RANGE":
                    cerrado = (nxt["open"] * (1 - lado * p["slip"]), "TimeStop", p["taker"])
            if cerrado:
                px, motivo, fee = cerrado
                d = lado * (px - pos["ent"]) * pos["size"] - px * pos["size"] * fee
                cap += d
                tot = pos["real"] + d
                trades.append({"side": pos["side"], "entry": pos["t"], "exit": ts, "pnl": tot, "r": tot / pos["riesgo_usd"],
                               "regime": pos["regime"], "motivo": motivo, "half": pos["half"]})
                pos = None
            else:
                pos["bars"] += 1
        if pos is None and (hasta is None or ts < hasta) and row["atr"] == row["atr"] and row["atr"] > 0:
            s = p.get("senal_fn", senal)(row, p)
            if s and azar is not None and azar.random() < 0.5:
                s = "SHORT" if s == "LONG" else "LONG"
            if s:
                ent, atr = nxt["open"], row["atr"]
                lado = 1 if s == "LONG" else -1
                dist = p["sl_mult"] * atr
                size = min(cap * p["risk"] / dist, cap * p["max_lev"] / ent)
                fee = ent * size * p["maker"]
                cap -= fee
                pos = {"side": s, "ent": ent, "t": nxt["timestamp"], "size": size, "real": -fee, "sl": ent - lado * dist,
                       "tp1": ent + lado * p["tp_mult"] * atr, "trail": p["trail_mult"] * atr, "half": False, "best": ent,
                       "regime": row["regime"], "bars": 0, "riesgo_usd": size * dist}
        m = cap
        if pos is not None:
            m += (1 if pos["side"] == "LONG" else -1) * (row["close"] - pos["ent"]) * pos["size"]
        curva.append((ts, m))
    return trades, curva


def metricas(trades, curva):
    eq = pd.Series([v for _, v in curva], index=[t for t, _ in curva])
    dd = (eq / eq.cummax() - 1).min() * 100
    anios = (eq.index[-1] - eq.index[0]).days / 365.25
    anual = ((eq.iloc[-1] / eq.iloc[0]) ** (1 / anios) - 1) * 100 if anios > 0 else 0
    t = pd.DataFrame(trades)
    r = eq.resample("1D").last().pct_change().dropna()
    sh = r.mean() / r.std() * np.sqrt(365) if r.std() > 0 else 0
    pf = t.loc[t.pnl > 0, "pnl"].sum() / -t.loc[t.pnl <= 0, "pnl"].sum() if len(t) and (t.pnl <= 0).any() else 0
    return {"ops": len(t), "total": (eq.iloc[-1] / eq.iloc[0] - 1) * 100, "anual": anual, "dd": dd, "sharpe": sh, "pf": pf,
            "r_medio": t["r"].mean() if len(t) else 0, "gana": (t.pnl > 0).mean() * 100 if len(t) else 0}


def linea(nombre, m):
    return (f"{nombre:<40} ops {m['ops']:4d} · total {m['total']:+7.1f}% · anual {m['anual']:+6.1f}% · caída {m['dd']:6.1f}% · "
            f"Sharpe {m['sharpe']:+.2f} · PF {m['pf']:.2f} · R medio {m['r_medio']:+.2f} · gana {m['gana']:.0f}%")
