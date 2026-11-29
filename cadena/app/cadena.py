#!/usr/bin/env python3
"""cadena v1.1 — Cadena de opciones en vivo desde Webull (vía servicio `datos`).

Calcula por ticker y vencimiento (0DTE / 1DTE):
  - GEX por strike (OI y volumen), GEX total, call wall, put wall, strike de máx. gamma
  - Zero gamma (flip) con Black-Scholes sobre la IV de cada contrato
  - DEX neto
  - Cinta de opciones (ticks con lado B/S) y prima neta CALL/PUT
Solo LEE y publica. No envía órdenes. No toca motor ni Vigía.

API (puerto 8300):
  GET /salud
  GET /api/gex?ticker=SPY
  GET /api/cinta?ticker=SPY
  GET /api/todo
  GET /api/contexto   (premarket / after / overnight, Miedo y Codicia)
"""
import json
import math
import os
import sqlite3
import sys
import threading
import time
import tomllib
import urllib.request
from datetime import datetime, timedelta, date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from zoneinfo import ZoneInfo

VERSION = "cadena v1.1b"
ET = ZoneInfo("America/New_York")
CONFIG = os.environ.get("CADENA_CONFIG", "/config/config.toml")
DB = os.environ.get("CADENA_DB", "/datos/cadena.db")

DEFAULT_CFG = {
    "datos_url": "http://datos:8000/tool",
    "puerto": 8300,
    "tickers": ["SPY", "QQQ", "TSLA", "NVDA"],
    "etfs": ["SPY", "QQQ", "IWM", "DIA"],
    "strikes_por_lado": {"SPY": 20, "QQQ": 20, "TSLA": 15, "NVDA": 15},
    "vencimientos": 2,
    "intervalo_seg": 60,
    "intervalo_fuera_seg": 900,
    "pausa_llamadas_seg": 0.25,
    "cinta_tickers": ["SPY", "QQQ"],
    "cinta_strikes_por_lado": 3,
    "cinta_ticks": 100,
    "cinta_prima_grande": 50000,
    "guardar_historia_cada_min": 5,
    "contexto_tickers": ["SPY", "QQQ", "TSLA", "NVDA"],
    "zero_gamma_rango_pct": 10,
}

ESTADO = {"inicio": time.time(), "ultimo_ciclo": None, "errores": [], "gex": {},
          "cinta": {}, "sentimiento": None, "contexto": {}, "llamadas": 0, "ciclos": 0}
LOCK = threading.Lock()


def log(*a):
    print(datetime.now(ET).strftime("%H:%M:%S"), *a, flush=True)


def cargar_cfg():
    cfg = dict(DEFAULT_CFG)
    try:
        with open(CONFIG, "rb") as f:
            cfg.update(tomllib.load(f))
    except FileNotFoundError:
        log("config.toml no encontrado, uso valores por defecto")
    return cfg


# ---------------------------------------------------------------- datos (Webull)
class ErrorDatos(Exception):
    pass


def tool(cfg, nombre, args, intentos=2):
    cuerpo = json.dumps({"tool": nombre, "args": args}).encode()
    ultimo = None
    for i in range(intentos):
        try:
            req = urllib.request.Request(cfg["datos_url"], data=cuerpo,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=25) as r:
                resp = json.loads(r.read().decode())
            with LOCK:
                ESTADO["llamadas"] += 1
            if not resp.get("ok"):
                raise ErrorDatos(f"{nombre}: {str(resp.get('error', resp))[:200]}")
            data = resp.get("data")
            if isinstance(data, str):
                try:
                    data = json.loads(data)
                except ValueError:
                    pass
            return data
        except ErrorDatos as e:
            ultimo = e
            if "NOT_SUBSCRIBED" in str(e) or "UNSUPPORTED" in str(e):
                break
        except Exception as e:  # red / timeout
            ultimo = ErrorDatos(f"{nombre}: {e}")
        time.sleep(1.5 * (i + 1))
    raise ultimo


def f(x, d=0.0):
    try:
        v = float(x)
        return v if math.isfinite(v) else d
    except (TypeError, ValueError):
        return d


