"""Radar v1 — busca en todos los tickers el patrón "Ruptura 3m + Confirmación" (el indicador Pine de Orlando):
rango comprimido → ruptura con expansión de Bollinger (15, 2) y volumen ≥ 1.5× → confirmación con la 2.ª vela de 3 min.
Lee velas de 1 min de Webull (servicio datos, una llamada para todos los tickers), arma velas de 3 min, narra cada señal
(reglas + Claude Haiku al confirmarse), la sigue hasta objetivo (+1.5 ATR), stop (−1 ATR) o 30 min, y avisa por Telegram
(solo sendMessage). NO envía órdenes. Solo lee.  radar v1
"""
import json
import math
import os
import sqlite3
import threading
import time
import tomllib
import traceback
import urllib.parse
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

import papel  # papel v1

ET = ZoneInfo("America/New_York")
APP = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("RADAR_DB", "/datos/radar.db")
CONFIG = os.environ.get("RADAR_CONFIG", "/datos/config.toml")
DATOS_URL = os.environ.get("DATOS_URL", "http://datos:8000/tool")
PUERTO = int(os.environ.get("PUERTO", "8760"))
PREFIJO = "/oficina/radar"
SIM_URL = os.environ.get("SIM_URL", "http://simulador:8750")   # gatillos-papel v1

CFG_DEF = {
    "tickers": ["SPY", "QQQ", "IWM", "TSLA", "NVDA", "SPCX", "AAPL", "AMZN", "GOOGL", "MSFT", "META", "AMD", "MRVL", "MSTR", "PLTR", "MU"],
    "telegram": True, "ia": True, "ia_max_dia": 40, "segundos_lectura": 60,
    # reglas del indicador (mismos valores por defecto que el Pine)
    "rango_len": 10, "bb_len": 15, "bb_mult": 2.0, "vol_min": 1.5, "vol_max": 3.0, "ext_min": 0.5, "ext_max": 1.0,
    "conf_min": 0.3, "obj_atr": 1.5, "stop_atr": 1.0, "usar_tendencia": True, "usar_ob": True, "ob_cerca": 0.75,
    "ventana_ini": "09:45", "ventana_fin": "15:30", "saltar_muerta": True, "seguimiento_min": 30,
    "papel": True, "papel_desde": "2026-12-28",   # papel v1: registro en paralelo de la versión nueva (no cambia señales ni avisos)
}
ESTUDIADOS = {"SPY", "QQQ", "TSLA", "NVDA"}
EST = {"act": 0, "error": None, "velas": {}, "pre": {}, "ult_pre": 0, "ult_lectura": 0, "llamadas_hoy": 0, "dia": None,
       "vivo": {}, "vivo_fuente": None, "vivo_t": 0, "visto": 0, "snap_hoy": 0}   # vivo v1
LOCK = threading.Lock()


