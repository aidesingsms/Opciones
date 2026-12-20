#!/usr/bin/env python3
"""temprano v1 (20-dic-2026) — graba cada ~5 s el mercado BTC 15m de Polymarket y de Kalshi para la prueba de
entrada temprana EN SOMBRA. SOLO LEE: sin claves, sin órdenes. No toca el Narrador ni los bots.

Por plataforma y lectura: hora, segundos desde el inicio, precio BTC y edad del Narrador, objetivo, p_up,
mejor bid/ask del lado UP con cantidades, precio para llenar N contratos y edad de la cotización.
Al cerrar cada contrato anota la liquidación oficial (1 = ganó UP). Archivo diario datos/temprano/AAAA-MM-DD.csv.gz (UTC).
"""
import csv, gzip, io, json, logging, os, sys, time, urllib.request
from datetime import datetime, timezone

KALSHI_DIR = "/opt/polymarket/kalshi"
sys.path.insert(0, os.environ.get("KALSHI_DIR", KALSHI_DIR))
import mercado, modelo  # noqa: E402  (Kalshi: solo funciones públicas, sin clave)

RAIZ = os.environ.get("TEMPRANO_RAIZ", "/opt/polymarket")
CARPETA = os.path.join(RAIZ, "datos", "temprano")
NARRADOR = "http://127.0.0.1:8500/oficina/narrador/api/estado?activo=BTC"
PM_API = "https://api.polymarket.us/v1/markets/"
UA = {"User-Agent": "Mozilla/5.0"}
CADA_SEG = 5.0
N_CONTRATOS = 22            # ~20 USD a 0.90: tamaño de los bots
NARR_MAX_S = 10             # Narrador más viejo = sin señal
LIQ_CADA_SEG, BLOQUE_SEG = 60, 60
log = logging.getLogger("temprano")

COLUMNAS = ["tipo", "ts_utc", "plataforma", "mercado", "inicio_ms", "fin_ms", "seg", "btc_px", "narr_edad_s", "objetivo",
            "p_up", "lock", "bid", "bid_q", "ask", "ask_q", "ask_n", "bid_n", "cot_edad_s", "libro_edad_s", "libro_bid", "libro_ask", "lat_ms", "settlement"]


def num(x):
    if isinstance(x, dict):
        x = x.get("value")
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def precio_para(niveles, n):
    """Primer precio donde la cantidad acumulada llega a n contratos (niveles ya ordenados del mejor al peor)."""
    junto = 0.0
    for px, q in niveles:
        junto += q
        if junto >= n:
            return px
    return None


def fila(tipo, ts, plataforma, mercado_id, **k):
    f = dict.fromkeys(COLUMNAS, "")
    f.update(tipo=tipo, ts_utc=ts, plataforma=plataforma, mercado=mercado_id)
    f.update({c: ("" if v is None else v) for c, v in k.items()})
    return f