def lotes(lista, n=20):
    for i in range(0, len(lista), n):
        yield lista[i:i + n]


# ---------------------------------------------------------------- Black-Scholes
def bs_gamma(S, K, T, iv, r=0.04):
    if S <= 0 or K <= 0 or T <= 0 or iv <= 0:
        return 0.0
    st = iv * math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * iv * iv) * T) / st
    return math.exp(-0.5 * d1 * d1) / (math.sqrt(2 * math.pi) * S * st)


def anios_hasta(venc: date, ahora: datetime):
    cierre = datetime(venc.year, venc.month, venc.day, 16, 0, tzinfo=ET)
    minutos = max((cierre - ahora).total_seconds() / 60.0, 5.0)
    return minutos / (365.0 * 24 * 60)


# ---------------------------------------------------------------- cadena
CACHE_CONTRATOS = {}  # (ticker, fecha) -> lista de contratos (se renueva cada día)


def categoria(cfg, t):
    return "US_ETF" if t in cfg["etfs"] else "US_STOCK"


def precio_spot(cfg, tickers):
    spots = {}
    for cat in ("US_ETF", "US_STOCK"):
        grupo = [t for t in tickers if categoria(cfg, t) == cat]
        if not grupo:
            continue
        data = tool(cfg, "get_stock_snapshot", {"symbols": ",".join(grupo), "category": cat,
                                                "extend_hour_required": False,
                                                "overnight_required": False})
        for fila in data or []:
            p = f(fila.get("price"))
            if p > 0:
                spots[fila.get("symbol")] = p
        time.sleep(cfg["pausa_llamadas_seg"])
    return spots


def contratos_de(cfg, ticker, fecha: date):
    clave = (ticker, fecha.isoformat())
    if clave in CACHE_CONTRATOS:
        return CACHE_CONTRATOS[clave]
    todos, ultimo = [], None
    for _ in range(10):  # paginación
        args = {"category": "US_OPTION", "underlying_symbols": ticker,
                "start_date": fecha.isoformat(), "end_date": fecha.isoformat(),
                "page_size": 1000}
        if ultimo:
            args["last_instrument_id"] = ultimo
        data = tool(cfg, "get_option_contracts", args) or []
        data = [c for c in data if c.get("expiration_date") == fecha.isoformat()
                and c.get("root_symbol", ticker) == ticker]
        todos.extend(data)
        if len(data) < 1000:
            break
        ultimo = data[-1].get("instrument_id")
        time.sleep(cfg["pausa_llamadas_seg"])
    CACHE_CONTRATOS[clave] = todos
    return todos


def proximos_vencimientos(cfg, ticker, hoy: date, ahora: datetime):
    fechas, d = [], hoy
    if ahora.hour >= 16 and ahora.minute >= 15 or ahora.hour >= 17:
        d = hoy + timedelta(days=1)  # después del cierre, el 0DTE ya venció
    for _ in range(10):
        if d.weekday() < 5:
            if contratos_de(cfg, ticker, d):
                fechas.append(d)
                if len(fechas) >= cfg["vencimientos"]:
                    break
            time.sleep(cfg["pausa_llamadas_seg"])
        d += timedelta(days=1)
    return fechas