def log(*a):
    print(datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def cfg():
    c = dict(CFG_DEF)
    try:
        with open(CONFIG, "rb") as f:
            c.update(tomllib.load(f))
    except FileNotFoundError:
        pass
    except Exception as e:  # noqa: BLE001
        log("config.toml con error, uso valores por defecto:", e)
    return c


def con():
    c = sqlite3.connect(DB, timeout=30)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
        CREATE TABLE IF NOT EXISTS senales(id TEXT PRIMARY KEY, dia TEXT, tk TEXT, lado TEXT, t_ign INTEGER, precio REAL, atr REAL,
            volr REAL, ext REAL, obd REAL, rhi REAL, rlo REAL, estado TEXT, t_conf INTEGER, px_conf REAL, mov REAL, obj REAL, stop REAL,
            resultado TEXT, r REAL, t_fin INTEGER, px_fin REAL, narr TEXT, narr_ia TEXT, tg_conf INTEGER DEFAULT 0, tg_fin INTEGER DEFAULT 0,
            extra TEXT);
        CREATE INDEX IF NOT EXISTS i_dia ON senales(dia);
        CREATE TABLE IF NOT EXISTS ia_uso(dia TEXT PRIMARY KEY, n INTEGER, tokens_in INTEGER, tokens_out INTEGER);
    """)
    if "tipo" not in [r[1] for r in c.execute("PRAGMA table_info(senales)")]:   # salida v2
        c.execute("ALTER TABLE senales ADD COLUMN tipo TEXT DEFAULT 'SEÑAL'")
    if "tg_prot" not in [r[1] for r in c.execute("PRAGMA table_info(senales)")]:   # regla-nueva v1
        c.execute("ALTER TABLE senales ADD COLUMN tg_prot INTEGER DEFAULT 0")
    return c


def hm(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


# ---------------- datos: una llamada con todos los tickers ----------------
def leer_velas_1m(tks, n=800, sesiones=None):
    args = {"symbols": tks, "category": "US_STOCK", "timespan": "M1", "count": n}
    if sesiones:   # pre v1: "PRE" para el premarket
        args["trading_sessions"] = sesiones
    permitidas = set((sesiones or "RTH").split(","))
    cuerpo = json.dumps({"tool": "get_stock_bars", "args": args}).encode()
    req = urllib.request.Request(DATOS_URL, data=cuerpo, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.loads(r.read())
    if not d.get("ok"):
        raise RuntimeError(f"datos: {d.get('code')} {d.get('message')}")
    res = (d.get("data") or {}).get("result") if isinstance(d.get("data"), dict) else d.get("data")
    out = {}
    for x in res or []:
        filas = []
        for b in x.get("result") or []:
            if b.get("trading_session", "RTH") not in permitidas:
                continue
            t = int(datetime.fromisoformat(b["time"].replace("+0000", "+00:00")).timestamp())
            filas.append((t, float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"]), float(b["volume"])))
        filas.sort()
        out[x.get("symbol")] = filas
    return out


def pedir_datos(tool, args):
    """Una consulta al servicio `datos`; devuelve la lista de resultados. papel v1"""
    req = urllib.request.Request(DATOS_URL, data=json.dumps({"tool": tool, "args": args}).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        d = json.loads(r.read())
    if not d.get("ok"):
        raise RuntimeError(f"datos: {d.get('code')} {d.get('message')}")
    return d["data"].get("result") if isinstance(d.get("data"), dict) else d.get("data")


def velas_3m(m1, desde=570, hasta=960):
    """Velas de 3 min alineadas a las 9:30 ET (como TradingView); por defecto solo sesión regular (pre v1: 240–570 = premarket)."""
    out, cur = [], None
    for t, o, h, l, c, v in m1:
        d = datetime.fromtimestamp(t, ET)
        m = d.hour * 60 + d.minute
        if m < desde or m >= hasta:
            continue
        k = (d.strftime("%Y-%m-%d"), (m - 570) // 3)
        if cur and cur["k"] == k:
            cur["h"], cur["l"], cur["c"], cur["v"], cur["n"] = max(cur["h"], h), min(cur["l"], l), c, cur["v"] + v, cur["n"] + 1
        else:
            t0 = t - (m - 570) % 3 * 60
            cur = {"k": k, "dia": k[0], "t": t0, "m": 570 + k[1] * 3, "o": o, "h": h, "l": l, "c": c, "v": v, "n": 1}
            out.append(cur)
    return out


# ---------------- indicadores y reglas (traducción del Pine "Ruptura 3m + Confirmación") ----------------
def calcular(B, p, ahora):
    n = len(B)
    if n < 60:
        return [], {}
    c = [b["c"] for b in B]
    tr = [B[0]["h"] - B[0]["l"]] + [max(B[i]["h"] - B[i]["l"], abs(B[i]["h"] - c[i - 1]), abs(B[i]["l"] - c[i - 1])) for i in range(1, n)]
    atr = [None] * n
    for i in range(13, n):          # ta.atr = RMA de 14 con semilla SMA
        atr[i] = sum(tr[:14]) / 14 if i == 13 else (atr[i - 1] * 13 + tr[i]) / 14
    L = p["bb_len"]
    bb = [None] * n
    for i in range(L - 1, n):
        w = c[i - L + 1:i + 1]
        mu = sum(w) / L
        sd = math.sqrt(sum((x - mu) ** 2 for x in w) / L)   # ta.stdev (poblacional)
        bb[i] = (mu, mu + p["bb_mult"] * sd, mu - p["bb_mult"] * sd)
    vavg = [None] * n
    for i in range(19, n):
        vavg[i] = sum(b["v"] for b in B[i - 19:i + 1]) / 20

    def ema(k):
        a, e, out = 2 / (k + 1), None, []
        for x in c:
            e = x if e is None else e + a * (x - e)
            out.append(e)
        return out
    e9, e21, e50 = ema(9), ema(21), ema(50)
    vw, dia, pv, vv = [None] * n, None, 0.0, 0.0
    for i, b in enumerate(B):
        if b["dia"] != dia:
            dia, pv, vv = b["dia"], 0.0, 0.0
        pv += (b["h"] + b["l"] + b["c"]) / 3 * b["v"]
        vv += b["v"]
        vw[i] = pv / vv if vv else b["c"]
    ini, fin = hm(p["ventana_ini"]), hm(p["ventana_fin"])
    bull, bear, last_bull, last_bear = [], [], -1, -1
    last_ign = {1: -99, -1: -99}
    pend, senales, ind = [], [], []
    last_est = {1: -99, -1: -99}
    dia_ant = None
    for i, b in enumerate(B):
        cerrada = b["t"] + 180 <= ahora
        if b["dia"] != dia_ant:      # salida v2: la pausa entre señales y las rupturas pendientes no pasan de un día a otro
            dia_ant, pend = b["dia"], []
            last_ign, last_est = {1: -99, -1: -99}, {1: -99, -1: -99}
        a = atr[i]
        # order blocks: vela contraria antes de un impulso ≥ 1.5 ATR en 3 velas
        for k in (1, 2, 3):
            j = i - k
            if j < 0 or atr[j] is None:
                continue
            x = B[j]
            if x["c"] < x["o"] and b["c"] >= x["h"] + 1.5 * atr[j] and j > last_bull:
                bull.append({"top": x["h"], "bot": x["l"], "t": x["t"]})
                last_bull = j
            if x["c"] > x["o"] and b["c"] <= x["l"] - 1.5 * atr[j] and j > last_bear:
                bear.append({"top": x["h"], "bot": x["l"], "t": x["t"]})
                last_bear = j
        bull = [o for o in bull if not b["c"] < o["bot"]][-30:]
        bear = [o for o in bear if not b["c"] > o["top"]][-30:]
        obC = min([(o["bot"] - b["c"]) / a for o in bear if o["bot"] > b["c"]] or [99.0]) if a else 99.0
        obP = min([(b["c"] - o["top"]) / a for o in bull if o["top"] < b["c"]] or [99.0]) if a else 99.0
        ind.append({"t": b["t"], "bb": bb[i], "e9": e9[i], "e21": e21[i], "e50": e50[i], "vw": vw[i]})
        if not cerrada or a is None or bb[i] is None or i < p["rango_len"] or vavg[i - 1] is None:
            continue
        # confirmación con la 2.ª vela
        for pe in [x for x in pend if i == x["i"] + 1]:      # salida v2: stop en el extremo de la vela de confirmación
            s = pe["s"]
            mov = s["dir"] * (b["c"] - s["precio"]) / s["atr"]
            s.update(t_conf=b["t"], px_conf=b["c"], mov=mov)
            if mov >= p["conf_min"]:
                s["estado"] = "CONFIRMADA"
                s["obj"] = None
                s["stop"] = b["l"] if s["dir"] == 1 else b["h"]
            else:
                s["estado"] = "FALLÓ" if mov <= 0 else "DÉBIL"
        pend = [x for x in pend if i < x["i"] + 1]
        rhi = max(x["h"] for x in B[i - p["rango_len"]:i])
        rlo = min(x["l"] for x in B[i - p["rango_len"]:i])
        volr = b["v"] / vavg[i - 1] if vavg[i - 1] else 0
        ok_hora = ini <= b["m"] < fin and not (p["saltar_muerta"] and 720 <= b["m"] < 810)
        fuera = "APERTURA" if 570 <= b["m"] < ini else "CIERRE" if fin <= b["m"] < 960 else None   # avisos v2
        mu, up, lo = bb[i]
        for d in (1, -1):
            if d == 1:
                ext = (b["c"] - rhi) / a
                raw = b["c"] > rhi and b["c"] > up and b["c"] > b["o"]
                tend = e9[i] > e21[i] > e50[i] and b["c"] > vw[i]
                obd = obC
            else:
                ext = (rlo - b["c"]) / a
                raw = b["c"] < rlo and b["c"] < lo and b["c"] < b["o"]
                tend = e9[i] < e21[i] < e50[i] and b["c"] < vw[i]
                obd = obP
            base = (raw and volr >= p["vol_min"] and p["ext_min"] <= ext <= p["ext_max"]
                    and (not p["usar_tendencia"] or tend) and (not p["usar_ob"] or obd >= p["ob_cerca"]) and i - last_ign[d] >= 6)
            tipo = "SEÑAL" if ok_hora and base else fuera if fuera and base else None
            if not tipo and ok_hora and raw and ext > p["ext_max"] and (not p["usar_tendencia"] or tend) and i - last_est[d] >= 6:
                tipo = "ESTIRADA"
            if tipo:
                s = {"dir": d, "lado": "CALL" if d == 1 else "PUT", "t_ign": b["t"], "dia": b["dia"], "precio": b["c"], "atr": a,
                     "volr": volr, "ext": ext, "obd": obd, "rhi": rhi, "rlo": rlo, "estado": "IGNICIÓN", "i": i, "tipo": tipo,
                     "bb_ancho": (up - lo) / mu * 100, "dentro_ob": any(o["bot"] <= b["c"] <= o["top"] for o in (bear if d == 1 else bull)), "vw": vw[i], "e9": e9[i], "e21": e21[i], "e50": e50[i]}
                if tipo == "ESTIRADA":
                    last_est[d] = i
                    s["estado"] = "AVISO"
                else:
                    last_ign[d] = i
                    pend.append({"i": i, "s": s})
                senales.append(s)
    return senales, {"ind": ind, "bull": bull, "bear": bear}


def seguir(s, B, m1, p, ahora):
    """salida v2 (regla de Orlando, estudio radar/estudios): entrada al cierre de la 2.ª vela; stop en el máximo (PUT) o mínimo
    (CALL) de esa vela, revisado minuto a minuto; salida al cierre de la 1.ª vela de 3 min de color contrario; o a los 30 min.
    R en ATR de la vela de ruptura."""
    if s.get("estado") != "CONFIRMADA":
        return
    d, ent, atr = s["dir"], s["px_conf"], s["atr"]
    j = next((k for k, b in enumerate(B) if b["t"] == s["t_conf"]), None)
    if j is None:
        return
    for k in range(j + 1, min(j + 1 + p["seguimiento_min"] // 3, len(B))):
        b = B[k]
        for t, o, h, l, c, v in m1:
            if t < b["t"] or t >= b["t"] + 180 or t + 60 > ahora:
                continue
            if (l <= s["stop"]) if d == 1 else (h >= s["stop"]):
                s.update(resultado="STOP", r=(s["stop"] - ent) * d / atr, t_fin=t + 60, px_fin=s["stop"])
                return
        if b["t"] + 180 > ahora:
            return
        if (b["c"] < b["o"]) if d == 1 else (b["c"] > b["o"]):
            s.update(resultado="SALIDA", r=(b["c"] - ent) * d / atr, t_fin=b["t"] + 180, px_fin=b["c"])
            return
        if k == j + p["seguimiento_min"] // 3:
            s.update(resultado="TIEMPO", r=(b["c"] - ent) * d / atr, t_fin=b["t"] + 180, px_fin=b["c"])
            return


# ---------------- narrador ----------------
def frenos(s, B, m1):
    """Niveles donde se puede frenar el movimiento, del lado de la señal: máx/mín de ayer y de hoy, VWAP, número redondo."""
    d, px = s["dir"], s["precio"]
    hoy = [b for b in B if b["dia"] == s["dia"] and b["t"] < s["t_ign"]]
    dias = sorted({b["dia"] for b in B})
    ayer = [b for b in B if dias.index(b["dia"]) == dias.index(s["dia"]) - 1] if s["dia"] in dias and dias.index(s["dia"]) > 0 else []
    cand = []
    if ayer:
        cand += [("máximo de ayer", max(b["h"] for b in ayer)), ("mínimo de ayer", min(b["l"] for b in ayer)), ("cierre de ayer", ayer[-1]["c"])]
    if hoy:
        cand += [("máximo de hoy", max(b["h"] for b in hoy)), ("mínimo de hoy", min(b["l"] for b in hoy))]
    paso = 1 if px < 50 else 5 if px < 500 else 10
    cand.append(("número redondo", (math.floor(px / paso) + (1 if d == 1 else 0)) * paso))
    delante = [(n, v) for n, v in cand if d * (v - px) > 0.05 * s["atr"]]
    delante.sort(key=lambda x: d * (x[1] - px))
    return [(n, v, d * (v - px) / s["atr"]) for n, v in delante[:3]]


def narrar(s, fr):
    lado, d = s["lado"], s["dir"]
    tipo = s.get("tipo", "SEÑAL")
    if tipo == "ESTIRADA":
        return (f"ⓘ {s['tk']} {lado} estirada: la vela de las {hora(s['t_ign'])} cerró en {s['precio']:.2f}, {s['ext']:.2f} ATR fuera del rango "
                f"con volumen {s['volr']:.1f}×. No es señal: rompió demasiado lejos (más de 1 ATR), no perseguir. En el estudio, las rupturas "
                f"de más de 1 ATR salieron mal 59–65 % de las veces.")
    L = []
    if tipo in ("APERTURA", "CIERRE"):
        L.append(f"ⓘ Aviso de {'apertura (9:30–9:45)' if tipo == 'APERTURA' else 'cierre (15:30–16:00)'}: fuera de tu ventana. No es señal; "
                 f"en 13 días de prueba, en ese horario la mitad o más de las rupturas falló y las confirmadas perdieron en promedio.")
    L += [f"{s['tk']} {lado}: la vela de 3 min de las {hora(s['t_ign'])} cerró en {s['precio']:.2f}, "
         f"{'arriba del máximo' if d == 1 else 'debajo del mínimo'} del rango de 10 velas ({(s['rhi'] if d == 1 else s['rlo']):.2f}) "
         f"y fuera de la banda de Bollinger, con volumen {s['volr']:.1f}× y ruptura de {s['ext']:.2f} ATR."]
    if s["volr"] >= 3:
        L.append("Ojo: volumen de 3× o más puede ser agotamiento (en el estudio rindió peor que 1.5–2×).")
    L.append("Order block en contra: " + ("ninguno cerca." if s["obd"] >= 99 else f"a {s['obd']:.1f} ATR."))
    est = s.get("estado")
    if est == "IGNICIÓN":
        L.append("Espera la 2.ª vela: si cierra a favor con 0.3 ATR o más, se confirma; si cierra en contra, no se entra.")
    elif est == "CONFIRMADA":
        L.append(f"✅ La 2.ª vela confirmó ({s['mov']:+.2f} ATR). Entrada {s['px_conf']:.2f}; stop en el {'mínimo' if d == 1 else 'máximo'} de esa vela, "
                 f"{s['stop']:.2f} ({abs(s['px_conf'] - s['stop']) / s['atr']:.2f} ATR). No salgas por una sola vela en contra: "
                 f"al llegar a {s['px_conf'] + d * papel.ACTIVA * s['atr']:.2f} (+2 ATR) protege el 75 % de lo ganado; si no, stop o 30 min.")
        L.append(f"Rango del día ya recorrido: {s['rango'] * 100:.0f} %." if s.get("rango") is not None else "Rango del día: sin dato todavía; espera antes de entrar.")
        if protegida(s):
            L.append(f"🛡 Va {s['maximo']:+.1f} ATR a favor: stop protegido en {s['nivel']:.2f}.")
    elif est == "RANGO BAJO":
        L.append(f"⛔ La 2.ª vela confirmó, pero el día solo ha recorrido el {s['rango'] * 100:.0f} % de su rango normal (mínimo 50 %): no entrar. "
                 f"En el estudio de 6 meses estas rupturas perdieron en promedio.")
    elif est == "DÉBIL":
        L.append(f"⚠ La 2.ª vela avanzó solo {s['mov']:+.2f} ATR: confirmación débil, mejor no entrar.")
    elif est == "FALLÓ":
        L.append(f"❌ La 2.ª vela cerró en contra ({s['mov']:+.2f} ATR): ruptura fallida, no entrar o salir.")
    if fr and est in ("IGNICIÓN", "CONFIRMADA"):
        L.append("Se puede frenar en: " + "; ".join(f"{n} {v:.2f} ({a:.1f} ATR)" for n, v, a in fr) + ".")
    if s.get("resultado"):
        L.append({"SALIDA": "🚪 Salió con la 1.ª vela contraria", "STOP": "🛑 Tocó el stop", "TIEMPO": "⏱ Pasaron 30 min",
                  "OBJETIVO": "🎯 Salió protegiendo la ganancia"}[s["resultado"]]
                 + f" a las {hora(s['t_fin'])}: {s['r']:+.2f} R.")
    return " ".join(L)


def narrar_ia(c, s, fr, conf):
    """3-4 líneas de Claude Haiku al confirmarse una señal. Si falla o no hay clave, queda el texto de reglas."""
    if not conf["ia"] or not os.environ.get("ANTHROPIC_API_KEY") or s.get("tipo", "SEÑAL") != "SEÑAL":
        return None
    dia = s["dia"]
    u = c.execute("SELECT n FROM ia_uso WHERE dia=?", (dia,)).fetchone()
    if u and u[0] >= int(conf["ia_max_dia"]):
        return None
    import anthropic
    datos = {"ticker": s["tk"], "lado": s["lado"], "hora_et": hora(s["t_ign"]), "cierre_ruptura": round(s["precio"], 2),
             "volumen_x": round(s["volr"], 2), "ruptura_atr": round(s["ext"], 2), "segunda_vela_atr": round(s["mov"], 2),
             "entrada": round(s["px_conf"], 2), "stop_extremo_vela_confirmacion": round(s["stop"], 2),
             "salida": "stop; al llegar a +2 ATR se protege el 75 % de lo ganado; o a los 30 min. No se sale por una sola vela en contra",
             "precio_para_proteger": round(s["px_conf"] + s["dir"] * papel.ACTIVA * s["atr"], 2), "rango_del_dia_recorrido_pct": round((s.get("rango") or 0) * 100),
             "order_block_contrario_atr": None if s["obd"] >= 99 else round(s["obd"], 2),
             "frenos": [{"nivel": n, "precio": round(v, 2), "distancia_atr": round(a, 2)} for n, v, a in fr],
             "estudiado": True}
    sistema = ("Eres el narrador del radar de rupturas de 3 minutos de un trader de opciones. Escribe en español, 3 o 4 frases cortas, "
               "sin títulos ni viñetas. Usa CALL o PUT, nunca 'comprar' ni 'vender'. Explica qué rompió y con cuánto volumen, que la 2.ª vela "
               "confirmó, la entrada, el stop (extremo de la vela de confirmación), desde qué precio se protege la ganancia, y el nivel más cercano donde puede frenarse. No prometas resultados: es lectura "
               "educativa.")
    try:
        cli = anthropic.Anthropic(max_retries=2, timeout=60)
        r = cli.messages.create(model="claude-haiku-5-5", max_tokens=8000, output_config={"effort": "low"}, system=sistema,
                                messages=[{"role": "user", "content": json.dumps(datos, ensure_ascii=False)}])
    except anthropic.RateLimitError as e:
        log("IA: límite de uso", e.status_code)
        return None
    except anthropic.APIStatusError as e:
        log("IA: error de la API", e.status_code)
        return None
    except anthropic.APIConnectionError:
        log("IA: sin conexión")
        return None
    txt = " ".join(b.text for b in r.content if b.type == "text").strip() if r.stop_reason in ("end_turn", "max_tokens") else ""
    c.execute("INSERT INTO ia_uso VALUES (?,1,?,?) ON CONFLICT(dia) DO UPDATE SET n=n+1, tokens_in=tokens_in+?, tokens_out=tokens_out+?",
              (dia, r.usage.input_tokens, r.usage.output_tokens, r.usage.input_tokens, r.usage.output_tokens))
    return txt or None


def hora(t):
    return datetime.fromtimestamp(t, ET).strftime("%H:%M")


# ---------------- Telegram (solo sendMessage) ----------------
def telegram(texto):
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_CHAT_ID", "")
    if not tok or not chat:
        return False
    data = urllib.parse.urlencode({"chat_id": chat, "text": texto, "disable_web_page_preview": "true"}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data=data, timeout=15) as r:
            return r.status == 200
    except Exception as e:  # noqa: BLE001
        log("Telegram no envió:", str(e)[:120])
        return False


# ---------------- ciclo ----------------
def en_pre(now):
    """Premarket de acciones: lun–vie 4:00–9:30 ET. pre v1"""
    d = datetime.fromtimestamp(now, ET)
    m = d.hour * 60 + d.minute
    return d.weekday() < 5 and 240 <= m < 570


def bandas_pre(rth_cola, pre, L, mult):
    """Bollinger solo para mostrar en las velas de premarket, siguiendo a las últimas velas regulares. pre v1"""
    c = [b["c"] for b in rth_cola[-(L - 1):]]
    out = []
    for b in pre:
        c.append(b["c"])
        w = c[-L:]
        mu = sum(w) / len(w)
        sd = math.sqrt(sum((x - mu) ** 2 for x in w) / len(w))
        out.append({**b, "pre": True, "bb": [round(mu, 4), round(mu + mult * sd, 4), round(mu - mult * sd, 4)]})
    return out


def leer_pre(conf, ahora):
    """Velas de premarket de hoy (cada minuto entre 4:00 y 9:30 ET); no tocan las reglas. pre v1"""
    m1 = leer_velas_1m(conf["tickers"], n=340, sesiones="PRE")
    dia = datetime.fromtimestamp(ahora, ET).strftime("%Y-%m-%d")
    with LOCK:
        for tk, filas in m1.items():
            pre = [b for b in velas_3m(filas, 240, 570) if b["dia"] == dia]
            rth = (EST["velas"].get(tk) or {}).get("B") or []
            EST["pre"][tk] = bandas_pre(rth[-(int(conf["bb_len"]) - 1):], pre, int(conf["bb_len"]), float(conf["bb_mult"]))
        EST["ult_pre"] = ahora


def mercado_abierto(now):
    d = datetime.fromtimestamp(now, ET)
    m = d.hour * 60 + d.minute
    return d.weekday() < 5 and 570 <= m < 965


RESULTADO_NUEVA = {"GANANCIA": "OBJETIVO", "STOP": "STOP", "TIEMPO": "TIEMPO"}


def aplicar_nueva(s, p):
    """regla-nueva v1 (aprobada el 27-dic-2026): lo que se muestra y se avisa sale de la fila `p` del registro en papel.
    Rango del día < 50 % → no se entra. Salida: stop; desde +2 ATR protege el 75 % de lo ganado; o 30 min. La salida anterior solo queda en `p`."""
    for k in ("resultado", "r", "t_fin", "px_fin"):
        s[k] = None
    s["rango"], s["maximo"], s["nivel"] = p["usado"], p["maximo"], p["nivel"]
    if p["pasa"] == 0:
        s["estado"], s["stop"] = "RANGO BAJO", None
    elif p["pasa"] == 1 and p["r_nueva"] is not None:
        s.update(resultado=RESULTADO_NUEVA[p["motivo"]], r=p["r_nueva"], t_fin=p["t_nueva"], px_fin=p["px_nueva"])


def protegida(s):
    return s["estado"] == "CONFIRMADA" and not s.get("resultado") and (s.get("maximo") or 0) >= papel.ACTIVA


def es_tardia(s, fila, hoy):
    """Al recalcular días anteriores con menos historia aparecen señales que nunca existieron y cambian las ya guardadas (tardias v1).
    De otro día solo se sigue una señal confirmada que quedó sin resultado."""
    return s["dia"] != hoy and not (fila and fila["estado"] == "CONFIRMADA" and fila["resultado"] is None)


def procesar(c, conf, datos, ahora):
    hoy = datetime.fromtimestamp(ahora, ET).strftime("%Y-%m-%d")
    vel = {}
    for tk in conf["tickers"]:
        m1 = datos.get(tk) or []
        B = velas_3m(m1)
        sen, extra = calcular(B, conf, ahora)
        vel[tk] = {"B": B[-260:], "ind": extra.get("ind", [])[-260:], "bull": extra.get("bull", []), "bear": extra.get("bear", [])}
        for s in sen:
            s["tk"] = tk
            sid = f"{tk}|{s['t_ign']}"
            fila = c.execute("SELECT narr_ia, tg_conf, tg_fin, estado, resultado, tg_prot FROM senales WHERE id=?", (sid,)).fetchone()
            if es_tardia(s, dict(zip(("estado", "resultado"), fila[3:5])) if fila else None, hoy):
                continue
            seguir(s, B, m1, conf, ahora)
            if s["estado"] == "CONFIRMADA" and s.get("tipo", "SEÑAL") == "SEÑAL" and conf["papel"] and s["dia"] >= conf["papel_desde"]:   # regla-nueva v1
                try:
                    aplicar_nueva(s, papel.actualizar(c, sid, s, B, m1, conf["tickers"], ahora, pedir_datos, log))
                except Exception as e:  # noqa: BLE001 — si falla el registro, se reintenta en el próximo ciclo
                    log("papel:", str(e)[:160])
                    continue
            fr = frenos(s, B, m1)
            narr = narrar(s, fr)
            narr_ia = fila[0] if fila else None
            if s["estado"] == "CONFIRMADA" and s.get("rango") is not None and not narr_ia and ahora - s["t_conf"] < 1800:
                narr_ia = narrar_ia(c, s, fr, conf)
            extra_j = json.dumps({"bb_ancho": s["bb_ancho"], "frenos": fr, "rango": s.get("rango"), "maximo": s.get("maximo"), "nivel": s.get("nivel")})
            c.execute("""INSERT INTO senales(id,dia,tk,lado,t_ign,precio,atr,volr,ext,obd,rhi,rlo,estado,t_conf,px_conf,mov,obj,stop,resultado,r,t_fin,px_fin,narr,narr_ia,extra,tipo)
                         VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                         ON CONFLICT(id) DO UPDATE SET estado=excluded.estado, t_conf=excluded.t_conf, px_conf=excluded.px_conf, mov=excluded.mov,
                           obj=excluded.obj, stop=excluded.stop, resultado=excluded.resultado, r=excluded.r, t_fin=excluded.t_fin,
                           px_fin=excluded.px_fin, narr=excluded.narr, narr_ia=COALESCE(senales.narr_ia, excluded.narr_ia), extra=excluded.extra, tipo=excluded.tipo""",
                      (sid, s["dia"], tk, s["lado"], s["t_ign"], s["precio"], s["atr"], s["volr"], s["ext"], s["obd"], s["rhi"], s["rlo"],
                       s["estado"], s.get("t_conf"), s.get("px_conf"), s.get("mov"), s.get("obj"), s.get("stop"), s.get("resultado"),
                       s.get("r"), s.get("t_fin"), s.get("px_fin"), narr, narr_ia, extra_j, s.get("tipo", "SEÑAL")))
            avisar(c, conf, sid, s, narr_ia or narr, fila, ahora)
    c.commit()
    with LOCK:
        EST["velas"] = vel


def avisar(c, conf, sid, s, texto, fila, ahora):
    tg_conf, tg_fin = (fila[1], fila[2]) if fila else (0, 0)
    if s.get("tipo", "SEÑAL") != "SEÑAL":     # avisos informativos: solo en la página
        return
    if s["estado"] == "CONFIRMADA" and s.get("rango") is None:   # regla-nueva v1: sin el rango del día no se avisa; se reintenta cada minuto
        return
    if protegida(s) and not (fila and fila[5]):
        if telegram(f"📡 Radar · {s['tk']} {s['lado']} · 🛡 PROTEGER: va {s['maximo']:+.1f} ATR a favor. Sube el stop a {s['nivel']:.2f} "
                    f"(entrada {s['px_conf']:.2f}).") if conf["telegram"] else True:
            c.execute("UPDATE senales SET tg_prot=1 WHERE id=?", (sid,))
    if s["estado"] == "CONFIRMADA" and not tg_conf:
        reciente = ahora - s["t_conf"] < 600
        ok = (telegram(f"📡 Radar · {s['tk']} {s['lado']} CONFIRMADA\n{texto}\nSolo lectura: no se envió ninguna orden.")
              if reciente and conf["telegram"] else True)
        if ok:
            c.execute("UPDATE senales SET tg_conf=1 WHERE id=?", (sid,))
    if s.get("resultado") and not tg_fin:
        reciente = ahora - s["t_fin"] < 600
        tit = {"SALIDA": "🚪 SALIR: vela contraria", "OBJETIVO": "🎯 SALIR: ganancia protegida", "STOP": "🛑 STOP", "TIEMPO": "⏱ 30 min"}.get(s["resultado"], s["resultado"])
        ok = (telegram(f"📡 Radar · {s['tk']} {s['lado']} · {tit}: {s['r']:+.2f} R "
                       f"(entrada {s['px_conf']:.2f} → {s['px_fin']:.2f} a las {hora(s['t_fin'])})") if reciente and conf["telegram"] else True)
        if ok:
            c.execute("UPDATE senales SET tg_fin=1 WHERE id=?", (sid,))


def ciclo():
    c = con()
    primera = True
    while True:
        try:
            conf = cfg()
            ahora = time.time()
            abierto = mercado_abierto(ahora)
            cierre3 = (ahora - 570 * 60) // 180 != (EST["ult_lectura"] - 570 * 60) // 180 and (ahora % 180) >= 5   # vivo v1: justo tras el cierre de 3 min
            if (en_pre(ahora) and ahora - EST.get("ult_pre", 0) >= int(conf["segundos_lectura"])) or (primera and not EST["pre"]):   # pre v1 (también al arrancar)
                leer_pre(conf, ahora)
            if primera or (abierto and (ahora - EST["ult_lectura"] >= int(conf["segundos_lectura"]) or cierre3)):
                datos = leer_velas_1m(conf["tickers"])
                dia = datetime.now(ET).strftime("%Y-%m-%d")
                with LOCK:
                    if EST["dia"] != dia:
                        EST["dia"], EST["llamadas_hoy"] = dia, 0
                    EST["llamadas_hoy"] += 1
                    EST["ult_lectura"] = ahora
                procesar(c, conf, datos, ahora)
                with LOCK:
                    EST["act"], EST["error"] = int(ahora), None
                primera = False
        except Exception as e:  # noqa: BLE001
            log("error en el ciclo:", e)
            traceback.print_exc()
            with LOCK:
                EST["error"] = str(e)[:200]
            primera = False
        time.sleep(5)


# ---------------- precios en vivo (vivo v1) ----------------
def vivo_loop():
    """Precio en vivo para la página: el stream de Webull del servicio datos si está fresco; si no, un snapshot de todos
    los tickers cada 3 s, solo con el mercado abierto y alguien mirando la página (últimos 60 s)."""
    while True:
        try:
            ahora = time.time()
            if mercado_abierto(ahora) and ahora - EST["visto"] < 60:
                conf = cfg()
                precios, fuente = {}, None
                try:
                    with urllib.request.urlopen(DATOS_URL.replace("/tool", "/stream"), timeout=5) as r:
                        st = json.loads(r.read())
                    for q in st.get("data") or []:
                        t = (q.get("stream_at") or 0) / 1000
                        if q.get("symbol") in conf["tickers"] and ahora - t < 10 and q.get("price"):
                            precios[q["symbol"]] = (float(q["price"]), t)
                    if len(precios) >= len(conf["tickers"]) // 2:
                        fuente = "stream"
                except Exception:  # noqa: BLE001 — sin stream se usa el snapshot
                    precios = {}
                if not fuente:
                    cuerpo = json.dumps({"tool": "get_stock_snapshot", "args": {"symbols": ",".join(conf["tickers"]), "category": "US_STOCK",
                                                                               "extend_hour_required": False, "overnight_required": False}}).encode()
                    req = urllib.request.Request(DATOS_URL, data=cuerpo, headers={"Content-Type": "application/json"})
                    with urllib.request.urlopen(req, timeout=10) as r:
                        d = json.loads(r.read())
                    lst = d.get("data") if isinstance(d.get("data"), list) else (d.get("data") or {}).get("result") or []
                    precios = {q["symbol"]: (float(q["price"]), (q.get("last_trade_time") or ahora * 1000) / 1000) for q in lst if q.get("price")}
                    fuente = "snapshot"
                    with LOCK:
                        EST["snap_hoy"] += 1
                with LOCK:
                    EST["vivo"], EST["vivo_fuente"], EST["vivo_t"] = precios, fuente, ahora
                time.sleep(1 if fuente == "stream" else 3)
                continue
        except Exception as e:  # noqa: BLE001
            log("precio en vivo:", str(e)[:120])
        time.sleep(3)


# ---------------- web ----------------
def filas_senales(c, where, args):
    cols = ["id", "dia", "tk", "lado", "t_ign", "precio", "atr", "volr", "ext", "obd", "rhi", "rlo", "estado", "t_conf", "px_conf", "mov",
            "obj", "stop", "resultado", "r", "t_fin", "px_fin", "narr", "narr_ia", "extra", "tipo"]
    out = []
    for r in c.execute(f"SELECT {','.join(cols)} FROM senales WHERE ({where}) AND COALESCE(tipo,'')<>'TARDÍA' ORDER BY t_ign", args):
        d = dict(zip(cols, r))
        d["obd"] = None if d["obd"] is not None and d["obd"] >= 99 else d["obd"]
        d["extra"] = json.loads(d["extra"] or "{}")
        out.append(d)
    return out


def api_estado():
    c = con()
    hoy = datetime.now(ET).strftime("%Y-%m-%d")
    sen = filas_senales(c, "dia=?", (hoy,))
    ult = c.execute("SELECT MAX(dia) FROM senales").fetchone()[0]
    previas = filas_senales(c, "dia=?", (ult,)) if not sen and ult else []
    c.close()
    conf = cfg()
    with LOCK:
        vel = EST["velas"]
        base = {"act": EST["act"], "error": EST["error"], "llamadas_hoy": EST["llamadas_hoy"]}
    tks = []
    for tk in conf["tickers"]:
        B = (vel.get(tk) or {}).get("B") or []
        hoyB = [b for b in B if b["dia"] == (B[-1]["dia"] if B else None)]
        s_tk = [s for s in sen if s["tk"] == tk and (s.get("tipo") or "SEÑAL") == "SEÑAL"]
        tks.append({"tk": tk, "px": B[-1]["c"] if B else None, "cambio": (B[-1]["c"] / hoyB[0]["o"] - 1) * 100 if hoyB else None,
                    "ult": s_tk[-1] if s_tk else None, "n": len(s_tk)})
    return {**base, "hoy": hoy, "abierto": mercado_abierto(time.time()), "tickers": tks, "senales": sen, "previas": previas,
            "estudiados": sorted(ESTUDIADOS)}


def api_velas(tk):
    with LOCK:
        v = EST["velas"].get(tk)
    c = con()
    sen = filas_senales(c, "tk=? AND t_ign>=?", (tk, (v["B"][0]["t"] if v and v["B"] else 0)))
    c.close()
    if not v:
        return {"tk": tk, "velas": [], "senales": sen}
    ind = {x["t"]: x for x in v["ind"]}
    velas = [{**{k: b[k] for k in ("t", "o", "h", "l", "c", "v", "dia")}, **({"bb": ind[b["t"]]["bb"], "e9": ind[b["t"]]["e9"], "e21": ind[b["t"]]["e21"],
              "e50": ind[b["t"]]["e50"], "vw": ind[b["t"]]["vw"]} if b["t"] in ind else {})} for b in v["B"]]
    hoy = datetime.now(ET).strftime("%Y-%m-%d")   # pre v1: velas de premarket de hoy, solo para mostrar
    with LOCK:
        pre = [b for b in EST["pre"].get(tk, []) if b["dia"] == hoy]
    vistas = {b["t"] for b in velas}
    velas = sorted(velas + [{k: b[k] for k in ("t", "o", "h", "l", "c", "v", "dia", "bb", "pre")} for b in pre if b["t"] not in vistas], key=lambda b: b["t"])
    return {"tk": tk, "velas": velas, "senales": sen, "ob_compra": v["bull"][-6:], "ob_venta": v["bear"][-6:]}


def api_senales(tk, dias):
    c = con()
    desde = time.time() - dias * 86400
    sen = filas_senales(c, "tk=? AND t_ign>=?", (tk, int(desde)))
    c.close()
    return {"tk": tk, "senales": [{k: s[k] for k in ("lado", "t_ign", "precio", "estado", "t_conf", "px_conf", "mov", "obj", "stop", "resultado",
                                                     "r", "t_fin", "px_fin", "volr", "ext", "narr", "narr_ia", "tipo")} for s in sen]}


class Web(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _enviar(self, cod, cuerpo, tipo):
        self.send_response(cod)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, d, cod=200):
        return self._enviar(cod, json.dumps(d, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self):  # noqa: N802
        u = urllib.parse.urlparse(self.path)
        ruta = u.path[len(PREFIJO):] if u.path.startswith(PREFIJO) else u.path
        q = urllib.parse.parse_qs(u.query)
        tk = (q.get("tk") or [""])[0].upper()
        try:
            if ruta in ("", "/", "/index.html"):
                with open(os.path.join(APP, "index.html"), "rb") as f:
                    return self._enviar(200, f.read(), "text/html; charset=utf-8")
            if ruta == "/salud":
                with LOCK:
                    return self._json({"ok": True, "act": EST["act"], "error": EST["error"], "llamadas_hoy": EST["llamadas_hoy"]})
            if ruta == "/api/vivo":   # vivo v1
                with LOCK:
                    EST["visto"] = time.time()
                    return self._json({"t": EST["vivo_t"], "fuente": EST["vivo_fuente"], "abierto": mercado_abierto(time.time()),
                                       "p": {k: v[0] for k, v in EST["vivo"].items()}})
            if ruta == "/api/papel":   # papel v1
                c = con()
                try:
                    return self._json(papel.resumen(c))
                finally:
                    c.close()
            if ruta == "/api/gatillos-papel":   # gatillos-papel v1: el simulador de gatillos se ve aquí
                try:
                    with urllib.request.urlopen(SIM_URL + "/api/simulador", timeout=8) as r:
                        return self._json(json.loads(r.read()))
                except OSError as e:
                    log("simulador:", type(e).__name__)
                    return self._json({"error": "simulador no disponible"}, 503)
            if ruta == "/api/estado":
                return self._json(api_estado())
            if ruta in ("/api/velas", "/api/senales"):
                if tk not in cfg()["tickers"]:
                    return self._json({"error": "ticker no válido"}, 400)
                if ruta == "/api/velas":
                    return self._json(api_velas(tk))
                dias = min(max(int((q.get("dias") or ["3"])[0]), 1), 10)
                return self._json(api_senales(tk, dias))
            return self._json({"error": "no existe"}, 404)
        except ValueError:
            return self._json({"error": "parámetro no válido"}, 400)
        except Exception as e:  # noqa: BLE001
            log("error web:", e)
            return self._json({"error": "error interno"}, 500)


def main():
    log("Radar v1 en el puerto", PUERTO, "· solo lectura, sin órdenes")
    threading.Thread(target=ciclo, daemon=True).start()
    threading.Thread(target=vivo_loop, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PUERTO), Web).serve_forever()


if __name__ == "__main__":
    main()