def edad_iso(iso, ahora):
    """Segundos desde una hora ISO (UTC, con o sin nanosegundos); None si no se puede leer."""
    if not iso:
        return None
    try:
        s = iso.replace("Z", "")
        base, _, frac = s.partition(".")
        t = datetime.strptime(base, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        return round(ahora - t - float("0." + frac[:6] if frac else 0), 1)
    except ValueError:
        return None


# ------------------------------------------------------------------ Polymarket
def pm_libro_niveles(md):
    """(bids, offers) como [(px, q)] del libro (lento, ~30 s); offers de menor a mayor, bids de mayor a menor."""
    lee = lambda L: [(num(x.get("px")), num(x.get("qty")) or 0.0) for x in L or [] if num(x.get("px")) is not None]
    b = sorted(lee(md.get("bids")), key=lambda t: -t[0])
    o = sorted(lee(md.get("offers")), key=lambda t: t[0])
    return b, o


def pm_fila(ts, ahora, V, E, bbo, libro, lat_ms):
    """Polymarket: precio del bbo (al momento); cantidades y precio para N del libro, con su edad."""
    b_niv, o_niv = pm_libro_niveles(libro)
    bid, ask = num(bbo.get("bestBid")), num(bbo.get("bestAsk"))
    b_q = next((q for p, q in b_niv if bid is not None and abs(p - bid) < 1e-9), None)
    o_q = next((q for p, q in o_niv if ask is not None and abs(p - ask) < 1e-9), None)
    lock = V.get("lock")
    return fila("libro", ts, "pm", V.get("slug"), inicio_ms=V.get("inicio"), fin_ms=V.get("fin"),
                seg=round(ahora - V["inicio"] / 1000) if V.get("inicio") else None, btc_px=E.get("px"),
                narr_edad_s=round(ahora - (E.get("ts") or 0) / 1000, 1), objetivo=V.get("objetivo"), p_up=V.get("p_up"),
                lock=lock.get("lado") if isinstance(lock, dict) else lock, bid=bid, bid_q=b_q, ask=ask, ask_q=o_q,
                ask_n=precio_para(o_niv, N_CONTRATOS), bid_n=precio_para(b_niv, N_CONTRATOS),
                cot_edad_s=edad_iso(((bbo.get("lastPriceSample") or {}).get("ts")), ahora),
                libro_edad_s=edad_iso(libro.get("transactTime"), ahora), libro_bid=b_niv[0][0] if b_niv else None,
                libro_ask=o_niv[0][0] if o_niv else None, lat_ms=lat_ms)


# ------------------------------------------------------------------ Kalshi
def k_niveles(ob, clave):
    """[(px, q)] de un lado del orderbook_fp de Kalshi, del mejor (más alto) al peor."""
    out = [(num(p), num(q) or 0.0) for p, q in (ob.get(clave) or [])]
    return sorted([x for x in out if x[0] is not None and x[1] >= mercado.MIN_CONTRATOS], key=lambda t: -t[0])


def k_fila(ts, ahora, m, E, ob_json, lat_ms):
    """Kalshi: libro en vivo. ask UP = 1 − mejor bid NO; ask DOWN = 1 − mejor bid SÍ (se guarda bid SÍ)."""
    ob = ob_json.get("orderbook_fp") or {}
    si, no = k_niveles(ob, "yes_dollars"), k_niveles(ob, "no_dollars")
    ask_up = [(round(1 - p, 4), q) for p, q in no]          # comprar SÍ = tomar al que vende SÍ (= compra NO)
    velas = [b for b in E.get("velas") or [] if b["t"] + 60000 <= ahora * 1000]
    p = None
    if m.get("objetivo") and E.get("px") and modelo.estado_fresco(E, ahora * 1000):
        p = round(modelo.prob_up(E["px"], m["objetivo"], velas, m["fin_ms"] - ahora * 1000), 4)
    return fila("libro", ts, "kalshi", m["ticker"], inicio_ms=m["inicio_ms"], fin_ms=m["fin_ms"],
                seg=round(ahora - m["inicio_ms"] / 1000), btc_px=E.get("px"), narr_edad_s=round(ahora - (E.get("ts") or 0) / 1000, 1),
                objetivo=m.get("objetivo"), p_up=p, bid=si[0][0] if si else None, bid_q=si[0][1] if si else None,
                ask=ask_up[0][0] if ask_up else None, ask_q=ask_up[0][1] if ask_up else None,
                ask_n=precio_para(ask_up, N_CONTRATOS), bid_n=precio_para(si, N_CONTRATOS), cot_edad_s=0, libro_edad_s=0, lat_ms=lat_ms)


# ------------------------------------------------------------------ E/S
def _get(url, timeout=5):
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
    w.writerows(filas)
    with gzip.open(ruta, "at") as fh:
        fh.write(buf.getvalue())


def liquidar(pend, ts):
    out = []
    for (plat, mid), _ in list(pend.items()):
        try:
            if plat == "pm":
                s = num(_get(PM_API + mid + "/settlement").get("settlement"))
            else:
                r = mercado.resultado(mid)
                s = None if r is None else (1.0 if r == "yes" else 0.0)
        except Exception:  # noqa: BLE001
            continue
        if s is not None:
            out.append(fila("liquidacion", ts, plat, mid, settlement=s))
            del pend[(plat, mid)]
    return out


def vuelta(estado):
    ahora = time.time()
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    filas = []
    E = _get(NARRADOR, 3)
    V = (E.get("ventanas") or {}).get("15") or {}
    if V.get("slug"):
        t0 = time.time()
        bbo = _get(PM_API + V["slug"] + "/bbo").get("marketData") or {}
        try:
            libro = _get(PM_API + V["slug"] + "/book").get("marketData") or {}
        except Exception:  # noqa: BLE001
            libro = {}
        filas.append(pm_fila(ts, ahora, V, E, bbo, libro, round((time.time() - t0) * 1000)))
        estado["actual"]["pm"] = V["slug"]
    m = estado.get("m")
    if m is None or ahora * 1000 >= m["fin_ms"]:
        m = estado["m"] = mercado.mercado_actual(ahora * 1000)
    if m:
        t0 = time.time()
        ob = mercado._get(f"/markets/{m['ticker']}/orderbook", {"depth": 10})
        filas.append(k_fila(ts, ahora, m, E, ob, round((time.time() - t0) * 1000)))
        estado["actual"]["kalshi"] = m["ticker"]
    for plat, mid in estado["actual"].items():           # el contrato anterior queda para liquidar
        previo = estado["previo"].get(plat)
        if previo and previo != mid:
            estado["pend"][(plat, previo)] = True
        estado["previo"][plat] = mid
    return filas


def main():
    os.makedirs(CARPETA, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.FileHandler(os.path.join(CARPETA, "grabador.log"))])
    log.info("grabador temprano iniciado (solo lectura)")
    estado = {"m": None, "actual": {}, "previo": {}, "pend": {}}
    filas, t_bloque, t_liq, errores = [], time.time(), 0.0, 0
    while True:
        t0 = time.time()
        try:
            filas += vuelta(estado)
            errores = 0
        except Exception as e:  # noqa: BLE001
            errores += 1
            log.warning("lectura: %s", str(e)[:160])
        if estado["pend"] and time.time() - t_liq > LIQ_CADA_SEG:
            t_liq = time.time()
            filas += liquidar(estado["pend"], datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))
        if filas and time.time() - t_bloque > BLOQUE_SEG:
            try:
                escribir(filas, datetime.now(timezone.utc).strftime("%Y-%m-%d"))
                filas = []
            except OSError as e:
                log.warning("no pude escribir: %s", e)
            t_bloque = time.time()
        espera = CADA_SEG if errores < 3 else min(60.0, CADA_SEG * errores)   # con fallas seguidas, más despacio
        time.sleep(max(0.0, espera - (time.time() - t0)))


if __name__ == "__main__":
    main()
