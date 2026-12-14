"""Estrategia "Confluencia + Régimen + Macro" que pasó Orlando el 14-dic-2026 (4 h, EMA 200 D, ADX/ER/Hurst,
reversión a la media en RANGO y ruptura en TENDENCIA, SL 1.5 ATR, TP1 3 ATR al 50 %, trailing 1 ATR).
Copia fiel de su código. Cambios: User-Agent genérico (el original se hacía pasar por el rastreador de Google)
y carpetas locales. Solo lectura de velas públicas; no envía órdenes.
"""
import time
import json
import requests
import numpy as np
import pandas as pd
from pathlib import Path

HEADERS = {"User-Agent": "Mozilla/5.0"}

DATA_DIR = Path(__file__).parent / "confluencia_datos"
DATA_DIR.mkdir(parents=True, exist_ok=True)


def fetch_binance_us_klines(symbol="BTCUSD", interval="4h", total_bars=3250):
    url = "https://api.binance.us/api/v3/klines"
    all_rows = []
    end_time = int(time.time() * 1000)

    while len(all_rows) < total_bars:
        params = {"symbol": symbol, "interval": interval, "limit": 1000, "endTime": end_time}
        r = requests.get(url, params=params, headers=HEADERS, timeout=15)
        r.raise_for_status()
        batch = r.json()
        if not batch:
            break
        all_rows = batch + all_rows
        end_time = batch[0][0] - 1
        if len(batch) < 1000:
            break
        time.sleep(0.15)

    cols = ["open_time", "open", "high", "low", "close", "volume",
            "close_time", "quote_vol", "trades", "taker_buy_base", "taker_buy_quote", "ignore"]
    df = pd.DataFrame(all_rows[-total_bars:], columns=cols)
    df["timestamp"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    df = df[["timestamp", "open", "high", "low", "close", "volume"]].drop_duplicates("timestamp").sort_values("timestamp").reset_index(drop=True)
    return df


def compute_indicators(df_4h: pd.DataFrame, df_1d: pd.DataFrame) -> pd.DataFrame:
    df = df_4h.copy()

    d = df_1d.copy()
    d["ema200_1d"] = d["close"].ewm(span=200, adjust=False).mean()
    d["macro_bull"] = (d["close"] > d["ema200_1d"]).shift(1)
    d["date"] = d["timestamp"].dt.floor("D")
    df["date"] = df["timestamp"].dt.floor("D")
    df = df.merge(d[["date", "macro_bull", "ema200_1d"]], on="date", how="left")
    df["macro_bull"] = df["macro_bull"].infer_objects(copy=False).ffill().fillna(True)

    high_low = df["high"] - df["low"]
    high_prev = (df["high"] - df["close"].shift(1)).abs()
    low_prev = (df["low"] - df["close"].shift(1)).abs()
    tr = pd.concat([high_low, high_prev, low_prev], axis=1).max(axis=1)
    df["atr"] = tr.rolling(14).mean()

    up_move = df["high"].diff()
    down_move = -df["low"].diff()
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    tr_s = tr.rolling(14).sum()
    plus_di = 100 * pd.Series(plus_dm, index=df.index).rolling(14).sum() / tr_s.replace(0, np.nan)
    minus_di = 100 * pd.Series(minus_dm, index=df.index).rolling(14).sum() / tr_s.replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    df["adx"] = dx.rolling(14).mean()

    net_move = (df["close"] - df["close"].shift(20)).abs()
    sum_moves = df["close"].diff().abs().rolling(20).sum()
    df["er"] = net_move / sum_moves.replace(0, np.nan)

    ret1 = np.log(df["close"] / df["close"].shift(1))
    var1 = ret1.rolling(40).var()
    ret4 = np.log(df["close"] / df["close"].shift(4))
    var4 = ret4.rolling(40).var()
    vr = var4 / (4.0 * var1.replace(0, np.nan))
    df["hurst_proxy"] = 0.5 + 0.5 * np.log(vr.clip(0.2, 5.0)) / np.log(4.0)

    conditions = [
        (df["adx"] >= 26) & (df["er"] >= 0.35),
        (df["adx"] < 25) & (df["er"] < 0.32) & (df["hurst_proxy"] <= 0.52),
    ]
    df["regime"] = np.select(conditions, ["TREND", "RANGE"], default="NEUTRAL")

    df["sma20"] = df["close"].rolling(20).mean()
    df["std20"] = df["close"].rolling(20).std()
    df["bb_upper"] = df["sma20"] + 2.0 * df["std20"]
    df["bb_lower"] = df["sma20"] - 2.0 * df["std20"]
    df["zscore"] = (df["close"] - df["sma20"]) / df["std20"].replace(0, np.nan)

    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rs = gain / loss.replace(0, np.nan)
    df["rsi"] = 100 - (100 / (1 + rs))

    df["ema9"] = df["close"].ewm(span=9, adjust=False).mean()
    df["ema21"] = df["close"].ewm(span=21, adjust=False).mean()
    df["donchian_high"] = df["high"].rolling(20).max().shift(1)
    df["donchian_low"] = df["low"].rolling(20).min().shift(1)
    df["vol_ratio"] = df["volume"] / df["volume"].rolling(20).mean().replace(0, np.nan)
    return df


def _cerrar(pos, exit_px, ts, fee_per_side, reason):
    side = 1 if pos["side"] == "LONG" else -1
    pnl_gross = side * (exit_px - pos["entry_price"]) * pos["rem_size"]
    fee = (exit_px * pos["rem_size"]) * fee_per_side
    total_pnl = pos["realized_pnl"] + pnl_gross - fee
    trade = {"side": pos["side"], "entry_time": str(pos["entry_time"]), "exit_time": str(ts),
             "entry_price": pos["entry_price"], "exit_price": exit_px, "pnl": total_pnl,
             "ret_pct": total_pnl / pos["notional"] * 100, "regime": pos["regime"], "reason": reason}
    return pnl_gross - fee, trade


def run_backtest(df, mode="full", fee_per_side=0.0002, use_macro_filter=True, risk_per_trade=0.015,
                 sl_mult=1.5, tp_mult=3.0, trail_mult=1.0, time_stop_bars=5, bars_per_year=2190, azar=None):
    """Misma lógica que el original (reordenada sin duplicar LONG/SHORT). azar: random.Random para invertir
    la dirección de cada señal al azar (prueba de control)."""
    initial_capital = 10000.0
    capital = initial_capital
    equity_curve, trades, pos = [], [], None

    for i in range(250, len(df) - 1):
        row, next_row = df.iloc[i], df.iloc[i + 1]

        if pos is not None:
            long_ = pos["side"] == "LONG"
            if long_:
                pos["highest"] = max(pos["highest"], row["high"])
            else:
                pos["lowest"] = min(pos["lowest"], row["low"])
            if (row["low"] <= pos["sl"]) if long_ else (row["high"] >= pos["sl"]):
                d, t = _cerrar(pos, pos["sl"], row["timestamp"], fee_per_side, "SL/Trail")
                capital += d
                trades.append(t)
                pos = None
            else:
                if not pos["half_closed"] and ((row["high"] >= pos["tp1"]) if long_ else (row["low"] <= pos["tp1"])):
                    close_sz = pos["rem_size"] * 0.5
                    pnl_half = (1 if long_ else -1) * (pos["tp1"] - pos["entry_price"]) * close_sz
                    fee_half = (pos["tp1"] * close_sz) * fee_per_side
                    capital += pnl_half - fee_half
                    pos["realized_pnl"] += pnl_half - fee_half
                    pos["rem_size"] -= close_sz
                    pos["half_closed"] = True
                    pos["sl"] = max(pos["sl"], pos["entry_price"]) if long_ else min(pos["sl"], pos["entry_price"])
                if pos["half_closed"]:
                    pos["sl"] = max(pos["sl"], pos["highest"] - pos["trail_dist"]) if long_ else min(pos["sl"], pos["lowest"] + pos["trail_dist"])
                salir = None
                if mode == "sma20" and ((row["close"] < row["sma20"]) if long_ else (row["close"] > row["sma20"])):
                    salir = "SMA20_Exit"
                elif mode == "full" and pos["bars_held"] >= time_stop_bars and pos["regime"] == "RANGE":
                    salir = "TimeStop"
                if salir:
                    d, t = _cerrar(pos, next_row["open"], next_row["timestamp"], fee_per_side, salir)
                    capital += d
                    trades.append(t)
                    pos = None
            if pos is not None:
                pos["bars_held"] += 1

        if pos is None and not np.isnan(row["atr"]) and row["atr"] > 0:
            signal, reg = None, row["regime"]
            if mode == "sma20":
                prev_row = df.iloc[i - 1]
                if prev_row["close"] <= prev_row["sma20"] and row["close"] > row["sma20"]:
                    signal = "LONG"
                elif prev_row["close"] >= prev_row["sma20"] and row["close"] < row["sma20"]:
                    signal = "SHORT"
            elif mode == "full":
                if reg == "RANGE":
                    ls = int(row["close"] < row["bb_lower"]) + int(row["zscore"] <= -1.8) + int(row["rsi"] < 34)
                    ss = int(row["close"] > row["bb_upper"]) + int(row["zscore"] >= 1.8) + int(row["rsi"] > 66)
                    signal = "LONG" if ls >= 2 else "SHORT" if ss >= 2 else None
                elif reg == "TREND":
                    ls = int(row["close"] > row["donchian_high"]) + int(row["ema9"] > row["ema21"]) + int(row["rsi"] > 55 and row["vol_ratio"] > 1.1)
                    ss = int(row["close"] < row["donchian_low"]) + int(row["ema9"] < row["ema21"]) + int(row["rsi"] < 45 and row["vol_ratio"] > 1.1)
                    signal = "LONG" if ls >= 2 else "SHORT" if ss >= 2 else None
                if use_macro_filter and signal is not None:
                    if (signal == "LONG") != bool(row["macro_bull"]):
                        signal = None
            if signal is not None and azar is not None and azar.random() < 0.5:
                signal = "SHORT" if signal == "LONG" else "LONG"
            if signal is not None:
                entry_px, atr = next_row["open"], row["atr"]
                sl_dist = sl_mult * atr
                size = min(capital * risk_per_trade / sl_dist, (capital * 2.0) / entry_px)
                notional = size * entry_px
                entry_fee = notional * fee_per_side
                capital -= entry_fee
                long_ = signal == "LONG"
                pos = {"side": signal, "entry_price": entry_px, "entry_time": next_row["timestamp"], "rem_size": size,
                       "notional": notional, "realized_pnl": -entry_fee,
                       "sl": entry_px - sl_dist if long_ else entry_px + sl_dist,
                       "tp1": entry_px + tp_mult * atr if long_ else entry_px - tp_mult * atr,
                       "trail_dist": trail_mult * atr, "half_closed": False, "highest": entry_px, "lowest": entry_px,
                       "atr": atr, "regime": reg, "bars_held": 0}

        mtm = capital
        if pos is not None:
            mtm += (1 if pos["side"] == "LONG" else -1) * (row["close"] - pos["entry_price"]) * pos["rem_size"]
        equity_curve.append({"timestamp": str(row["timestamp"]), "equity": round(mtm, 2), "price": row["close"]})

    eq_s = pd.Series([e["equity"] for e in equity_curve])
    dd = (eq_s - eq_s.cummax()) / eq_s.cummax() * 100
    tdf = pd.DataFrame(trades)
    out = {"total_trades": int(len(tdf)), "max_drawdown_pct": round(float(dd.min()), 2) if len(dd) else 0.0,
           "total_return_pct": round((equity_curve[-1]["equity"] / initial_capital - 1) * 100, 2), "trades": trades}
    if len(tdf):
        w, l = tdf[tdf["pnl"] > 0], tdf[tdf["pnl"] <= 0]
        out["win_rate"] = round(len(w) / len(tdf) * 100, 1)
        out["profit_factor"] = round(float(w["pnl"].sum() / abs(l["pnl"].sum())), 2) if len(l) else 99.0
        r = eq_s.pct_change().dropna()
        out["sharpe"] = round(float(r.mean() / r.std() * np.sqrt(bars_per_year)), 2) if r.std() > 0 else 0.0
        for lado in ("LONG", "SHORT"):
            s = tdf[tdf["side"] == lado]
            out[lado.lower()] = {"n": int(len(s)), "pnl": round(float(s["pnl"].sum()), 0)}
        for reg in ("TREND", "RANGE"):
            s = tdf[tdf["regime"] == reg]
            out[reg.lower()] = {"n": int(len(s)), "pnl": round(float(s["pnl"].sum()), 0)}
    return out
