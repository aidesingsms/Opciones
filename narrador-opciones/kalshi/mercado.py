"""kalshi v1 — lectura pública de Kalshi (mercado, libro, operaciones, resultado) y armado de órdenes V2.

Libro: Kalshi solo publica ofertas de compra (bids) de SÍ y de NO; el precio de venta de SÍ es 1 − mejor bid de NO.
Orden V2: side "bid" = quedar largo en SÍ, "ask" = quedar largo en NO; el precio va siempre en términos de SÍ.
"""
import json
import math
import urllib.parse
import urllib.request
from datetime import datetime

BASE = "https://api.elections.kalshi.com/trade-api/v2"
SERIE = "KXBTC15M"
MIN_CONTRATOS = 1.0      # niveles con menos de 1 contrato son polvo (como en el bot de Polymarket v10)


def _get(ruta: str, params: dict | None = None, timeout: float = 8) -> dict:
    url = BASE + ruta + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"User-Agent": "kalshi-bot/1", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- puras
def mercado_desde_json(m: dict) -> dict:
    return {"ticker": m["ticker"], "objetivo": _f(m.get("floor_strike")), "estado": m.get("status"),
            "inicio_ms": _ms(m["open_time"]), "fin_ms": _ms(m["close_time"]), "shard": m.get("exchange_index")}   # shard v1


def _mejor(niveles) -> tuple:
    buenos = [(_f(p), _f(q)) for p, q in (niveles or []) if (_f(q) or 0) >= MIN_CONTRATOS and _f(p) is not None]
    return max(buenos) if buenos else (None, None)


def libro_desde_json(d: dict) -> dict:
    ob = d.get("orderbook_fp") or {}
    yb, yn = _mejor(ob.get("yes_dollars"))
    nb, nn = _mejor(ob.get("no_dollars"))
    r = lambda x: None if x is None else round(x, 4)
    return {"yes_bid": r(yb), "yes_bid_n": yn, "no_bid": r(nb), "no_bid_n": nn,
            "yes_ask": r(1 - nb) if nb is not None else None, "yes_ask_n": nn,
            "no_ask": r(1 - yb) if yb is not None else None, "no_ask_n": yn}


def flujo_desde_json(trades: list) -> dict:
    """Compras a mercado (taker) por lado: contratos y dólares pagados por quien tomó cada lado."""
    f = {"si_n": 0.0, "no_n": 0.0, "si_usd": 0.0, "no_usd": 0.0, "n": 0}
    for t in trades or []:
        lado = t.get("taker_outcome_side") or t.get("taker_side")
        q = _f(t.get("count_fp")) or 0.0
        if lado == "yes":
            f["si_n"] += q; f["si_usd"] += q * (_f(t.get("yes_price_dollars")) or 0)
        elif lado == "no":
            f["no_n"] += q; f["no_usd"] += q * (_f(t.get("no_price_dollars")) or 0)
        else:
            continue
        f["n"] += 1
    f["si_usd"], f["no_usd"] = round(f["si_usd"], 2), round(f["no_usd"], 2)
    return f


def orden_compra(lado: str, L: dict, desliz: float):
    """(side, precio_en_SÍ, precio_del_lado) para comprar el lado UP (SÍ) o DOWN (NO); None si no hay vendedor."""
    if lado == "UP":
        a = L.get("yes_ask")
        return None if a is None else ("bid", round(min(0.99, a + desliz), 4), a)
    a = L.get("no_ask")
    return None if a is None else ("ask", round(max(0.01, 1 - (a + desliz)), 4), a)


def orden_venta(lado: str, L: dict, desliz: float):
    """(side, precio_en_SÍ, precio_del_lado) para cerrar la posición (reduce_only); None si no hay comprador."""
    if lado == "UP":
        b = L.get("yes_bid")
        return None if b is None else ("ask", round(max(0.01, b - desliz), 4), b)
    b = L.get("no_bid")
    return None if b is None else ("bid", round(min(0.99, 1 - b + desliz), 4), b)


def orden_cobro(lado: str, L: dict, px_min: float):
    """(side, precio_en_SÍ, precio_del_lado) para cobrar ya si el comprador paga ≥ px_min; límite = px_min (nunca menos)."""
    b = L.get("yes_bid" if lado == "UP" else "no_bid")
    if b is None or b < px_min - 1e-9:
        return None
    return ("ask", round(px_min, 4), b) if lado == "UP" else ("bid", round(1 - px_min, 4), b)


def cantidad(usd: float, px_lado: float) -> int:
    return max(1, math.floor(usd / px_lado + 1e-9))


# ---------------------------------------------------------------- HTTP (públicas, sin clave)
def mercado_actual(ahora_ms: float) -> dict | None:
    d = _get("/markets", {"series_ticker": SERIE, "status": "open", "limit": 20})
    M = [mercado_desde_json(m) for m in d.get("markets") or [] if m.get("floor_strike") is not None]
    M = [m for m in M if m["inicio_ms"] <= ahora_ms < m["fin_ms"]]
    return min(M, key=lambda m: m["fin_ms"]) if M else None


def libro(ticker: str) -> dict:
    return libro_desde_json(_get(f"/markets/{ticker}/orderbook", {"depth": 10}))


def flujo(ticker: str, desde_ms: float) -> dict:
    trades, cursor = [], None
    for _ in range(10):
        p = {"ticker": ticker, "limit": 1000, "min_ts": int(desde_ms / 1000)}
        if cursor:
            p["cursor"] = cursor
        d = _get("/markets/trades", p)
        trades += d.get("trades") or []
        cursor = d.get("cursor")
        if not cursor or not d.get("trades"):
            break
    return flujo_desde_json(trades)


def resultado(ticker: str) -> str | None:
    m = (_get(f"/markets/{ticker}") or {}).get("market") or {}
    r = m.get("result")
    return r if r in ("yes", "no") and m.get("status") in ("determined", "settled", "finalized") else None