def calcular(ticker, S, venc, filas, ahora):
    T = anios_hasta(venc, ahora)
    por_strike = {}
    gex_oi = gex_vol = dex = 0.0
    for c in filas:
        K, tipo = c["strike"], c["tipo"]
        signo = 1.0 if tipo == "CALL" else -1.0
        g, oi, vol = c["gamma"], c["oi"], c["vol"]
        go = signo * g * oi * 100 * S * S * 0.01
        gv = signo * g * vol * 100 * S * S * 0.01
        d = c["delta"] * oi * 100 * S
        gex_oi += go
        gex_vol += gv
        dex += d
        e = por_strike.setdefault(K, {"strike": K, "gex_call": 0.0, "gex_put": 0.0,
                                      "gex_vol": 0.0, "oi_call": 0, "oi_put": 0,
                                      "vol_call": 0, "vol_put": 0, "iv_call": None,
                                      "iv_put": None})
        if tipo == "CALL":
            e["gex_call"] += go; e["oi_call"] += oi; e["vol_call"] += vol; e["iv_call"] = c["iv"]
        else:
            e["gex_put"] += go; e["oi_put"] += oi; e["vol_put"] += vol; e["iv_put"] = c["iv"]
        e["gex_vol"] += gv
    strikes = sorted(por_strike.values(), key=lambda x: x["strike"])
    for e in strikes:
        e["gex_neto"] = e["gex_call"] + e["gex_put"]
        for k in ("gex_call", "gex_put", "gex_vol", "gex_neto"):
            e[k] = round(e[k])

    def mejor(clave, fn=max):
        cand = [e for e in strikes if e[clave] != 0]
        return fn(cand, key=lambda e: e[clave])["strike"] if cand else None

    call_wall = mejor("gex_call", max)
    put_wall = mejor("gex_put", min)
    max_gamma = max(strikes, key=lambda e: abs(e["gex_neto"]))["strike"] if strikes else None

    # zero gamma: GEX total recalculado con BS en una rejilla ±5 %
    def total_en(Sx):
        s = 0.0
        for c in filas:
            if c["iv"] <= 0 or c["oi"] <= 0:
                continue
            signo = 1.0 if c["tipo"] == "CALL" else -1.0
            s += signo * bs_gamma(Sx, c["strike"], T, c["iv"]) * c["oi"] * 100 * Sx * Sx * 0.01
        return s

    zero_gamma, curva = None, []
    rango = int(ZG_RANGO[0]) * 10
    pasos = [S * (1 + i / 1000.0) for i in range(-rango, rango + 1, 2)]
    valores = [total_en(x) for x in pasos]
    curva = [{"precio": round(x, 2), "gex": round(v)} for x, v in zip(pasos, valores)]
    cruces = []
    for i in range(1, len(pasos)):
        a, b = valores[i - 1], valores[i]
        if a == 0 or (a < 0) != (b < 0):
            x = pasos[i - 1] + (pasos[i] - pasos[i - 1]) * (abs(a) / (abs(a) + abs(b) or 1))
            cruces.append(x)
    if cruces:
        zero_gamma = round(min(cruces, key=lambda x: abs(x - S)), 2)

    return {
        "vencimiento": venc.isoformat(),
        "dte": (venc - ahora.date()).days,
        "spot": S,
        "gex_total_oi": round(gex_oi),
        "gex_total_vol": round(gex_vol),
        "dex_neto": round(dex),
        "regimen": "POSITIVO" if gex_oi >= 0 else "NEGATIVO",
        "call_wall": call_wall,
        "put_wall": put_wall,
        "max_gamma": max_gamma,
        "zero_gamma": zero_gamma,
        "dist_zero_gamma_pct": round((S - zero_gamma) / S * 100, 3) if zero_gamma else None,
        "contratos": len(filas),
        "strikes": strikes,
        "curva_zero_gamma": curva,
    }


def leer_cadena(cfg, ticker, S, venc):
    contratos = contratos_de(cfg, ticker, venc)
    strikes = sorted({f(c.get("strike_price")) for c in contratos})
    if not strikes:
        return [], {}
    n = int(cfg["strikes_por_lado"].get(ticker, 15))
    cerca = min(range(len(strikes)), key=lambda i: abs(strikes[i] - S))
    elegidos = set(strikes[max(0, cerca - n): cerca + n + 1])
    simbolos = [c["symbol"] for c in contratos if f(c.get("strike_price")) in elegidos]
    tipos = {c["symbol"]: c.get("option_type") for c in contratos}
    filas = []
    for lote in lotes(simbolos, 20):
        data = tool(cfg, "get_option_snapshot", {"symbols": ",".join(lote),
                                                 "category": "US_OPTION"}) or []
        for s in data:
            sym = s.get("symbol")
            filas.append({
                "symbol": sym, "tipo": tipos.get(sym) or ("CALL" if "C" in sym[-9:-8] else "PUT"),
                "strike": f(s.get("strike_price")), "gamma": f(s.get("gamma")),
                "delta": f(s.get("delta")), "iv": f(s.get("imp_vol")),
                "oi": f(s.get("open_interest")), "vol": f(s.get("volume")),
                "bid": f(s.get("bid")), "ask": f(s.get("ask")), "precio": f(s.get("price")),
                "retraso": s.get("delay_minutes"),
            })
        time.sleep(cfg["pausa_llamadas_seg"])
    return filas, tipos


