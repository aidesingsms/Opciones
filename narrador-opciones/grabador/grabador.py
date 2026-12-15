#!/usr/bin/env python3
"""pm-grabador (fase 1 del modelo BTC, 15-dic-2026). Solo lectura: no usa llaves ni envía órdenes.
Cada ~3 s graba el libro real (sin polvo) de los mercados BTC 5m y 15m activos, el precio de BTC y la señal del
Narrador; al cambiar de ventana anota cómo la liquidó Polymarket. Archivo diario datos/ml/AAAA-MM-DD.csv.gz (UTC).
Diseño: /opt/opciones/docs/superpowers/specs/2026-12-15-grabador-ml-btc-design.md"""
import csv, gzip, io, json, logging, os, time, urllib.request
from datetime import datetime, timezone

RAIZ = os.path.dirname(os.path.abspath(__file__))
CARPETA = os.path.join(RAIZ, "datos", "ml")
NARRADOR = "http://127.0.0.1:8500/oficina/narrador/api/estado?activo=BTC"
API = "https://api.polymarket.us/v1/markets/"
UA = {"User-Agent": "Mozilla/5.0"}
POLVO = 1.0                 # niveles con menos contratos se ignoran
NIVELES = 5
BASE_SEG, MAX_SEG, BUENAS_PARA_VOLVER = 3.0, 60.0, 5
BLOQUE_FILAS, BLOQUE_SEG, LIQ_CADA_SEG = 20, 60, 60
log = logging.getLogger("grabador")

COLUMNAS = (["tipo", "ts_utc", "ventana", "slug", "seg_restantes", "btc_px", "objetivo", "p_up", "lock"]
            + [f"b{i}_{k}" for i in range(1, NIVELES + 1) for k in ("px", "q")]
            + [f"o{i}_{k}" for i in range(1, NIVELES + 1) for k in ("px", "q")]
            + ["bid2", "ask2", "bid10", "ask10", "prof_b", "prof_o", "deseq", "polvo_bid", "polvo_ask", "settlement"])


def _num(a):
    if isinstance(a, dict):
        a = a.get("value")
    try:
        return float(a)
    except (TypeError, ValueError):
        return None


def limpiar(filas):
    """Niveles del libro como (px, qty), sin los de polvo, en el orden del libro."""
    out = []
    for f in filas or []:
        px, q = _num(f.get("px")), _num(f.get("qty")) or 0.0
        if px is not None and q >= POLVO:
            out.append((px, q))
    return out


def precio_para(niveles, n):
    """Primer precio donde la cantidad acumulada llega a n contratos; None si no alcanza."""
    junto = 0.0
    for px, q in niveles:
        junto += q
        if junto >= n:
            return px
    return None


def _vacia(tipo, ts_utc, ventana, slug):
    f = dict.fromkeys(COLUMNAS, "")
    f.update(tipo=tipo, ts_utc=ts_utc, ventana=ventana, slug=slug)
    return f


def _es_polvo(filas):
    q = _num(filas[0].get("qty")) if filas else None
    return 1 if q is not None and q < POLVO else 0


def fila_libro(ts_utc, ventana, V, narr, libro, ahora):
    f = _vacia("libro", ts_utc, ventana, V.get("slug", ""))
    fin = _num(V.get("fin"))
    f["seg_restantes"] = "" if fin is None else round(fin / 1000 - ahora)
    f["btc_px"] = narr.get("px", "")
    obj = V.get("objetivo", narr.get("objetivo"))
    f["objetivo"] = "" if obj is None else obj
    f["p_up"] = "" if V.get("p_up") is None else V["p_up"]
    lock = V.get("lock")
    f["lock"] = lock.get("lado", "") if isinstance(lock, dict) else (lock or "")
    B, O = limpiar(libro.get("bids")), limpiar(libro.get("offers"))
    for pre, niv in (("b", B), ("o", O)):
        for i, (px, q) in enumerate(niv[:NIVELES], 1):
            f[f"{pre}{i}_px"], f[f"{pre}{i}_q"] = px, q
    for k, niv, n in (("bid2", B, 2), ("ask2", O, 2), ("bid10", B, 10), ("ask10", O, 10)):
        p = precio_para(niv, n)
        f[k] = "" if p is None else p
    qb, qo = sum(q for _, q in B[:NIVELES]), sum(q for _, q in O[:NIVELES])
    f["prof_b"], f["prof_o"] = qb, qo
    f["deseq"] = "" if qb + qo == 0 else round((qb - qo) / (qb + qo), 4)
    f["polvo_bid"], f["polvo_ask"] = _es_polvo(libro.get("bids")), _es_polvo(libro.get("offers"))
    return f


