"""Registro en papel (papel v1): anota, junto a cada señal confirmada, cómo habría ido la versión nueva de la regla. No cambia las
señales ni los avisos y NO envía órdenes. Versión nueva = rango del día ≥ 50 % del promedio de 10 días + salida «protege»: stop en el
extremo de la 2.ª vela; al ir +2 ATR, sale si devuelve el 25 % de lo máximo ganado; o a los 30 min. Estudio: radar/estudios/seis_meses.py.
También guarda el bid/ask real de la opción (strike más cercano, vencimiento más próximo) al entrar y al salir."""
import time
from datetime import date, datetime, timedelta, timezone

RANGO_MIN, DIAS_RANGO, DIAS_MINIMOS = 0.5, 10, 4
ACTIVA, CEDE, SEGUNDOS_MAX = 2.0, 0.25, 1800
VOL_EXTREMO, MECHA_MAX = 3.0, 0.2
COSTO_R, META = 0.10, 30
FRESCO = 180            # una cotización solo vale si se pide en los 3 min siguientes al hecho
DIAS_VENCE = 8          # hasta cuántos días adelante se busca vencimiento

COLS = ("id", "dia", "tk", "lado", "t_conf", "ent", "atr", "usado", "pasa", "vol_mecha", "dentro_ob", "r_hoy", "t_hoy", "r_nueva", "motivo", "t_nueva",
        "px_nueva", "maximo", "contrato", "delta", "bid_ent", "ask_ent", "bid_hoy", "ask_hoy", "bid_nueva", "ask_nueva", "nivel")
TABLA = """CREATE TABLE IF NOT EXISTS papel(id TEXT PRIMARY KEY, dia TEXT, tk TEXT, lado TEXT, t_conf INTEGER, ent REAL, atr REAL, usado REAL,
    pasa INTEGER, vol_mecha INTEGER, dentro_ob INTEGER, r_hoy REAL, t_hoy INTEGER, r_nueva REAL, motivo TEXT, t_nueva INTEGER, px_nueva REAL,
    maximo REAL, contrato TEXT, delta REAL, bid_ent REAL, ask_ent REAL, bid_hoy REAL, ask_hoy REAL, bid_nueva REAL, ask_nueva REAL)"""

_DIARIAS = {"dia": None, "v": {}}
_CONTRATOS = {}


# ---------------- reglas (sin red: se prueban solas) ----------------
def salida(s, m1, ahora):
    """Resultado de la salida «protege», minuto a minuto, o None si sigue abierta. R en ATR de la vela de ruptura."""
    d, ent, atr = s["dir"], s["px_conf"], s["atr"]
    ini = s["t_conf"] + 180
    stop, mejor, ult = (s["stop"] - ent) * d / atr, 0.0, None
    for t, o, h, l, c, _ in m1:
        if t < ini or t >= ini + SEGUNDOS_MAX or t + 60 > ahora:
            continue
        a_favor, en_contra = ((h, l) if d == 1 else (l, h))
        nivel = max(stop, mejor * (1 - CEDE)) if mejor >= ACTIVA else stop
        if (en_contra - ent) * d / atr <= nivel:
            r = min((o - ent) * d / atr, nivel)
            return {"r": r, "motivo": "GANANCIA" if nivel > stop else "STOP", "t": t + 60, "px": ent + d * r * atr, "max": mejor}
        mejor, ult = max(mejor, (a_favor - ent) * d / atr), (t + 60, c)
    if ult and (ult[0] >= ini + SEGUNDOS_MAX or ahora >= ini + SEGUNDOS_MAX + 60):
        return {"r": (ult[1] - ent) * d / atr, "motivo": "TIEMPO", "t": ult[0], "px": ult[1], "max": mejor}
    return None


def en_curso(s, m1, ahora):
    """Máximo a favor (ATR) y precio de stop vigente de una operación abierta: desde +2 ATR el stop protege el 75 % de lo ganado."""
    d, ent, atr, ini = s["dir"], s["px_conf"], s["atr"], s["t_conf"] + 180
    favor = [((h if d == 1 else l) - ent) * d / atr for t, _, h, l, _, _ in m1 if ini <= t < ini + SEGUNDOS_MAX and t + 60 <= ahora]
    mejor = max([0.0, *favor])
    return mejor, (ent + d * atr * max((s["stop"] - ent) * d / atr, mejor * (1 - CEDE)) if mejor >= ACTIVA else s["stop"])