# ---------------------------------------------------------------- cinta
VISTOS = {}  # symbol -> último time visto


def leer_cinta(cfg, db, ticker, S, filas):
    hoy = datetime.now(ET).date().isoformat()
    n = int(cfg["cinta_strikes_por_lado"])
    strikes = sorted({r["strike"] for r in filas})
    if not strikes:
        return
    cerca = min(range(len(strikes)), key=lambda i: abs(strikes[i] - S))
    elegidos = set(strikes[max(0, cerca - n): cerca + n + 1])
    nuevos = []
    for r in filas:
        if r["strike"] not in elegidos:
            continue
        try:
            data = tool(cfg, "get_option_tick", {"symbol": r["symbol"], "category": "US_OPTION",
                                                 "count": str(cfg["cinta_ticks"])}) or {}
        except ErrorDatos as e:
            registrar_error(str(e)); continue
        ticks = data.get("result", []) if isinstance(data, dict) else []
        ultimo = VISTOS.get(r["symbol"], 0)
        maxt = ultimo
        for t in ticks:
            ts = int(f(t.get("time")))
            if ts <= ultimo:
                continue
            maxt = max(maxt, ts)
            if datetime.fromtimestamp(ts / 1000, ET).date().isoformat() != hoy:
                continue
            vol, precio = f(t.get("volume")), f(t.get("price"))
            nuevos.append((ts, ticker, r["symbol"], r["tipo"], r["strike"],
                           t.get("side", "N"), precio, vol, round(precio * vol * 100, 2)))
        VISTOS[r["symbol"]] = maxt
        time.sleep(cfg["pausa_llamadas_seg"])
    if nuevos:
        db.executemany("INSERT INTO cinta VALUES (?,?,?,?,?,?,?,?,?)", nuevos)
        db.commit()


def resumen_cinta(cfg, db, ticker):
    hoy0 = datetime.now(ET).replace(hour=0, minute=0, second=0, microsecond=0)
    desde = int(hoy0.timestamp() * 1000)
    q = db.execute("""SELECT tipo, lado, SUM(prima), SUM(vol), COUNT(*) FROM cinta
                      WHERE ticker=? AND ts>=? GROUP BY tipo, lado""", (ticker, desde)).fetchall()
    p = {f"{t}_{l}": {"prima": round(s or 0), "contratos": round(v or 0), "ticks": n}
         for t, l, s, v, n in q}
    g = lambda k: p.get(k, {}).get("prima", 0)
    neto = g("CALL_B") - g("CALL_S") + g("PUT_S") - g("PUT_B")
    grandes = db.execute("""SELECT ts, symbol, tipo, strike, lado, precio, vol, prima FROM cinta
                            WHERE ticker=? AND ts>=? AND prima>=? ORDER BY ts DESC LIMIT 25""",
                         (ticker, desde, cfg["cinta_prima_grande"])).fetchall()
    return {
        "lados": p,
        "prima_neta_alcista": round(neto),
        "sesgo": "CALL" if neto > 0 else ("PUT" if neto < 0 else "NEUTRO"),
        "grandes": [{"hora": datetime.fromtimestamp(t / 1000, ET).strftime("%H:%M:%S"),
                     "symbol": s, "tipo": ti, "strike": k, "lado": l, "precio": pr,
                     "contratos": v, "prima": pm} for t, s, ti, k, l, pr, v, pm in grandes],
        "nota": "B = pegado al ask (agresor comprador), S = al bid. prima_neta_alcista = CALL_B - CALL_S + PUT_S - PUT_B",
    }


