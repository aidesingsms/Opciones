"""Mejorador v1 — cuándo acierta el juez de Noticias según lo que hizo el precio."""
import json
from datetime import datetime, time
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
APERTURA = time(9, 30)
ULTIMA_HORA = time(15, 0)   # después no quedan 60 min de sesión regular
TICKER_POR_DEFECTO = "SPY"


def acierta(sesgo: str, cambio: float, umbral: float) -> bool:
    if sesgo == "CALL":
        return cambio >= umbral
    if sesgo == "PUT":
        return cambio <= -umbral
    return abs(cambio) < umbral


def _cierre_hasta(velas, limite):
    previas = [v for v in velas if v[0] <= limite]
    return max(previas, key=lambda v: v[0])[4] if previas else None


def cambio_pct(velas: list, ts: int, minutos: int):
    """% de cambio del cierre entre ts y ts + minutos. None si falta precio."""
    if not velas or not any(v[0] >= ts + minutos * 60 for v in velas):
        return None
    base = _cierre_hasta(velas, ts)
    final = _cierre_hasta(velas, ts + minutos * 60)
    if not base or final is None:
        return None
    return (final - base) / base * 100


def en_horario(ts_pub_iso: str) -> bool:
    try:
        dt = datetime.fromisoformat(ts_pub_iso).astimezone(ET)
    except (TypeError, ValueError):
        return False
    return dt.weekday() < 5 and APERTURA <= dt.time() < ULTIMA_HORA


def tickers_de(afecta) -> list:
    try:
        lista = json.loads(afecta) if afecta else []
    except (TypeError, ValueError):
        lista = []
    lista = [t for t in lista if isinstance(t, str) and t.strip()] if isinstance(lista, list) else []
    return lista or [TICKER_POR_DEFECTO]
