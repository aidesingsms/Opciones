#!/usr/bin/env python3
"""perp v1 (20-dic-2026) — graba cada ~1 s el perpetuo BTC de Kalshi (KXBTCPERP), su índice BRTI y Coinbase BTC-USD.
SOLO LEE (API pública, sin claves, sin órdenes). Para buscar ventajas de menos de un minuto. Archivo diario
datos/perp/AAAA-MM-DD.csv.gz (UTC)."""
import csv, gzip, io, json, logging, os, time, urllib.request
from datetime import datetime, timezone

RAIZ = os.environ.get("PERP_RAIZ", "/opt/polymarket")
CARPETA = os.path.join(RAIZ, "datos", "perp")
K = "https://api.elections.kalshi.com/trade-api/v2/margin/markets/KXBTCPERP"
CB = "https://api.exchange.coinbase.com/products/BTC-USD/ticker"
UA = {"User-Agent": "grabador-perp/1"}
CADA_S, BLOQUE_S = 1.0, 60
N1, N2 = 200, 2000          # contratos de 0.0001 BTC: ~0.02 y ~0.2 BTC
log = logging.getLogger("perp")
COLUMNAS = ["ts_ms", "k_bid", "k_ask", "k_bid_q", "k_ask_q", "k_precio", "k_ref", "k_ref_ts_ms", "k_mark",
            "k_ask_n1", "k_bid_n1", "k_ask_n2", "k_bid_n2", "cb_bid", "cb_ask", "cb_ts_ms", "lat_k_ms", "lat_cb_ms"]


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def libro(ob):
    """(asks de menor a mayor, bids de mayor a menor) como [(px, q)] del orderbook de margin (viene sin ordenar)."""
    a = sorted([(num(p), num(q) or 0.0) for p, q in ob.get("asks") or [] if num(p) is not None])
    b = sorted([(num(p), num(q) or 0.0) for p, q in ob.get("bids") or [] if num(p) is not None], key=lambda t: -t[0])
    return a, b


def precio_para(niveles, n):
    junto = 0.0
    for px, q in niveles:
        junto += q
        if junto >= n:
            return px
    return None


def iso_ms(s):
    if not s:
        return None
    base, _, frac = s.replace("Z", "").partition(".")
    try:
        t = datetime.strptime(base, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None
    return int((t + float("0." + frac[:6] if frac else 0)) * 1000)


def fila(ts_ms, mk, ob, cb, lat_k, lat_cb):
    a, b = libro(ob)
    ref = mk.get("reference_price") or {}
    return {"ts_ms": ts_ms, "k_bid": b[0][0] if b else None, "k_ask": a[0][0] if a else None,
            "k_bid_q": b[0][1] if b else None, "k_ask_q": a[0][1] if a else None, "k_precio": num(mk.get("price")),
            "k_ref": num(ref.get("price")), "k_ref_ts_ms": ref.get("ts_ms"), "k_mark": num((mk.get("settlement_mark_price") or {}).get("price")),
            "k_ask_n1": precio_para(a, N1), "k_bid_n1": precio_para(b, N1), "k_ask_n2": precio_para(a, N2), "k_bid_n2": precio_para(b, N2),
            "cb_bid": num(cb.get("bid")), "cb_ask": num(cb.get("ask")), "cb_ts_ms": iso_ms(cb.get("time")), "lat_k_ms": lat_k, "lat_cb_ms": lat_cb}


def _get(url, timeout=3):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.load(r)


def escribir(filas, dia, carpeta=CARPETA):
    if not filas:
        return
    os.makedirs(carpeta, exist_ok=True)
    ruta = os.path.join(carpeta, f"{dia}.csv.gz")
    buf = io.StringIO()
    w = csv.DictWriter(buf, COLUMNAS)
    if not os.path.exists(ruta):
        w.writeheader()
    w.writerows([{k: ("" if v is None else v) for k, v in f.items()} for f in filas])
    with gzip.open(ruta, "at") as fh:
        fh.write(buf.getvalue())


def main():
    os.makedirs(CARPETA, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.FileHandler(os.path.join(CARPETA, "grabador.log"))])
    log.info("grabador perp iniciado (solo lectura)")
    filas, t_bloque, errores, n_err_hora, t_hora = [], time.time(), 0, 0, time.time()
    while True:
        t0 = time.time()
        try:
            mk = _get(K).get("market") or {}
            ob = _get(K + "/orderbook?depth=25").get("orderbook") or {}
            lat_k = round((time.time() - t0) * 1000)
            t1 = time.time()
            cb = _get(CB)
            filas.append(fila(int(t0 * 1000), mk, ob, cb, lat_k, round((time.time() - t1) * 1000)))
            errores = 0
        except Exception as e:  # noqa: BLE001
            errores += 1
            n_err_hora += 1
            if errores <= 3 or errores % 60 == 0:
                log.warning("lectura: %s", str(e)[:160])
        if filas and time.time() - t_bloque > BLOQUE_S:
            try:
                escribir(filas, datetime.now(timezone.utc).strftime("%Y-%m-%d"))
                filas = []
            except OSError as e:
                log.warning("no pude escribir: %s", e)
            t_bloque = time.time()
        if time.time() - t_hora > 3600:
            log.info("resumen hora: %s errores", n_err_hora)
            n_err_hora, t_hora = 0, time.time()
        espera = CADA_S if errores < 3 else min(30.0, CADA_S * errores)
        time.sleep(max(0.0, espera - (time.time() - t0)))


if __name__ == "__main__":
    main()