# ---------------------------------------------------------------- base
def abrir_db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    db = sqlite3.connect(DB, check_same_thread=False)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""CREATE TABLE IF NOT EXISTS cinta (ts INTEGER, ticker TEXT, symbol TEXT,
                  tipo TEXT, strike REAL, lado TEXT, precio REAL, vol REAL, prima REAL)""")
    db.execute("CREATE INDEX IF NOT EXISTS i_cinta ON cinta(ticker, ts)")
    db.execute("""CREATE TABLE IF NOT EXISTS gex_historia (ts INTEGER, ticker TEXT,
                  vencimiento TEXT, spot REAL, gex_oi REAL, gex_vol REAL, dex REAL,
                  call_wall REAL, put_wall REAL, max_gamma REAL, zero_gamma REAL, json TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS i_gex ON gex_historia(ticker, ts)")
    db.commit()
    return db


def registrar_error(msg):
    log("ERROR", msg)
    with LOCK:
        ESTADO["errores"] = (ESTADO["errores"] + [{"hora": datetime.now(ET).strftime("%H:%M:%S"),
                                                   "error": msg[:300]}])[-20:]


def en_mercado(ahora):
    if ahora.weekday() >= 5:
        return False
    m = ahora.hour * 60 + ahora.minute
    return 9 * 60 + 25 <= m <= 16 * 60 + 15


ULTIMA_HISTORIA = {}
ZG_RANGO = [10]
OVN_OK = [True]


def leer_contexto(cfg):
    """Precio extendido (pre/after) y nocturno (OVN) — sirve como ES/NQ gratis."""
    ahora = datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S")
    out = {}
    for cat in ("US_ETF", "US_STOCK"):
        grupo = [t for t in cfg["contexto_tickers"] if categoria(cfg, t) == cat]
        if not grupo:
            continue
        args = {"symbols": ",".join(grupo), "category": cat,
                "extend_hour_required": True, "overnight_required": OVN_OK[0]}
        try:
            data = tool(cfg, "get_stock_snapshot", args) or []
        except ErrorDatos as e:
            if "NIGHT" not in str(e) or not OVN_OK[0]:
                raise
            OVN_OK[0] = False  # la clave no tiene sesión nocturna: seguir sin ella
            args["overnight_required"] = False
            data = tool(cfg, "get_stock_snapshot", args) or []
        for r in data:
            cierre = f(r.get("close"))
            ext, ovn = f(r.get("extend_hour_last_price")), f(r.get("ovn_price"))
            t_ext = int(f(r.get("extend_hour_last_trade_time")))
            t_ovn = int(f(r.get("ovn_last_trade_time")))
            vivo, fuente = cierre, "cierre"
            if ext and t_ext >= t_ovn:
                vivo, fuente = ext, "extendido"
            if ovn and t_ovn > t_ext:
                vivo, fuente = ovn, "nocturno"
            out[r.get("symbol")] = {
                "cierre": cierre, "precio_vivo": vivo, "fuente": fuente,
                "cambio_vs_cierre_pct": round((vivo - cierre) / cierre * 100, 3) if cierre else None,
                "extendido": {"precio": ext or None, "cambio_pct": round(f(r.get("extend_hour_change_ratio")) * 100, 3),
                              "volumen": f(r.get("extend_hour_volume")), "max": f(r.get("extend_hour_high")) or None,
                              "min": f(r.get("extend_hour_low")) or None},
                "nocturno": {"precio": ovn or None, "cambio_pct": round(f(r.get("ovn_change_ratio")) * 100, 3),
                             "volumen": f(r.get("ovn_volume")), "max": f(r.get("ovn_high")) or None,
                             "min": f(r.get("ovn_low")) or None},
                "estado": r.get("trade_status"), "hora": ahora,
            }
        time.sleep(cfg["pausa_llamadas_seg"])
    return out



# patas-panel v1 — los MISMOS contratos que usa el panel de gatillos:
# 3 vencimientos + el primer mensual; todos los strikes a ±1% y múltiplos de 5 hasta ±4%.
CACHE_PATAS_VENC = {}   # ticker -> (t, {fecha: mensual}, hoy)
CACHE_PATAS_CONTR = {}  # (ticker, fecha) -> (t, contratos, lo, hi)


def _contratos_rango(cfg, t, gte, lte, fecha=None):
    args = {"category": "US_OPTION", "underlying_symbols": t, "strike_price_gte": str(gte),
            "strike_price_lte": str(lte), "page_size": 1000}
    if fecha:
        args["start_date"] = fecha
        args["end_date"] = fecha
    return tool(cfg, "get_option_contracts", args) or []


def leer_patas_panel(cfg, t, S, ahora):
    pausa = cfg["pausa_llamadas_seg"]
    hoy = ahora.date().isoformat()
    c = CACHE_PATAS_VENC.get(t)
    if not c or time.time() - c[0] > 1800 or c[2] != hoy:
        fechas = {}
        for x in _contratos_rango(cfg, t, math.floor(S * 0.975), math.ceil(S * 1.025)):
            d = x.get("expiration_date") or ""
            if d >= hoy and x.get("root_symbol") == t:
                fechas[d] = fechas.get(d) or x.get("expired_cycle") == "MONTHLY"
        c = (time.time(), fechas, hoy)
        CACHE_PATAS_VENC[t] = c
        time.sleep(pausa)
    fechas = c[1]
    todas = sorted(fechas)
    if not todas:
        raise ErrorDatos(f"{t}: sin vencimientos (patas)")
    exps = todas[:3]
    mensual = next((d for d in todas if fechas[d]), None)
    if mensual and mensual not in exps:
        exps.append(mensual)
    near, far = S * 0.01, S * 0.04

    def keep(k):
        return abs(k - S) <= near or (abs(k - S) <= far and abs(k / 5 - round(k / 5)) < 1e-9)

    syms = []
    for d in exps:
        cc = CACHE_PATAS_CONTR.get((t, d))
        if not cc or time.time() - cc[0] > 1800 or not (cc[2] <= S - far and S + far <= cc[3]):
            lo, hi = math.floor(S * 0.94), math.ceil(S * 1.06)
            lista = [x for x in _contratos_rango(cfg, t, lo, hi, d)
                     if x.get("expiration_date") == d and x.get("root_symbol") == t]
            cc = (time.time(), lista, lo, hi)
            CACHE_PATAS_CONTR[(t, d)] = cc
            time.sleep(pausa)
        for x in cc[1]:
            k = f(x.get("strike_price"))
            if keep(k):
                syms.append({"sym": x.get("symbol"), "exp": d.replace("-", ""), "strike": k,
                             "type": x.get("option_type")})
    if not syms:
        raise ErrorDatos(f"{t}: sin contratos (patas)")
    by = {x["sym"]: x for x in syms}
    legs = []
    for lote in lotes(syms, 20):
        data = tool(cfg, "get_option_snapshot", {"category": "US_OPTION",
                                                 "symbols": ",".join(x["sym"] for x in lote)}) or []
        for q in data:
            j = by.get(q.get("symbol"))
            if not j:
                continue
            dl = q.get("delta")
            legs.append({"exp": j["exp"], "strike": j["strike"], "type": j["type"],
                         "oi": f(q.get("open_interest")), "gamma": f(q.get("gamma")),
                         "iv": f(q.get("imp_vol")) or None, "vol": f(q.get("volume")),
                         "prem": f(q.get("deal_amount")),
                         "delta": f(dl)})  # igual que Number() del panel: vacío → 0 (finishGex usa Black-Scholes)
        time.sleep(pausa)
    if not legs:
        raise ErrorDatos(f"{t}: snapshots vacíos (patas)")
    return {"ticker": t, "spot": S, "exps": exps, "syms": syms, "legs": legs,
            "ts": int(time.time()), "hora": ahora.strftime("%Y-%m-%d %H:%M:%S")}


def ciclo(cfg, db):
    ahora = datetime.now(ET)
    hoy = ahora.date()
    for k in [k for k in CACHE_CONTRATOS if k[1] < hoy.isoformat()]:
        CACHE_CONTRATOS.pop(k, None)
    spots = precio_spot(cfg, cfg["tickers"])
    try:
        ctx = leer_contexto(cfg)
        with LOCK:
            ESTADO["contexto"] = ctx
    except ErrorDatos as e:
        registrar_error(f"contexto: {e}")
    for t in cfg["tickers"]:
        S = spots.get(t)
        if not S:
            registrar_error(f"{t}: sin precio spot"); continue
        try:
            vencs = proximos_vencimientos(cfg, t, hoy, ahora)
            res = {"ticker": t, "spot": S, "hora": ahora.strftime("%Y-%m-%d %H:%M:%S"),
                   "vencimientos": []}
            todas = []
            for v in vencs:
                filas, _ = leer_cadena(cfg, t, S, v)
                if not filas:
                    continue
                todas.append((v, filas))
                res["vencimientos"].append(calcular(t, S, v, filas, ahora))
            if res["vencimientos"]:
                r0 = res["vencimientos"][0]
                res["resumen"] = {k: r0[k] for k in ("vencimiento", "regimen", "gex_total_oi",
                                                     "gex_total_vol", "dex_neto", "call_wall",
                                                     "put_wall", "max_gamma", "zero_gamma",
                                                     "dist_zero_gamma_pct")}
                res["retraso_min"] = max((x.get("retraso") or 0) for x in todas[0][1])
                vivo = ESTADO.get("contexto", {}).get(t, {}).get("precio_vivo")
                if vivo:
                    res["resumen"]["precio_vivo"] = vivo
                    for k in ("call_wall", "put_wall", "zero_gamma"):
                        if res["resumen"].get(k):
                            res["resumen"][f"dist_{k}_pct"] = round((vivo - res["resumen"][k]) / vivo * 100, 3)
            with LOCK:
                ESTADO["gex"][t] = res
            if t in cfg["cinta_tickers"] and todas and en_mercado(ahora):
                leer_cinta(cfg, db, t, S, todas[0][1])
            if t in cfg["cinta_tickers"]:
                with LOCK:
                    ESTADO["cinta"][t] = resumen_cinta(cfg, db, t)
            cada = cfg["guardar_historia_cada_min"] * 60
            if res["vencimientos"] and time.time() - ULTIMA_HISTORIA.get(t, 0) >= cada and en_mercado(ahora):
                ULTIMA_HISTORIA[t] = time.time()
                for v in res["vencimientos"]:
                    db.execute("INSERT INTO gex_historia VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                               (int(time.time()), t, v["vencimiento"], S, v["gex_total_oi"],
                                v["gex_total_vol"], v["dex_neto"], v["call_wall"], v["put_wall"],
                                v["max_gamma"], v["zero_gamma"],
                                json.dumps({"strikes": v["strikes"]})))
                db.commit()
        except ErrorDatos as e:
            registrar_error(f"{t}: {e}")
    # patas-panel v1: contratos del panel para el motor
    if cfg.get("patas_panel", True):
        for t in cfg.get("patas_tickers", cfg["tickers"]):
            S = spots.get(t)
            if not S:
                continue
            try:
                p = leer_patas_panel(cfg, t, S, ahora)
                with LOCK:
                    ESTADO.setdefault("patas", {})[t] = p
            except ErrorDatos as e:
                registrar_error(f"patas {t}: {e}")
    # sentimiento (una vez por hora)
    s = ESTADO.get("sentimiento")
    if not s or time.time() - s.get("_t", 0) > 3600:
        try:
            d = tool(cfg, "get_fear_and_greed", {}) or {}
            cur = d.get("current", {})
            with LOCK:
                ESTADO["sentimiento"] = {"indice": cur.get("fear_greed_index"),
                                         "grado": cur.get("grade"), "fecha": cur.get("date"),
                                         "_t": time.time()}
        except ErrorDatos as e:
            registrar_error(f"sentimiento: {e}")
    with LOCK:
        ESTADO["ultimo_ciclo"] = datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S")
        ESTADO["ciclos"] += 1