def crear_tabla(c):
    c.execute(TABLA)
    if "nivel" not in [r[1] for r in c.execute("PRAGMA table_info(papel)")]:
        c.execute("ALTER TABLE papel ADD COLUMN nivel REAL")


def rango_usado(s, B, diarias):
    """Parte del rango diario promedio que el ticker ya recorrió hoy antes de la 2.ª vela. None si no hay días suficientes."""
    hoy = [b for b in B if b["dia"] == s["dia"] and b["t"] < s["t_conf"]]
    prev = [x for x in diarias if x["dia"] < s["dia"]][-DIAS_RANGO:]
    if not hoy or len(prev) < DIAS_MINIMOS:
        return None
    promedio = sum((x["h"] - x["l"]) / x["c"] for x in prev) / len(prev)
    return (max(b["h"] for b in hoy) - min(b["l"] for b in hoy)) / s["px_conf"] / promedio if promedio else None


def volumen_con_mecha(s, B):
    """Volumen de 3× o más con mecha de rechazo mayor de 20 % en la vela de ruptura (solo se anota, no bloquea)."""
    b = next((x for x in B if x["t"] == s["t_ign"]), None)
    if not b or b["h"] <= b["l"]:
        return False
    mecha = (b["h"] - max(b["o"], b["c"])) if s["dir"] == 1 else (min(b["o"], b["c"]) - b["l"])
    return s["volr"] >= VOL_EXTREMO and mecha / (b["h"] - b["l"]) > MECHA_MAX


# ---------------- datos (servicio `datos`, solo lectura) ----------------
def leer_diarias(tks, pedir, hoy):
    if _DIARIAS["dia"] != hoy:
        d = pedir("get_stock_bars", {"symbols": tks, "category": "US_STOCK", "timespan": "D", "count": DIAS_RANGO + 5})
        _DIARIAS["v"] = {x["symbol"]: sorted(({"dia": b["time"][:10], "h": float(b["high"]), "l": float(b["low"]), "c": float(b["close"])}
                                              for b in x.get("result") or []), key=lambda b: b["dia"]) for x in d or []}
        _DIARIAS["dia"] = hoy
    return _DIARIAS["v"]


def elegir_contrato(tk, lado, precio, dia, pedir):
    """Vencimiento más próximo (hoy incluido) y strike más cercano al precio."""
    for k in range(DIAS_VENCE):
        f = date.fromisoformat(dia) + timedelta(days=k)
        if f.weekday() >= 5:
            continue
        clave = (tk, f.isoformat())
        if clave not in _CONTRATOS:
            _CONTRATOS[clave] = [(x["option_type"], float(x["strike_price"]), x["symbol"]) for x in pedir("get_option_contracts", {
                "category": "US_OPTION", "underlying_symbols": tk, "start_date": clave[1], "end_date": clave[1], "page_size": 1000}) or []
                if x.get("expiration_date") == clave[1] and x.get("root_symbol", tk) == tk]
        lista = [x for x in _CONTRATOS[clave] if x[0] == lado]
        if lista:
            return min(lista, key=lambda x: abs(x[1] - precio))[2]
    return None


def cotizar(simbolo, pedir):
    q = (pedir("get_option_snapshot", {"symbols": simbolo, "category": "US_OPTION"}) or [{}])[0]
    bid, ask = float(q.get("bid") or 0), float(q.get("ask") or 0)
    return (bid, ask, float(q.get("delta") or 0)) if ask > 0 and ask >= bid else None


