#!/usr/bin/env python3
"""flujo v1 (26-dic-2026) — graba lo que le falta a los gatillos en BTC: agresores y GEX.
SOLO LEE (API públicas, sin claves, sin órdenes). Todo en UTC, en datos/flujo/:
  trades-AAAA-MM-DD.csv.gz    cada operación de Coinbase BTC-USD: ts_ms, id, agresor (C = atacó comprando, V = vendiendo), precio, btc
  gex-AAAA-MM-DD.csv.gz       cada 5 min, resumen del GEX de las opciones de BTC en Deribit (USD por 1 % de movimiento)
  opciones-AAAA-MM-DD.csv.gz  cada 15 min, contrato por contrato (interés abierto e IV) para poder recalcular el GEX
Al leer los trades hay que quitar repetidos por id: si se corta entre escribir y guardar el estado, el último bloque se repite.
Signo del GEX: CALL suma y PUT resta (supuesto habitual; en BTC no se sabe de qué lado está el creador de mercado)."""
import csv, gzip, io, json, logging, math, os, signal, time, urllib.request
from datetime import datetime, timezone

CARPETA = os.path.join(os.environ.get("FLUJO_RAIZ", "/opt/polymarket"), "datos", "flujo")
ESTADO = os.path.join(CARPETA, "estado.json")
CB = "https://api.exchange.coinbase.com/products/BTC-USD/trades?limit=1000"
DERIBIT = "https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency=BTC&kind=option"
UA = {"User-Agent": "grabador-flujo/1"}
CADA_S, GEX_S, OPC_S = 5, 300, 900
PAGINAS_MAX = 200        # tras un corte recupera hasta 200 mil operaciones; si falta más, queda anotado como hueco
CERCA_DIAS = 7
ASENTAR_MS = 10_000     # Coinbase a veces publica una operación después que la siguiente: solo se guardan las de hace 10 s o más
ANIO_S = 365 * 86400
C_TRADES = ["ts_ms", "id", "agresor", "precio", "btc"]
C_GEX = ["ts_ms", "spot", "neto", "neto_7d", "flip", "muro_call", "muro_put", "oi_call", "oi_put", "contratos"]
C_OPC = ["ts_ms", "contrato", "oi", "iv", "subyacente"]
log = logging.getLogger("flujo")
seguir = True


def pedir(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=10) as r:
        return json.load(r)


def dia(ts_ms):
    return datetime.fromtimestamp(ts_ms / 1000, timezone.utc).strftime("%Y-%m-%d")


# ---------- operaciones de Coinbase
def convertir(t):
    """`side` de Coinbase es el de la orden que esperaba en el libro: sell = alguien atacó comprando."""
    ts = datetime.fromisoformat(t["time"].replace("Z", "+00:00")).timestamp()
    return {"ts_ms": round(ts * 1000), "id": int(t["trade_id"]), "agresor": "C" if t["side"] == "sell" else "V",
            "precio": float(t["price"]), "btc": t["size"]}


def nuevas(ultimo, leer=pedir, paginas=PAGINAS_MAX, pausa=0.15, hasta_ms=None):
    """(operaciones con id > ultimo en orden, cuántas faltaron). Sin `ultimo` trae solo la página más reciente."""
    vistas, cursor = {}, None
    for n in range(paginas):
        lote = [convertir(t) for t in leer(CB + (f"&after={cursor}" if cursor else ""))]
        if not lote:
            break
        for t in lote:
            if ultimo is None or t["id"] > ultimo:
                vistas[t["id"]] = t
        cursor = min(t["id"] for t in lote)
        if ultimo is None or cursor <= ultimo + 1:
            break
        time.sleep(pausa)
    filas = [vistas[k] for k in sorted(vistas)]
    while hasta_ms and filas and filas[-1]["ts_ms"] > hasta_ms:
        filas.pop()          # aún recientes: se vuelven a leer en la próxima vuelta
    base = filas[0]["id"] - 1 if filas and ultimo is None else ultimo
    return filas, (filas[-1]["id"] - base - len(filas)) if filas else 0


# ---------- GEX de Deribit
def contrato(nombre):
    """BTC-29JAN27-90000-C -> (vencimiento en s UTC, strike, 'C'). Deribit vence a las 08:00 UTC."""
    _, f, k, tipo = nombre.split("-")
    v = datetime.strptime(f, "%d%b%y").replace(hour=8, tzinfo=timezone.utc).timestamp()
    return v, float(k), tipo


def preparar(crudo, ahora_s):
    out = []
    for o in crudo:
        if not o.get("open_interest") or not o.get("mark_iv") or not o.get("underlying_price"):
            continue
        v, k, tipo = contrato(o["instrument_name"])
        if v > ahora_s:
            out.append({"k": k, "tipo": tipo, "T": (v - ahora_s) / ANIO_S, "oi": o["open_interest"], "iv": o["mark_iv"] / 100,
                        "base": o["underlying_price"] / o["estimated_delivery_price"]})   # futuro de ese vencimiento / índice
    return out


def gex(c, spot):
    """USD de delta que cambia por 1 % de movimiento (1 contrato = 1 BTC). CALL +, PUT −."""
    F, s = spot * c["base"], c["iv"] * math.sqrt(c["T"])
    d1 = (math.log(F / c["k"]) + s * s / 2) / s
    gamma = math.exp(-d1 * d1 / 2) / math.sqrt(2 * math.pi) / (F * s)
    return (1 if c["tipo"] == "C" else -1) * c["oi"] * gamma * spot * spot * 0.01


