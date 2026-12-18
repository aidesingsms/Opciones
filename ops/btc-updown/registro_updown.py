#!/usr/bin/env python3
"""registro-updown v1 (18-dic-2026, pedido de Orlando).

Cada minuto guarda el libro del mercado BTC "sube/baja" de la ventana actual en
Gemini (15 y 5 min), Kalshi (KXBTC15M) y Polymarket (btc-updown-15m).
Solo lee datos públicos sin clave. No envía órdenes ni toca los bots.

Todo se expresa en términos del contrato UP/SÍ:
  bid/ask      mejor precio de compra/venta de UP
  usd_ask_2c   dólares disponibles para comprar UP hasta ask+0.02
  usd_bid_2c   dólares disponibles para vender UP hasta bid-0.02
               (= liquidez para comprar DOWN, porque DOWN ask = 1 - UP bid)
"""
import csv
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SALIDA = Path("/var/lib/registro-updown/libros.csv")
MARGEN = 0.02          # rango de precio para medir la profundidad
TIEMPO_ESPERA = 10     # segundos por llamada
VENTANA_15M = 900
COLUMNAS = ["ts_utc", "plataforma", "serie", "mercado", "fin_utc", "quedan_s",
            "estado", "strike", "bid", "ask", "n_bid", "n_ask",
            "usd_bid_2c", "usd_ask_2c", "volumen", "error"]

GEMINI = "https://api.gemini.com/v1"
KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
PM_GAMMA = "https://gamma-api.polymarket.com"
PM_CLOB = "https://clob.polymarket.com"


def pedir(url):
    req = urllib.request.Request(url, headers={"User-Agent": "registro-updown/1"})
    with urllib.request.urlopen(req, timeout=TIEMPO_ESPERA) as r:
        return json.load(r)


def resumir_libro(bids, asks):
    """bids/asks: listas de (precio, cantidad) en contratos UP, en cualquier orden."""
    bids = sorted(((float(p), float(q)) for p, q in bids if float(q) > 0), reverse=True)
    asks = sorted((float(p), float(q)) for p, q in asks if float(q) > 0)
    r = {"bid": None, "ask": None, "n_bid": 0.0, "n_ask": 0.0,
         "usd_bid_2c": 0.0, "usd_ask_2c": 0.0}
    if bids:
        r["bid"], r["n_bid"] = bids[0]
        r["usd_bid_2c"] = round(sum(p * q for p, q in bids if p >= bids[0][0] - MARGEN - 1e-9), 2)
    if asks:
        r["ask"], r["n_ask"] = asks[0]
        r["usd_ask_2c"] = round(sum(p * q for p, q in asks if p <= asks[0][0] + MARGEN + 1e-9), 2)
    return r


def segundos_hasta(fin_iso, ahora):
    fin = datetime.fromisoformat(fin_iso.replace("Z", "+00:00"))
    return int((fin - ahora).total_seconds())


def libro_kalshi(ob):
    """Kalshi da ofertas de compra de SÍ y de NO; vender SÍ a p = comprar NO a 1-p."""
    lib = ob.get("orderbook_fp", {})
    bids = [(p, q) for p, q in lib.get("yes_dollars") or []]
    asks = [(1 - float(p), q) for p, q in lib.get("no_dollars") or []]
    return resumir_libro(bids, asks)


def gemini(ahora):
    datos = pedir(f"{GEMINI}/prediction-markets/events?status=active&category=crypto&limit=100")["data"]
    filas = []
    for serie in ("BTC15M", "BTC05M"):
        actuales = [e for e in datos if e.get("series") == serie
                    and e.get("startTime", "") <= ahora.isoformat()
                    and segundos_hasta(e["expiryDate"], ahora) > 0]
        if not actuales:
            filas.append({"plataforma": "gemini", "serie": serie, "error": "sin ventana activa"})
            continue
        ev = min(actuales, key=lambda e: e["expiryDate"])
        c = ev["contracts"][0]
        libro = pedir(f"{GEMINI}/book/{c['instrumentSymbol']}")
        fila = resumir_libro([(b["price"], b["amount"]) for b in libro.get("bids", [])],
                             [(a["price"], a["amount"]) for a in libro.get("asks", [])])
        fila.update(plataforma="gemini", serie=serie, mercado=c["instrumentSymbol"],
                    fin_utc=ev["expiryDate"], quedan_s=segundos_hasta(ev["expiryDate"], ahora),
                    estado=c.get("marketState"), strike=(c.get("strike") or {}).get("value"),
                    volumen=c.get("volume"))
        filas.append(fila)
    return filas


def kalshi(ahora):
    mercados = pedir(f"{KALSHI}/markets?series_ticker=KXBTC15M&status=open&limit=5")["markets"]
    if not mercados:
        return [{"plataforma": "kalshi", "serie": "KXBTC15M", "error": "sin ventana activa"}]
    m = min(mercados, key=lambda x: x["close_time"])
    fila = libro_kalshi(pedir(f"{KALSHI}/markets/{m['ticker']}/orderbook"))
    fila.update(plataforma="kalshi", serie="KXBTC15M", mercado=m["ticker"],
                fin_utc=m["close_time"], quedan_s=segundos_hasta(m["close_time"], ahora),
                estado=m.get("status"), strike=m.get("floor_strike"), volumen=m.get("volume_fp"))
    return [fila]


def polymarket(ahora):
    inicio = int(ahora.timestamp()) // VENTANA_15M * VENTANA_15M
    res = pedir(f"{PM_GAMMA}/markets?slug=btc-updown-15m-{inicio}")
    if not res:
        return [{"plataforma": "polymarket", "serie": "btc-updown-15m", "error": "sin ventana activa"}]
    m = res[0]
    token_up = json.loads(m["clobTokenIds"])[0]
    libro = pedir(f"{PM_CLOB}/book?token_id={token_up}")
    fila = resumir_libro([(b["price"], b["size"]) for b in libro.get("bids", [])],
                         [(a["price"], a["size"]) for a in libro.get("asks", [])])
    fila.update(plataforma="polymarket", serie="btc-updown-15m", mercado=m.get("slug"),
                fin_utc=m["endDate"], quedan_s=segundos_hasta(m["endDate"], ahora),
                estado="open" if m.get("acceptingOrders") else "cerrado", volumen=m.get("volume"))
    return [fila]


def registrar(filas, ruta=SALIDA):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    nuevo = not ruta.exists()
    with ruta.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNAS, extrasaction="ignore")
        if nuevo:
            w.writeheader()
        w.writerows(filas)


def main():
    ahora = datetime.now(timezone.utc)
    ts = ahora.strftime("%Y-%m-%dT%H:%M:%SZ")
    filas = []
    for nombre, fuente in (("gemini", gemini), ("kalshi", kalshi), ("polymarket", polymarket)):
        try:
            filas += fuente(ahora)
        except Exception as e:  # una plataforma caída no frena a las otras
            print(f"{ts} {nombre}: {type(e).__name__}: {e}", file=sys.stderr)
            filas.append({"plataforma": nombre, "error": f"{type(e).__name__}: {e}"[:200]})
        time.sleep(0.2)
    for f in filas:
        f["ts_utc"] = ts
    registrar(filas)
    if "--ver" in sys.argv:
        for f in filas:
            print({k: f.get(k) for k in COLUMNAS if f.get(k) not in (None, "")})


if __name__ == "__main__":
    main()
