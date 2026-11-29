"""Núcleo de la simulación Kronos para la página /oficina/kronos/ (sin red ni modelo: se inyectan)."""
import numpy as np
import pandas as pd

TICKERS = ("QQQ", "SPY", "TSLA", "NVDA", "SPCX", "AAPL", "AMZN", "GOOGL", "MSFT", "META", "AMD", "MRVL")
HORIZONTES = ("15", "30", "60", "cierre", "1d", "3d", "1s")
# horizonte -> (intervalo de velas, minutos por vela, velas a proyectar; None = hasta 15:55)
PLAN = {"15": ("1m", 1, 15), "30": ("1m", 1, 30), "60": ("1m", 1, 60), "cierre": ("5m", 5, None),
        "1d": ("15m", 15, 26), "3d": ("1h", 60, 21), "1s": ("1h", 60, 35)}
LARGOS = ("1d", "3d", "1s")  # contexto automático: últimas LOOKBACK velas
DIAS = (1, 2, 5)
FERIADOS = ("11-26", "12-25", "01-01")
LOOKBACK, PATHS = 400, 30
ABRE, CIERRA = pd.Timedelta("9h30min"), pd.Timedelta("15h55min")


def validar(ticker, h, dias):
    t = str(ticker or "").strip().upper()
    if t not in TICKERS:
        raise ValueError(f"Ticker no permitido: {ticker!r}. Usa uno de: {', '.join(TICKERS)}")
    h = str(h or "").strip().lower()
    if h not in HORIZONTES:
        raise ValueError("Horizonte inválido: usa 15, 30, 60, cierre, 1d, 3d o 1s")
    try:
        d = int(dias)
    except (TypeError, ValueError):
        raise ValueError("Días de contexto inválidos: usa 1, 2 o 5") from None
    if d not in DIAS:
        raise ValueError("Días de contexto inválidos: usa 1, 2 o 5")
    return t, h, d


def _abierto(t):
    tod = t - t.normalize()
    return t.weekday() < 5 and t.strftime("%m-%d") not in FERIADOS and ABRE <= tod <= CIERRA


def _siguiente_apertura(t):
    d = t.normalize() + (pd.Timedelta(0) if t - t.normalize() < ABRE else pd.Timedelta(days=1))
    while d.weekday() >= 5 or d.strftime("%m-%d") in FERIADOS:
        d += pd.Timedelta(days=1)
    return d + ABRE


def futuros(last, minutos, n):
    """Timestamps de las próximas velas en horario regular. n=None: hasta 15:55 (o la sesión siguiente completa)."""
    step = pd.Timedelta(minutes=minutos)
    t = last + step
    if n is None:
        if not _abierto(t):
            t = _siguiente_apertura(t)
        fin = t.normalize() + CIERRA
        return pd.date_range(t, fin, freq=step)
    out = []
    while len(out) < n:
        if _abierto(t):
            out.append(t)
            t += step
        else:
            t = _siguiente_apertura(t)
    return pd.DatetimeIndex(out)


def resumen(c0, P):
    fin = P[:, -1]
    pct = int(round((fin > c0).mean() * 100))
    sesgo = "CALL" if pct >= 60 else "PUT" if pct <= 40 else "NEUTRAL"
    r2 = lambda v: round(float(v), 2)
    return {"ultimo": r2(c0), "media_final": r2(P.mean(0)[-1]), "p10": r2(np.percentile(fin, 10)),
            "p90": r2(np.percentile(fin, 90)), "min": r2(fin.min()), "max": r2(fin.max()),
            "pct_arriba": pct, "sesgo": sesgo}


def simular(ticker, h, dias, *, velas_fn, predictor):
    intervalo, minutos, n = PLAN[h]
    df = velas_fn(ticker, intervalo)
    if df is None or len(df) == 0:
        raise RuntimeError(f"Sin datos de {ticker} en Yahoo ({intervalo}). ¿Mercado cerrado o ticker sin velas?")
    df = df.dropna().sort_values("timestamps").reset_index(drop=True)
    df["timestamps"] = pd.to_datetime(df["timestamps"])
    df["amount"] = df["close"] * df["volume"]
    if h in LARGOS:
        x = df.tail(LOOKBACK).reset_index(drop=True)
    else:
        ultimos = sorted(df["timestamps"].dt.normalize().unique())[-dias:]
        x = df[df["timestamps"].dt.normalize() >= ultimos[0]].tail(LOOKBACK).reset_index(drop=True)
    if len(x) < 30:
        raise RuntimeError(f"Sin datos suficientes de {ticker}: solo {len(x)} velas.")
    fut = futuros(x["timestamps"].iloc[-1], minutos, n)
    cols = ["open", "high", "low", "close", "volume", "amount"]
    out = predictor.predict_batch([x[cols]] * PATHS, [x["timestamps"]] * PATHS, [pd.Series(fut)] * PATHS,
                                  pred_len=len(fut), T=1.0, top_p=0.9, sample_count=1, verbose=False)
    P = np.array([o["close"].values for o in out], dtype=float)
    r2 = lambda a: [round(float(v), 3) for v in a]
    fmt = lambda t: pd.Timestamp(t).strftime("%Y-%m-%d %H:%M")
    return {
        "ticker": ticker, "h": h, "dias": dias, "intervalo": intervalo,
        "historia": [{"t": fmt(r.timestamps), "o": round(r.open, 3), "h": round(r.high, 3), "l": round(r.low, 3),
                      "c": round(r.close, 3), "v": float(r.volume)} for r in x.itertuples()],
        "futuro": [fmt(t) for t in fut],
        "media": r2(P.mean(0)), "p10": r2(np.percentile(P, 10, 0)), "p90": r2(np.percentile(P, 90, 0)),
        "min": r2(P.min(0)), "max": r2(P.max(0)),
        "resumen": resumen(float(x["close"].iloc[-1]), P),
        "calculado": pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d %H:%M:%S"),
    }