# ---------------- registro ----------------
def actualizar(c, sid, s, B, m1, tks, ahora, pedir, log):
    """Crea o completa la fila en papel de una señal confirmada."""
    crear_tabla(c)
    fila = c.execute(f"SELECT {','.join(COLS)} FROM papel WHERE id=?", (sid,)).fetchone()
    p = dict(zip(COLS, fila)) if fila else {k: None for k in COLS}
    if p["r_nueva"] is not None and p["r_hoy"] is not None:
        return p
    p.update(id=sid, dia=s["dia"], tk=s["tk"], lado=s["lado"], t_conf=s["t_conf"], ent=s["px_conf"], atr=s["atr"],
             vol_mecha=int(volumen_con_mecha(s, B)), dentro_ob=int(bool(s.get("dentro_ob"))))
    if p["usado"] is None:
        try:
            p["usado"] = rango_usado(s, B, leer_diarias(tks, pedir, s["dia"]).get(s["tk"], []))
        except Exception as e:  # noqa: BLE001 — sin velas diarias se reintenta en el próximo ciclo
            log("papel: velas diarias:", str(e)[:120])
        p["pasa"] = None if p["usado"] is None else int(p["usado"] >= RANGO_MIN)
    if s.get("resultado") and p["r_hoy"] is None:
        p.update(r_hoy=s["r"], t_hoy=s["t_fin"])
    x = salida(s, m1, ahora)
    if x and p["r_nueva"] is None:
        p.update(r_nueva=x["r"], motivo=x["motivo"], t_nueva=x["t"], px_nueva=x["px"], maximo=x["max"])
    elif p["r_nueva"] is None:
        p["maximo"], p["nivel"] = en_curso(s, m1, ahora)
    try:
        cotizaciones(p, s, ahora, pedir)
    except Exception as e:  # noqa: BLE001 — sin cotización la fila queda sin dólares, pero el R se guarda igual
        log("papel: opción:", str(e)[:120])
    c.execute(f"INSERT OR REPLACE INTO papel({','.join(COLS)}) VALUES ({','.join('?' * len(COLS))})", [p[k] for k in COLS])
    return p


def cotizaciones(p, s, ahora, pedir):
    if p["ask_ent"] is None and ahora - (s["t_conf"] + 180) < FRESCO:
        p["contrato"] = p["contrato"] or elegir_contrato(s["tk"], s["lado"], s["px_conf"], s["dia"], pedir)
        q = cotizar(p["contrato"], pedir) if p["contrato"] else None
        if q:
            p.update(bid_ent=q[0], ask_ent=q[1], delta=q[2])
    if p["ask_ent"] is None:
        return
    faltan = [k for k in ("hoy", "nueva") if p["t_" + k] and p["ask_" + k] is None and ahora - p["t_" + k] < FRESCO]
    q = cotizar(p["contrato"], pedir) if faltan else None
    for k in faltan if q else ():
        p.update({"bid_" + k: q[0], "ask_" + k: q[1]})


def _grupo(filas, k):
    v = [f["r_" + k] - COSTO_R for f in filas if f["r_" + k] is not None]
    usd = [(f["bid_" + k] - f["ask_ent"]) * 100 for f in filas if f["bid_" + k] is not None and f["ask_ent"] is not None]
    return {"n": len(v), "ganan": sum(x > 0 for x in v), "r": sum(v) / len(v) if v else None, "total": sum(v),
            "n_usd": len(usd), "usd": sum(usd) / len(usd) if usd else None}


def resumen(c):
    crear_tabla(c)
    filas = [dict(zip(COLS, r)) for r in c.execute(f"SELECT {','.join(COLS)} FROM papel ORDER BY t_conf")]
    pasan = [f for f in filas if f["pasa"] == 1]
    spread = [(f["ask_ent"] - f["bid_ent"]) / ((f["ask_ent"] + f["bid_ent"]) / 2) * 100 for f in filas if f["ask_ent"]]
    return {"meta": META, "costo_r": COSTO_R, "hoy": _grupo(filas, "hoy"), "nueva": _grupo(pasan, "nueva"),
            "descartadas": _grupo([f for f in filas if f["pasa"] == 0], "nueva"), "vol_mecha": _grupo([f for f in filas if f["vol_mecha"]], "nueva"),
            "dentro_ob": _grupo([f for f in filas if f["dentro_ob"]], "nueva"), "spread_pct": sum(spread) / len(spread) if spread else None,
            "filas": filas[-40:], "t": int(time.time()), "dia_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d")}
