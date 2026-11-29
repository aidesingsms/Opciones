"""
Analista a pedido (/analiza TICKER [pregunta]) y plan pre-mercado (/plan) del Vigía.

Junta en un paquete compacto todo lo que hay en el VPS sobre un ticker:
precio y rango del día, velas de 5 min (VWAP, EMAs, máximos/mínimos por tramo),
planes y traza del motor (entradas CALL/PUT, muros GEX), gatillos del día y su resultado,
noticias (Webull con sentimiento + las que registró el motor), earnings y calendario macro.
La IA redacta; los números salen del código.
"""
import json, re, time, urllib.request
from datetime import timedelta

import bot as B

ETFS = {"SPY", "QQQ", "IWM"}


# ----------------------------------------------------------------- acceso a Webull vía el servicio datos
def tool(vig, nombre, args, ttl=60):
    """POST /tool al servicio datos, con caché simple (no gastar cuota de Webull)."""
    cache = vig.__dict__.setdefault("_cache_tool", {})
    k = nombre + json.dumps(args, sort_keys=True)
    hit = cache.get(k)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    url = vig.cfg["fuentes"].get("datos_url", "http://datos:8000").rstrip("/") + "/tool"
    req = urllib.request.Request(url, data=json.dumps({"tool": nombre, "args": args}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        j = json.loads(r.read().decode())
    if not j.get("ok"):
        raise RuntimeError(f"{nombre}: {j.get('code')} {j.get('message')}")
    cache[k] = (time.time(), j["data"])
    return j["data"]


def lista(x):
    if isinstance(x, list):
        return x
    if isinstance(x, dict):
        return x.get("result") or x.get("data") or x.get("list") or []
    return []


def num(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def snapshot(vig, tk):
    cat = "US_ETF" if tk in ETFS else "US_STOCK"
    q = next((x for x in lista(tool(vig, "get_stock_snapshot", {"symbols": tk, "category": cat,
                                                                  "extend_hour_required": True}, 15))
              if isinstance(x, dict) and x.get("symbol") == tk), {})
    pc = num(q.get("pre_close"))
    p = num(q.get("price") or q.get("close"))
    ext = num(q.get("extend_hour_last_price"))
    return {"precio": p, "cierre_previo": pc, "max_dia": num(q.get("high")), "min_dia": num(q.get("low")),
            "apertura": num(q.get("open")), "volumen": num(q.get("volume")),
            "cambio_pct": round((p / pc - 1) * 100, 2) if p and pc else None,
            "extendido": ext, "extendido_pct": round((ext / pc - 1) * 100, 2) if ext and pc else None}


def velas_5m(vig, tk, n=160):
    res = tool(vig, "get_stock_bars", {"symbols": [tk], "category": "US_STOCK", "timespan": "M5", "count": str(n),
                                       "trading_sessions": "RTH", "real_time_required": True}, 60)
    filas = next((x.get("result") or [] for x in lista(res) if isinstance(x, dict) and x.get("symbol") == tk), [])
    v = []
    for b in filas:
        c = num(b.get("close"))
        if c is None:
            continue
        t = B.parse_ts(b.get("time"))
        v.append({"t": t, "o": num(b.get("open")), "h": num(b.get("high")), "l": num(b.get("low")), "c": c,
                  "v": num(b.get("volume")) or 0})
    return sorted(v, key=lambda b: b["t"] or 0)


def ema(xs, n):
    if not xs:
        return None
    k, e = 2 / (n + 1), xs[0]
    for x in xs[1:]:
        e = x * k + e * (1 - k)
    return e


def resumen_velas(v):
    """Hoy: VWAP, EMAs, tramos de 30 min, máximo/mínimo con hora y las últimas velas."""
    if not v:
        return {}
    dia = v[-1]["t"].date()
    hoy = [b for b in v if b["t"].date() == dia]
    ayer = [b for b in v if b["t"].date() < dia]
    pv = sum((b["h"] + b["l"] + b["c"]) / 3 * b["v"] for b in hoy)
    vol = sum(b["v"] for b in hoy)
    cierres = [b["c"] for b in v]
    hi = max(hoy, key=lambda b: b["h"])
    lo = min(hoy, key=lambda b: b["l"])
    tramos = []
    for i in range(0, len(hoy), 6):
        t = hoy[i:i + 6]
        tramos.append(f"{t[0]['t']:%H:%M} O{t[0]['o']:.2f} H{max(b['h'] for b in t):.2f} "
                      f"L{min(b['l'] for b in t):.2f} C{t[-1]['c']:.2f}")
    out = {"dia": str(dia), "vwap": round(pv / vol, 2) if vol else None,
           "ema9_5m": round(ema(cierres, 9), 2), "ema21_5m": round(ema(cierres, 21), 2),
           "ema50_5m": round(ema(cierres, 50), 2),
           "maximo": f"{hi['h']:.2f} a las {hi['t']:%H:%M}", "minimo": f"{lo['l']:.2f} a las {lo['t']:%H:%M}",
           "apertura": hoy[0]["o"], "tramos_30m": tramos,
           "ultimas_velas": [f"{b['t']:%H:%M} {b['o']:.2f}/{b['h']:.2f}/{b['l']:.2f}/{b['c']:.2f} v{int(b['v'])}"
                             for b in hoy[-6:]]}
    if ayer:
        out["ayer"] = {"max": max(b["h"] for b in ayer if b["t"].date() == ayer[-1]["t"].date()),
                       "min": min(b["l"] for b in ayer if b["t"].date() == ayer[-1]["t"].date()),
                       "cierre": ayer[-1]["c"]}
    return out


def noticias_webull(vig, tk, n=6):
    try:
        a = tool(vig, "get_stock_news", {"symbol": tk}, 300)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for x in (a.get("data") or a.get("list") or []) if isinstance(a, dict) else lista(a):
        out.append({"hora": str(x.get("publish_time", ""))[:16], "titulo": (x.get("title") or "")[:160],
                    "sentimiento": x.get("sentiment"), "fuente": x.get("source")})
    return out[:n]


def earnings(vig, tk):
    try:
        filas = lista(tool(vig, "get_stock_earnings_calendar", {"symbol": tk, "category": "US_STOCK"}, 6 * 3600))
    except Exception:  # noqa: BLE001
        return None
    hoy = B.ahora_et().strftime("%Y-%m-%d")
    prox = sorted((r for r in filas if r.get("expected_publish_date", "") >= hoy and r.get("eps_actual") in (None, "")),
                  key=lambda r: r["expected_publish_date"])
    if not prox:
        return None
    r = prox[0]
    return {"fecha": r["expected_publish_date"], "eps_est": num(r.get("eps_est")), "ingresos_est": num(r.get("rev_est"))}


HIGH = re.compile(r"FOMC|Fed|Interest Rate|Powell|CPI|Consumer Price|PPI|Producer Price|PCE|Nonfarm|Non-Farm|Payrolls|"
                  r"Unemployment|GDP|Retail Sales|ISM|JOLTS|Jobless", re.I)


def macro_hoy(vig):
    hoy = B.ahora_et().strftime("%Y-%m-%d")
    try:
        filas = lista(tool(vig, "get_macroeconomic_calendar", {"region": "US", "start_date": hoy, "end_date": hoy}, 1800))
    except Exception:  # noqa: BLE001
        return []
    out = []
    for e in filas:
        if e.get("event_name") and HIGH.search(e["event_name"]):
            t = B.parse_ts(str(e.get("publish_time") or "").replace(" ", "T"))
            out.append((f"{t:%H:%M} " if t else "") + e["event_name"])
    return out[:10]


# ----------------------------------------------------------------- datos del motor y del registro
def motor_ticker(estado, tk):
    e = estado or {}
    plans = (e.get("plans") or {}).get(tk) or {}
    out = {"estado": {lado: (st or {}).get("state") for lado, st in ((e.get("trades") or {}).get(tk) or {}).items()},
           "planes": {}}
    for lado, p in plans.items():
        if isinstance(p, dict):
            out["planes"][lado] = {k: (round(p[k], 2) if isinstance(p.get(k), float) else p.get(k))
                                   for k in ("entry", "entrySrc", "stop", "partial", "final", "atr", "obNote", "gexSig")}
    tz = []
    for lado in ("CALL", "PUT"):
        for x in ((e.get("traza") or {}).get(tk + lado) or [])[-3:]:
            if isinstance(x, dict):
                tz.append(f"{lado} {x.get('hm')} {x.get('txt', '')[:120]}" +
                          (f" (score {x['sc']})" if x.get("sc") is not None else ""))
    out["traza"] = tz
    return out


def registro_ticker(vig, tk):
    dia = B.ahora_et().strftime("%Y-%m-%d")
    desde = (B.ahora_et() - timedelta(days=30)).isoformat()
    with vig.f.reg() as con:
        hoy = [f"{r['ts'][11:16]} {r['direccion']} {r['modo']} entrada {r['entrada']} → {r['resultado'] or r['estado']}"
               + (f" {r['r_final']:+.2f}R" if r["r_final"] is not None else "")
               for r in con.execute("select * from gatillos where ticker=? and ts like ? order by id", (tk, dia + "%"))]
        h = con.execute("select count(*) n, sum(r_final>0) g, avg(r_final) r from gatillos where ticker=? and "
                        "estado='CERRADO' and r_final is not null and ts>=?", (tk, desde)).fetchone()
        nots = [f"{r['t']} {r['txt']}" for r in con.execute(
            "select t, txt from log_motor where ticker=? and ts_visto>=? order by ts_visto desc limit 5",
            (tk, (B.ahora_et() - timedelta(hours=24)).isoformat()))]
    return {"gatillos_hoy": hoy, "historial_30d": {"n": h["n"], "acierto_pct": round(100 * (h["g"] or 0) / h["n"]) if h["n"] else None,
                                                   "r_medio": round(h["r"], 2) if h["r"] is not None else None},
            "log_motor_24h": nots}


def paquete(vig, tk):
    """Todo lo que sabemos de un ticker. Cada fuente que falle queda marcada, no rompe el resto."""
    p = {"ticker": tk, "hora_et": B.ahora_et().strftime("%Y-%m-%d %H:%M")}
    for nombre, fn in (("precio", lambda: snapshot(vig, tk)), ("velas_5m", lambda: resumen_velas(velas_5m(vig, tk))),
                       ("noticias", lambda: noticias_webull(vig, tk)), ("earnings", lambda: earnings(vig, tk)),
                       ("motor", lambda: motor_ticker(vig.leer_estado(), tk)), ("registro", lambda: registro_ticker(vig, tk))):
        try:
            p[nombre] = fn()
        except Exception as e:  # noqa: BLE001
            p[nombre] = f"sin datos ({str(e)[:80]})"
    if tk not in ("SPY", "QQQ"):
        try:
            p["mercado"] = {i: snapshot(vig, i) for i in ("SPY", "QQQ")}
        except Exception:  # noqa: BLE001
            pass
    return p


# ----------------------------------------------------------------- IA
SIS_ANALIZA = (
    "Eres el analista de mercado de Orlando, trader de opciones 0DTE/1DTE (GEX + VWAP + EMA 9/21/50 + QQQ/SPY + order "
    "blocks). Recibes datos reales de un ticker (precio, velas de 5 min resumidas, planes CALL/PUT y traza del motor, "
    "muros GEX en gexSig: call=muro CALL, put=muro PUT, flip; gatillos del día, noticias con sentimiento, earnings). "
    "Responde en español, texto plano, máximo 260 palabras, con estas secciones: QUÉ PASÓ (el movimiento del día y por qué, "
    "relacionando noticias solo si encajan en hora y dirección), NIVELES (máximo/mínimo con hora, VWAP, EMAs, muros GEX, "
    "entradas CALL y PUT del motor), QUÉ ESPERAR (escenario CALL y escenario PUT, cada uno con su nivel de activación), "
    "RIESGOS (eventos, earnings, IV). Si Orlando hace una pregunta, respóndela primero. Usa CALL/PUT, nunca comprar/vender. "
    "Usa solo números de los datos; si falta un dato, dilo. No des tamaño de posición ni órdenes.")

SIS_PLAN = (
    "Eres el analista pre-mercado de Orlando, trader de opciones 0DTE/1DTE (GEX + VWAP + EMAs + QQQ/SPY + order blocks). "
    "Recibes el pre-mercado de su lista: precio extendido y gap vs cierre, planes CALL/PUT del motor con muros GEX, "
    "earnings próximos, calendario macro de hoy, noticias de la noche y el resultado de ayer. "
    "Escribe en español, texto plano, máximo 330 palabras: EVENTOS DE HOY (macro con hora, earnings), "
    "MERCADO (SPY/QQQ: gap, niveles clave, sesgo), TICKERS A VIGILAR (máx 6, cada uno con sesgo CALL/PUT/neutral, "
    "nivel que lo activa y por qué), QUÉ EVITAR (tickers con evento o sin estructura). Usa CALL/PUT. Solo números de "
    "los datos. No des tamaño de posición ni órdenes.")


def analiza(vig, tk, pregunta=""):
    tk = tk.upper().strip()
    dia = B.ahora_et().strftime("%Y-%m-%d")
    p = paquete(vig, tk)
    precio = p.get("precio") if isinstance(p.get("precio"), dict) else {}
    cab = (f"<b>🤖 {B.esc(tk)}</b> {B.f2(precio.get('precio'))}"
           + (f" ({precio['cambio_pct']:+.2f}%)" if precio.get("cambio_pct") is not None else ""))
    if not vig.analista.ia_activa(dia):
        return cab + "\nIA apagada o tope diario alcanzado. Datos: " + B.esc(json.dumps(p, ensure_ascii=False,
                                                                                       default=str)[:1500]), 0, 0.0
    usuario = json.dumps({"pregunta": pregunta, "datos": p}, ensure_ascii=False, default=str)
    txt, tok, costo = vig.analista.llamar(SIS_ANALIZA, usuario, 900)
    return cab + "\n" + B.esc((txt or "La IA no respondió.").strip()), tok, costo


def plan(vig):
    dia = B.ahora_et().strftime("%Y-%m-%d")
    tks = vig.cfg.get("analista_ia", {}).get("tickers_plan") or vig.cfg["fuentes"].get(
        "tickers", ["SPY", "QQQ", "IWM", "TSLA", "NVDA", "SPCX", "AAPL", "AMZN", "GOOGL", "MSFT", "META", "AMD",
                    "MRVL", "MSTR", "PLTR", "MU"])
    estado = vig.leer_estado()
    filas = {}
    for tk in tks:
        f = {}
        try:
            f["pre"] = snapshot(vig, tk)
        except Exception as e:  # noqa: BLE001
            f["pre"] = f"sin datos ({str(e)[:60]})"
        m = motor_ticker(estado, tk)
        f["planes"] = m["planes"]
        f["earnings"] = earnings(vig, tk)
        filas[tk] = f
    with vig.f.reg() as con:
        nots = [f"{r['ticker']} {r['t']} {r['txt']}" for r in con.execute(
            "select ticker, t, txt from log_motor where ts_visto>=? and txt like 'Noticia%' order by ts_visto desc limit 25",
            ((B.ahora_et() - timedelta(hours=18)).isoformat(),))]
        ayer = con.execute("select ts from gatillos where ts < ? order by id desc limit 1", (dia,)).fetchone()
        dia_ant = ayer["ts"][:10] if ayer else None
        res_ant = con.execute("select count(*) n, sum(r_final>0) g, coalesce(sum(r_final),0) r from gatillos where "
                              "estado='CERRADO' and ts like ?", ((dia_ant or "x") + "%",)).fetchone()
    datos = {"hora_et": B.ahora_et().strftime("%Y-%m-%d %H:%M"), "macro_hoy": macro_hoy(vig), "tickers": filas,
             "noticias_noche": nots, "ayer": {"dia": dia_ant, "cerrados": res_ant["n"], "ganadores": res_ant["g"],
                                              "r_total": round(res_ant["r"], 2)}}
    cab = f"<b>🌅 Plan pre-mercado {dia}</b>"
    if not vig.analista.ia_activa(dia):
        gaps = [f"{tk} {f['pre']['extendido_pct']:+.1f}%" for tk, f in filas.items()
                if isinstance(f["pre"], dict) and f["pre"].get("extendido_pct") is not None]
        return cab + "\nIA apagada. Gaps: " + B.esc(", ".join(gaps)), 0, 0.0
    txt, tok, costo = vig.analista.llamar(SIS_PLAN, json.dumps(datos, ensure_ascii=False, default=str), 1100)
    return cab + "\n" + B.esc((txt or "La IA no respondió.").strip()), tok, costo