def flip(cs, spot, rango=0.20, pasos=80):
    """Precio más cercano donde el GEX neto cambia de signo (±20 %); None si no cambia."""
    P = [spot * (1 - rango + 2 * rango * i / pasos) for i in range(pasos + 1)]
    G = [sum(gex(c, p) for c in cs) for p in P]
    cruces = [P[i] + (P[i + 1] - P[i]) * G[i] / (G[i] - G[i + 1]) for i in range(pasos) if G[i] * G[i + 1] < 0]
    return min(cruces, key=lambda p: abs(p - spot)) if cruces else None


def resumen_gex(cs, spot, ts_ms):
    por = {"C": {}, "P": {}}
    for c in cs:
        por[c["tipo"]][c["k"]] = por[c["tipo"]].get(c["k"], 0) + abs(gex(c, spot))
    muro = lambda t: max(por[t], key=por[t].get) if por[t] else None
    f = flip(cs, spot)
    oi = lambda t: round(sum(c["oi"] for c in cs if c["tipo"] == t), 1)
    return {"ts_ms": ts_ms, "spot": round(spot, 2), "neto": round(sum(gex(c, spot) for c in cs)),
            "neto_7d": round(sum(gex(c, spot) for c in cs if c["T"] * 365 <= CERCA_DIAS)), "flip": round(f, 1) if f else None,
            "muro_call": muro("C"), "muro_put": muro("P"), "oi_call": oi("C"), "oi_put": oi("P"), "contratos": len(cs)}


# ---------- archivos
def escribir(nombre, columnas, filas, carpeta=None):
    carpeta = carpeta or CARPETA
    por_dia = {}
    for f in filas:
        por_dia.setdefault(dia(f["ts_ms"]), []).append(f)
    for d, F in por_dia.items():
        ruta = os.path.join(carpeta, f"{nombre}-{d}.csv.gz")
        buf = io.StringIO()
        w = csv.DictWriter(buf, columnas)
        if not os.path.exists(ruta):
            w.writeheader()
        w.writerows([{k: ("" if f[k] is None else f[k]) for k in columnas} for f in F])
        with gzip.open(ruta, "at") as fh:
            fh.write(buf.getvalue())


def guardar_estado(d):
    with open(ESTADO + ".tmp", "w") as f:
        json.dump(d, f)
    os.replace(ESTADO + ".tmp", ESTADO)


def parar(*_):
    global seguir
    seguir = False


def main():
    os.makedirs(CARPETA, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=[logging.FileHandler(os.path.join(CARPETA, "grabador.log"))])
    signal.signal(signal.SIGTERM, parar)
    signal.signal(signal.SIGINT, parar)
    try:
        ultimo = json.load(open(ESTADO)).get("ultimo_id")
    except (OSError, ValueError):
        ultimo = None
    log.info("grabador de flujo iniciado (solo lectura) · último id %s", ultimo)
    cola, visto, t_disco, t_gex, t_opc, t_hora = [], ultimo, time.time(), 0, 0, time.time()
    cuenta, errores, ult_gex = 0, 0, None
    while seguir:
        t0 = time.time()
        try:
            filas, faltan = nuevas(visto, hasta_ms=int(t0 * 1000) - ASENTAR_MS)
            if faltan:
                log.warning("hueco: faltan %d operaciones antes de %s", faltan, filas[-1]["id"])
            if filas:
                cola += filas
                visto = filas[-1]["id"]
        except Exception as e:  # noqa: BLE001 — la siguiente vuelta recupera lo que faltó
            errores += 1
            log.warning("Coinbase: %s", str(e)[:160])
        if t0 - t_gex >= GEX_S:
            t_gex = t0
            try:
                crudo, ts = pedir(DERIBIT)["result"], int(time.time() * 1000)
                cs = preparar(crudo, ts / 1000)
                if not cs:
                    raise ValueError("Deribit no devolvió contratos válidos")
                ult_gex = resumen_gex(cs, crudo[0]["estimated_delivery_price"], ts)
                escribir("gex", C_GEX, [ult_gex])
                if t0 - t_opc >= OPC_S:
                    t_opc = t0
                    escribir("opciones", C_OPC, [{"ts_ms": ts, "contrato": o["instrument_name"], "oi": o["open_interest"], "iv": o["mark_iv"],
                                                  "subyacente": o["underlying_price"]} for o in crudo if o.get("open_interest")])
            except Exception as e:  # noqa: BLE001
                errores += 1
                log.warning("Deribit: %s", str(e)[:160])
        if time.time() - t_disco > 60 or not seguir:
            try:
                escribir("trades", C_TRADES, cola)
                cuenta, cola = cuenta + len(cola), []
                guardar_estado({"ts": int(time.time() * 1000), "ultimo_id": visto, "gex": ult_gex})
            except OSError as e:
                errores += 1
                log.warning("no pude escribir: %s", e)
            t_disco = time.time()
        if time.time() - t_hora > 3600:
            log.info("resumen hora: %d operaciones, %d errores", cuenta, errores)
            cuenta, errores, t_hora = 0, 0, time.time()
        fin = t0 + CADA_S
        while seguir and time.time() < fin:
            time.sleep(0.25)
    escribir("trades", C_TRADES, cola)
    guardar_estado({"ts": int(time.time() * 1000), "ultimo_id": visto, "gex": ult_gex})
    log.info("grabador detenido, todo guardado")


if __name__ == "__main__":
    main()