def bucle(cfg, db):
    while True:
        t0 = time.time()
        try:
            ciclo(cfg, db)
        except Exception as e:
            registrar_error(f"ciclo: {e!r}")
        espera = cfg["intervalo_seg"] if en_mercado(datetime.now(ET)) else cfg["intervalo_fuera_seg"]
        time.sleep(max(5, espera - (time.time() - t0)))


# ---------------------------------------------------------------- API
class Api(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def enviar(self, obj, code=200):
        cuerpo = json.dumps(obj, ensure_ascii=False, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        t = (q.get("ticker", [""])[0] or "").upper()
        with LOCK:
            if u.path == "/salud":
                return self.enviar({"ok": True, "version": VERSION,
                                    "ultimo_ciclo": ESTADO["ultimo_ciclo"],
                                    "ciclos": ESTADO["ciclos"], "llamadas": ESTADO["llamadas"],
                                    "tickers": sorted(ESTADO["gex"]),
                                    "errores": ESTADO["errores"][-5:]})
            if u.path == "/api/gex":
                if t not in ESTADO["gex"]:
                    return self.enviar({"ok": False, "error": f"sin datos de {t or '?'}"}, 404)
                return self.enviar({"ok": True, **ESTADO["gex"][t]})
            if u.path == "/api/patas":  # patas-panel v1
                p = ESTADO.get("patas", {}).get(t)
                if not p:
                    return self.enviar({"ok": False, "error": f"sin patas de {t or '?'}"}, 404)
                return self.enviar({"ok": True, **p})
            if u.path == "/api/cinta":
                if t not in ESTADO["cinta"]:
                    return self.enviar({"ok": False, "error": f"sin cinta de {t or '?'}"}, 404)
                return self.enviar({"ok": True, "ticker": t, **ESTADO["cinta"][t]})
            if u.path == "/api/contexto":
                return self.enviar({"ok": True, "sentimiento": ESTADO["sentimiento"],
                                    "tickers": ESTADO["contexto"]})
            if u.path == "/api/todo":
                return self.enviar({"ok": True, "ultimo_ciclo": ESTADO["ultimo_ciclo"],
                                    "sentimiento": ESTADO["sentimiento"],
                                    "contexto": {k: {kk: v[kk] for kk in ("precio_vivo", "fuente", "cambio_vs_cierre_pct")}
                                                 for k, v in ESTADO["contexto"].items()},
                                    "resumen": {k: {"spot": v.get("spot"), **v.get("resumen", {})}
                                                for k, v in ESTADO["gex"].items()},
                                    "cinta": {k: {kk: v[kk] for kk in ("prima_neta_alcista", "sesgo")}
                                              for k, v in ESTADO["cinta"].items()}})
        self.enviar({"ok": False, "error": "ruta no encontrada"}, 404)


# ---------------------------------------------------------------- prueba
def probar(cfg):
    """Prueba rápida: ¿el servicio datos responde a las herramientas de opciones?"""
    ahora = datetime.now(ET)
    spots = precio_spot(cfg, ["SPY"])
    S = spots.get("SPY")
    print("spot SPY:", S)
    if not S:
        print("FALLO: sin precio de SPY"); return 1
    vencs = proximos_vencimientos(cfg, "SPY", ahora.date(), ahora)
    print("vencimientos:", [v.isoformat() for v in vencs])
    if not vencs:
        print("FALLO: get_option_contracts no devolvió vencimientos"); return 1
    cfg = dict(cfg, strikes_por_lado={"SPY": 2})
    filas, _ = leer_cadena(cfg, "SPY", S, vencs[0])
    print("contratos leídos:", len(filas))
    if not filas:
        print("FALLO: get_option_snapshot no devolvió datos"); return 1
    r = filas[0]
    print("ejemplo:", r["symbol"], "gamma", r["gamma"], "iv", r["iv"], "oi", r["oi"],
          "retraso", r["retraso"])
    print("OK")
    return 0


def main():
    cfg = cargar_cfg()
    if "--probar" in sys.argv:
        try:
            sys.exit(probar(cfg))
        except ErrorDatos as e:
            print("FALLO:", e); sys.exit(1)
    ZG_RANGO[0] = cfg.get("zero_gamma_rango_pct", 10)
    db = abrir_db()
    threading.Thread(target=bucle, args=(cfg, db), daemon=True).start()
    log(f"{VERSION} escuchando en :{cfg['puerto']}")
    ThreadingHTTPServer(("0.0.0.0", int(cfg["puerto"])), Api).serve_forever()


if __name__ == "__main__":
    main()