def fila_liquidacion(ts_utc, ventana, slug, settlement):
    f = _vacia("liquidacion", ts_utc, ventana, slug)
    f["settlement"] = settlement
    return f


def escribir(filas, dia_utc, carpeta):
    """Agrega las filas al archivo del día (un miembro gzip por bloque); encabezado solo si el archivo es nuevo."""
    if not filas:
        return
    os.makedirs(carpeta, exist_ok=True)
    ruta = os.path.join(carpeta, f"{dia_utc}.csv.gz")
    buf = io.StringIO()
    w = csv.DictWriter(buf, COLUMNAS)
    if not os.path.exists(ruta):
        w.writeheader()
    w.writerows(filas)
    with gzip.open(ruta, "at") as fh:
        fh.write(buf.getvalue())


def espera_siguiente(actual, ok, buenas):
    """(nueva espera, lecturas buenas seguidas). Error: duplica hasta MAX_SEG. 5 buenas seguidas: vuelve a BASE_SEG."""
    if not ok:
        return min(actual * 2, MAX_SEG), 0
    buenas += 1
    if buenas >= BUENAS_PARA_VOLVER:
        return BASE_SEG, 0
    return actual, buenas


def _get(url, timeout):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.load(r)


def _leer_narrador():
    """Estado del Narrador; si está viejo (>10 s) se usan sus ventanas pero sin la señal."""
    narr = _get(NARRADOR, 3)
    if time.time() * 1000 - (narr.get("ts") or 0) > 10000:
        V = {w: {k: v for k, v in (x or {}).items() if k in ("slug", "fin", "objetivo")}
             for w, x in (narr.get("ventanas") or {}).items()}
        return {"ventanas": V}
    return narr


def _liquidar(pendientes, ts):
    filas = []
    for slug, ventana in list(pendientes.items()):
        try:
            s = _num(_get(API + slug + "/settlement", 5).get("settlement"))
        except Exception:
            continue
        if s is not None:
            filas.append(fila_liquidacion(ts, ventana, slug, s))
            del pendientes[slug]
    return filas


def main():
    os.makedirs(CARPETA, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.FileHandler(os.path.join(CARPETA, "grabador.log"))])
    log.info("grabador iniciado")
    espera, buenas, filas = BASE_SEG, 0, []
    t_bloque = t_hora = time.time()
    t_liq, pendientes, actuales, n_hora, err_hora = 0.0, {}, {}, 0, 0
    while True:
        t0 = time.time()
        ahora_utc = datetime.now(timezone.utc)
        ts, ok = ahora_utc.strftime("%Y-%m-%d %H:%M:%S"), True
        try:
            narr = _leer_narrador()
        except Exception as e:
            narr, ok = {"ventanas": {}}, False
            err_hora += 1
            log.warning("Narrador: %s", str(e)[:120])
        for w, V in (narr.get("ventanas") or {}).items():
            slug = (V or {}).get("slug")
            if not slug:
                continue
            ventana = f"{w}m"
            if actuales.get(ventana) not in (None, slug):
                pendientes[actuales[ventana]] = ventana          # la ventana anterior queda para liquidar
            actuales[ventana] = slug
            try:
                libro = _get(API + slug + "/book", 5).get("marketData") or {}
                filas.append(fila_libro(ts, ventana, V, narr, libro, time.time()))
                n_hora += 1
            except Exception as e:
                ok = False
                err_hora += 1
                log.warning("libro %s: %s", slug, (str(e).splitlines() or [type(e).__name__])[0][:120])
        if pendientes and time.time() - t_liq > LIQ_CADA_SEG:
            t_liq = time.time()
            filas += _liquidar(pendientes, ts)
        if len(filas) >= BLOQUE_FILAS or (filas and time.time() - t_bloque > BLOQUE_SEG):
            try:
                escribir(filas, ahora_utc.strftime("%Y-%m-%d"), CARPETA)
                filas = []
            except OSError as e:
                log.warning("no pude escribir: %s", e)
            t_bloque = time.time()
        if time.time() - t_hora > 3600:
            log.info("resumen hora: %s filas de libro, %s errores, espera %.0f s, %s por liquidar",
                     n_hora, err_hora, espera, len(pendientes))
            n_hora, err_hora, t_hora = 0, 0, time.time()
        espera, buenas = espera_siguiente(espera, ok, buenas)
        time.sleep(max(0.0, espera - (time.time() - t0)))


if __name__ == "__main__":
    main()
