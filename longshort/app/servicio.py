"""Long Short BTC v1 — sombra en papel de la estrategia "confluencia" (BTC y ETH, versiones original y C).
Lee velas públicas de Coinbase y funding de Deribit/Kraken, simula en papel, narra en español y avisa por
Telegram (solo sendMessage; nunca getUpdates). NO envía órdenes a ningún broker.  longshort v1
"""
import json
import os
import sqlite3
import threading
import time
import tomllib
import traceback
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

import estrategia as E

ET = ZoneInfo("America/New_York")
APP = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("LS_DB", "/datos/longshort.db")
CONFIG = os.environ.get("LS_CONFIG", "/datos/config.toml")
PUERTO = int(os.environ.get("PUERTO", "8750"))
UA = {"User-Agent": "Mozilla/5.0"}
PREFIJO = "/oficina/longshort"
DIAS_1H = 400            # historia de 1 h guardada (indicadores + historial de 1 año)
DIAS_1D = 1000           # historia diaria (EMA 200 D)
PRODUCTOS = {"BTC": "BTC-USD", "ETH": "ETH-USD"}
KRAKEN = {"BTC": "PF_XBTUSD", "ETH": "PF_ETHUSD"}
DERIBIT = {"BTC": "BTC-PERPETUAL", "ETH": "ETH-PERPETUAL"}

CFG_DEF = {"capital": 10000.0, "riesgo": 0.01, "activos": ["BTC", "ETH"], "telegram": True, "resumen_hora_et": 21,
           "maker": 0.0002, "taker": 0.0012}       # comisiones por lado de Kalshi perps, nivel 0
ESTADO = {"listo": False, "error": None, "act": 0, "datos": {}, "precio": {}, "funding": {}}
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
        CREATE TABLE IF NOT EXISTS velas(activo TEXT, tf TEXT, t INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, PRIMARY KEY(activo, tf, t));
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS enviados(clave TEXT PRIMARY KEY, t INTEGER);
        CREATE TABLE IF NOT EXISTS funding(fuente TEXT, activo TEXT, t INTEGER, tasa_h REAL, PRIMARY KEY(fuente, activo, t));
    """)
    return c


def meta(c, k, d=None):
    r = c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return r[0] if r else d


def get_json(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


# ---------------- datos ----------------
def bajar_velas(c, activo, tf, desde, hasta):
    gran = 3600 if tf == "1h" else 86400
    lote = 300 * gran
    t, filas = desde, []
    while t < hasta:
        fin = min(t + lote - gran, hasta)
        iso = lambda s: datetime.fromtimestamp(s, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        url = f"https://api.exchange.coinbase.com/products/{PRODUCTOS[activo]}/candles?granularity={gran}&start={iso(t)}&end={iso(fin)}"
        for intento in range(4):
            try:
                for x in get_json(url):
                    filas.append((activo, tf, int(x[0]), x[3], x[2], x[1], x[4], x[5]))
                break
            except Exception as e:  # noqa: BLE001
                if intento == 3:
                    raise RuntimeError(f"Coinbase sin respuesta ({activo} {tf}): {e}") from e
                time.sleep(2 * (intento + 1))
        t += lote
        time.sleep(0.35)
    c.executemany("INSERT OR REPLACE INTO velas VALUES (?,?,?,?,?,?,?,?)", filas)
    c.commit()
    return len(filas)


def actualizar_velas(c, activo):
    ahora = int(time.time())
    for tf, dias, gran in (("1h", DIAS_1H, 3600), ("1d", DIAS_1D, 86400)):
        ult = c.execute("SELECT MAX(t) FROM velas WHERE activo=? AND tf=?", (activo, tf)).fetchone()[0]
        desde = ahora - dias * 86400 if ult is None else ult - 3 * gran      # repasa las últimas (la vela en curso cambia)
        bajar_velas(c, activo, tf, desde // gran * gran, ahora // gran * gran)
    c.execute("DELETE FROM velas WHERE activo=? AND tf='1h' AND t<?", (activo, ahora - (DIAS_1H + 5) * 86400))
    c.commit()


def leer_velas(c, activo, tf):
    rs = c.execute("SELECT t,o,h,l,c,v FROM velas WHERE activo=? AND tf=? ORDER BY t", (activo, tf)).fetchall()
    return [{"t": r[0], "o": r[1], "h": r[2], "l": r[3], "c": r[4], "v": r[5]} for r in rs]


def actualizar_funding(c, activo):
    ahora = int(time.time())
    try:
        d = get_json(f"https://www.deribit.com/api/v2/public/get_funding_rate_history?instrument_name={DERIBIT[activo]}"
                     f"&start_timestamp={(ahora - 9 * 86400) * 1000}&end_timestamp={ahora * 1000}")
        c.executemany("INSERT OR REPLACE INTO funding VALUES ('deribit',?,?,?)",
                      [(activo, x["timestamp"] // 1000, x["interest_1h"]) for x in d.get("result", [])])
    except Exception as e:  # noqa: BLE001
        log("funding Deribit sin dato:", activo, e)
    try:
        d = get_json(f"https://futures.kraken.com/derivatives/api/v4/historicalfundingrates?symbol={KRAKEN[activo]}")
        filas = []
        for x in d.get("rates", [])[-24 * 9:]:
            t = int(datetime.fromisoformat(x["timestamp"].replace("Z", "+00:00")).timestamp())
            filas.append((activo, t, float(x["relativeFundingRate"])))
        c.executemany("INSERT OR REPLACE INTO funding VALUES ('kraken',?,?,?)", filas)
    except Exception as e:  # noqa: BLE001
        log("funding Kraken sin dato:", activo, e)
    c.commit()


def resumen_funding(c, activo):
    out = {}
    ahora = int(time.time())
    for fuente in ("deribit", "kraken"):
        r = {}
        for dias in (1, 7):
            v = c.execute("SELECT AVG(tasa_h), COUNT(*) FROM funding WHERE fuente=? AND activo=? AND t>=?",
                          (fuente, activo, ahora - dias * 86400)).fetchone()
            r[f"anual_{dias}d"] = v[0] * 24 * 365 * 100 if v[0] is not None and v[1] >= dias * 12 else None
        out[fuente] = r
    d7 = out["deribit"]["anual_7d"]
    out["carry_activo"] = d7 is not None and d7 > 5
    return out


def precio_vivo(activo):
    try:
        d = get_json(f"https://api.exchange.coinbase.com/products/{PRODUCTOS[activo]}/ticker", timeout=8)
        return {"p": float(d["price"]), "t": int(time.time())}
    except Exception:  # noqa: BLE001
        return None


# ---------------- estrategia ----------------
def calcular(c, activo, conf, inicio):
    ahora = int(time.time())
    h1_todo, d1 = leer_velas(c, activo, "1h"), leer_velas(c, activo, "1d")
    h1 = [x for x in h1_todo if x["t"] + 3600 <= ahora]          # solo velas de 1 h cerradas
    d1 = [x for x in d1 if x["t"] + 86400 <= ahora]               # solo días cerrados
    if len(h1) < 2000 or len(d1) < 250:
        return None
    b4 = E.velas_4h(h1)
    p = {"capital": float(conf["capital"]), "risk": float(conf["riesgo"]), "maker": float(conf["maker"]), "taker": float(conf["taker"])}
    out = {"versiones": {}, "velas4": E.velas_4h(h1_todo)[-600:], "velas1": h1_todo[-24 * 30:]}
    hace_1a = int(time.time()) - 365 * 86400
    for ver in E.VERSIONES:
        filas = E.indicadores(b4, d1, solo_er=E.VERSIONES[ver]["solo_er"])
        ev = []
        ops, pos, curva, cap = E.simular(filas, h1, inicio, ver, p, ev)
        ultc = filas[-1] if filas[-1]["t"] + E.H4 <= h1[-1]["t"] + 3600 else filas[-2]
        sg = E.senal(ultc, E.VERSIONES[ver]["regimenes"]) if ultc["t"] >= inicio and not E.nan(ultc["atr"]) else None
        if sg and pos is None and ultc is filas[-1]:      # señal recién cerrada: la entrada será a la apertura de la próxima vela
            ev.append({"tipo": "SEÑAL", "t": ultc["t"] + E.H4, "side": sg, "px": ultc["c"], "atr": ultc["atr"]})
        hist, _, hcur, hcap = E.simular(filas, h1, hace_1a, ver, p)
        out["versiones"][ver] = {"ops": ops, "pos": pos, "curva": curva[-2000:], "capital": cap, "eventos": ev,
                                 "hist": {"ops": hist, "capital": hcap, "curva": hcur[::6]},
                                 "ult": ultc,
                                 "ind": [{k: (None if isinstance(v, float) and v != v else v) for k, v in f.items()
                                          if k in ("t", "ema9", "ema21", "don_hi", "don_lo", "ema200d", "regime")} for f in filas[-600:]]}
    return out


def limpio(x):
    if isinstance(x, float):
        return None if x != x or x in (float("inf"), float("-inf")) else round(x, 6)
    if isinstance(x, dict):
        return {k: limpio(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [limpio(v) for v in x]
    return x


# ---------------- narrador ----------------
def f0(x):
    return "—" if x is None else f"{x:,.0f}"


def pct(a, b):
    return (a / b - 1) * 100


MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def hora_et(t):
    d = datetime.fromtimestamp(t, ET)
    return f"{d.day}-{MESES[d.month - 1]} {d:%H:%M} ET"


def narrar(activo, ver, v, precio, funding):
    u = v["ult"]
    px = precio["p"] if precio else u["c"]
    L = []
    if u.get("ema200d"):
        lado = "encima" if px > u["ema200d"] else "debajo"
        L.append(f"Macro: {activo} está {abs(pct(px, u['ema200d'])):.1f} % {lado} de su EMA 200 diaria ({f0(u['ema200d'])}). "
                 f"Con el cierre de ayer la estrategia solo permite {'LONG' if u['macro_bull'] else 'SHORT'}.")
    adx, er, hu = u.get("adx"), u.get("er"), u.get("hurst")
    fmt = lambda x, d=2: "—" if x is None or x != x else f"{x:.{d}f}"
    if ver == "C":
        reg_txt = (f"Régimen: ER {fmt(er)} {'≥' if er == er and er >= 0.35 else '<'} 0.35 → "
                   f"{'TENDENCIA: busca rupturas a favor' if u['regime'] == 'TREND' else 'sin tendencia clara: no busca entradas'}.")
    else:
        nombre = {"TREND": "TENDENCIA (busca rupturas)", "RANGE": "RANGO (busca extremos para volver a la media)", "NEUTRAL": "NEUTRO (no opera)"}[u["regime"]]
        reg_txt = f"Régimen: ADX {fmt(adx, 0)} · ER {fmt(er)} · Hurst {fmt(hu)} → {nombre}. Tendencia pide ADX ≥ 26 y ER ≥ 0.35; rango pide ADX < 25, ER < 0.32 y Hurst ≤ 0.52."
    L.append(reg_txt)
    lp, sp = E.puntajes(u)
    quiere = "LONG" if u["macro_bull"] else "SHORT"
    if u["regime"] == "TREND":
        if quiere == "LONG":
            falta = []
            if not u["c"] > u["don_hi"]:
                falta.append(f"cierre de 4 h sobre {f0(u['don_hi'])} ({pct(u['don_hi'], px):+.1f} %)")
            if not u["ema9"] > u["ema21"]:
                falta.append("EMA 9 sobre EMA 21")
            if not (u["rsi"] > 55 and u["volx"] > 1.1):
                falta.append(f"RSI > 55 con volumen > 1.1× (ahora RSI {fmt(u['rsi'], 0)}, vol {fmt(u['volx'], 1)}×)")
            L.append(f"Señal LONG: {lp}/3 puntos (necesita 2). " + ("¡Se cumplen!" if lp >= 2 else "Faltan: " + "; ".join(falta) + "."))
        else:
            falta = []
            if not u["c"] < u["don_lo"]:
                falta.append(f"cierre de 4 h bajo {f0(u['don_lo'])} ({pct(u['don_lo'], px):+.1f} %)")
            if not u["ema9"] < u["ema21"]:
                falta.append("EMA 9 bajo EMA 21")
            if not (u["rsi"] < 45 and u["volx"] > 1.1):
                falta.append(f"RSI < 45 con volumen > 1.1× (ahora RSI {fmt(u['rsi'], 0)}, vol {fmt(u['volx'], 1)}×)")
            L.append(f"Señal SHORT: {sp}/3 puntos (necesita 2). " + ("¡Se cumplen!" if sp >= 2 else "Faltan: " + "; ".join(falta) + "."))
    elif u["regime"] == "RANGE":
        L.append(f"En rango: LONG si toca la banda baja ({f0(u['bb_lo'])}) con z ≤ −1.8 o RSI < 34; SHORT si toca la banda alta "
                 f"({f0(u['bb_up'])}) con z ≥ 1.8 o RSI > 66 (solo el lado que permite el macro: {quiere}).")
    pos = v["pos"]
    if pos:
        lado = 1 if pos["side"] == "LONG" else -1
        r = lado * (px - pos["ent"]) / abs(pos["ent"] - pos["sl0"])
        estado = "con la parcial hecha y stop móvil" if pos["half"] else "sin parcial todavía"
        L.append(f"POSICIÓN ABIERTA: {pos['side']} desde {hora_et(pos['t'])} a {f0(pos['ent'])}, {estado}. Stop {f0(pos['sl'])}, "
                 f"parcial {f0(pos['tp1'])}. Va {r:+.2f} R ({lado * pct(px, pos['ent']):+.2f} %).")
    else:
        L.append("Sin posición abierta en papel.")
    L.append(f"Próxima decisión: al cierre de la vela de 4 h de las {hora_et((u['t'] // E.H4 + 2) * E.H4)}.")
    return L


def narrar_funding(activo, f):
    d, k = f.get("deribit", {}), f.get("kraken", {})
    s = lambda x: "—" if x is None else f"{x:+.1f} %/año"
    txt = f"Funding {activo}: Deribit 7 d {s(d.get('anual_7d'))} · Kraken 7 d {s(k.get('anual_7d'))}. "
    txt += ("Carry ENCENDIDO (funding 7 d > 5 %/año): long spot + short perpetuo cobraría funding." if f.get("carry_activo")
            else "Carry apagado (funding 7 d ≤ 5 %/año): no compensa long spot + short perpetuo.")
    return txt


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


def texto_evento(activo, ver, e):
    nom = E.VERSIONES[ver]["nombre"]
    if e["tipo"] == "ENTRADA":
        p = e["pos"]
        return (f"📈 Long Short {activo} · {nom}\nENTRADA {p['side']} en papel a {f0(p['ent'])} ({hora_et(p['t'])})\n"
                f"Stop {f0(p['sl0'])} · parcial {f0(p['tp1'])} · régimen {p['regime']} · riesgo ${p['riesgo_usd']:,.0f}\nSolo papel: no se envió ninguna orden.")
    if e["tipo"] == "SEÑAL":
        lado = 1 if e["side"] == "LONG" else -1
        return (f"🔔 Long Short {activo} · {nom}\nSEÑAL {e['side']} al cierre de 4 h ({hora_et(e['t'])}) a {f0(e['px'])}.\n"
                f"Entrada en papel a la apertura de la siguiente vela · stop aprox. {f0(e['px'] - lado * 1.5 * e['atr'])} · "
                f"parcial aprox. {f0(e['px'] + lado * 3 * e['atr'])}\nSolo papel: no se envió ninguna orden.")
    if e["tipo"] == "PARCIAL":
        p = e["pos"]
        return f"✂️ Long Short {activo} · {nom}\nPARCIAL {p['side']} a {f0(p['tp1'])}: 50 % cerrado, stop a la entrada {f0(p['ent'])}."
    o = e["op"]
    return (f"{'✅' if o['pnl'] > 0 else '❌'} Long Short {activo} · {nom}\nSALIDA {o['side']} por {o['motivo']} a {f0(o['salida'])}: "
            f"{o['r']:+.2f} R (${o['pnl']:+,.0f}) · capital papel ${o['capital']:,.0f}")


def avisar(c, conf, activo, datos):
    for ver, v in datos["versiones"].items():
        for e in v["eventos"]:
            clave = f"{activo}|{ver}|{e['tipo']}|{e['t']}"
            if c.execute("SELECT 1 FROM enviados WHERE clave=?", (clave,)).fetchone():
                continue
            if time.time() - e["t"] > 6 * 3600:          # viejo (p. ej. tras una caída larga): no se avisa tarde
                ok = True
            else:
                ok = telegram(texto_evento(activo, ver, e)) if conf["telegram"] else True
            if ok:
                c.execute("INSERT OR IGNORE INTO enviados VALUES (?,?)", (clave, int(time.time())))
    c.commit()


def resumen_diario(c, conf):
    hoy = datetime.now(ET)
    clave = "resumen|" + hoy.strftime("%Y-%m-%d")
    if hoy.hour < int(conf["resumen_hora_et"]) or c.execute("SELECT 1 FROM enviados WHERE clave=?", (clave,)).fetchone():
        return
    L = ["📊 Long Short BTC · resumen del día (papel, sin órdenes)"]
    with LOCK:
        D = dict(ESTADO["datos"])
    for activo, d in D.items():
        for ver, v in d["versiones"].items():
            ops = v["ops"]
            L.append(f"{activo} {ver}: capital ${v['capital']:,.0f} · {len(ops)} ops · R total {sum(o['r'] for o in ops):+.2f}"
                     + (f" · abierta {v['pos']['side']}" if v["pos"] else ""))
    if not conf["telegram"] or telegram("\n".join(L)):
        c.execute("INSERT OR IGNORE INTO enviados VALUES (?,?)", (clave, int(time.time())))
        c.commit()


# ---------------- ciclo ----------------
def ciclo():
    c = con()
    if meta(c, "inicio_papel") is None:
        ini = (int(time.time()) // E.H4 + 1) * E.H4           # el papel empieza con la próxima vela de 4 h
        c.execute("INSERT INTO meta VALUES ('inicio_papel', ?)", (str(ini),))
        c.commit()
        log("papel empieza", hora_et(ini))
    ult_velas, ult_fund = 0, 0
    while True:
        try:
            conf = cfg()
            inicio = int(meta(c, "inicio_papel"))
            ahora = time.time()
            for a in conf["activos"]:
                pv = precio_vivo(a)
                if pv:
                    with LOCK:
                        ESTADO["precio"][a] = pv
            if ahora - ult_velas > 300 or (datetime.now(timezone.utc).minute in (1, 2) and ahora - ult_velas > 90):
                for a in conf["activos"]:
                    actualizar_velas(c, a)
                    d = calcular(c, a, conf, inicio)
                    if d:
                        avisar(c, conf, a, d)
                        with LOCK:
                            ESTADO["datos"][a] = d
                ult_velas = ahora
                with LOCK:
                    ESTADO["listo"], ESTADO["error"], ESTADO["act"] = True, None, int(ahora)
            if ahora - ult_fund > 3600:
                for a in conf["activos"]:
                    actualizar_funding(c, a)
                    with LOCK:
                        ESTADO["funding"][a] = resumen_funding(c, a)
                ult_fund = ahora
            resumen_diario(c, conf)
        except Exception as e:  # noqa: BLE001
            log("error en el ciclo:", e)
            traceback.print_exc()
            with LOCK:
                ESTADO["error"] = str(e)[:200]
        time.sleep(15)


# ---------------- web ----------------
def estado_json(activo):
    with LOCK:
        d = ESTADO["datos"].get(activo)
        precio = ESTADO["precio"].get(activo)
        fund = ESTADO["funding"].get(activo, {})
        base = {"listo": ESTADO["listo"], "error": ESTADO["error"], "act": ESTADO["act"]}
    c = con()
    inicio = int(meta(c, "inicio_papel", "0"))
    c.close()
    if not d:
        return {**base, "activo": activo, "inicio_papel": inicio, "msg": "Cargando historia de velas (la primera vez tarda ~1 min)…"}
    out = {**base, "activo": activo, "precio": precio, "inicio_papel": inicio, "funding": fund,
           "narrador_funding": narrar_funding(activo, fund) if fund else None,
           "velas4": d["velas4"], "velas1": d["velas1"], "versiones": {}}
    for ver, v in d["versiones"].items():
        hist = v["hist"]["ops"]
        out["versiones"][ver] = {
            "nombre": E.VERSIONES[ver]["nombre"], "capital": v["capital"], "ops": v["ops"][-100:], "pos": v["pos"],
            "curva": v["curva"], "narrador": narrar(activo, ver, v, precio, fund), "ind": v["ind"],
            "ult": {k: v["ult"][k] for k in ("t", "regime", "adx", "er", "hurst", "rsi", "volx", "macro_bull", "ema200d", "atr")},
            "hist": {"ops": hist, "capital": v["hist"]["capital"], "curva": v["hist"]["curva"],
                     "r_total": sum(o["r"] for o in hist), "gana": (sum(1 for o in hist if o["pnl"] > 0) / len(hist) * 100) if hist else None}}
    return limpio(out)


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

    def do_GET(self):  # noqa: N802
        u = urllib.parse.urlparse(self.path)
        ruta = u.path[len(PREFIJO):] if u.path.startswith(PREFIJO) else u.path
        q = urllib.parse.parse_qs(u.query)
        try:
            if ruta in ("", "/", "/index.html"):
                with open(os.path.join(APP, "index.html"), "rb") as f:
                    return self._enviar(200, f.read(), "text/html; charset=utf-8")
            if ruta == "/salud":
                with LOCK:
                    ok = {"ok": True, "listo": ESTADO["listo"], "error": ESTADO["error"], "act": ESTADO["act"]}
                return self._enviar(200, json.dumps(ok).encode(), "application/json")
            if ruta == "/api/estado":
                activo = (q.get("activo") or ["BTC"])[0].upper()
                if activo not in PRODUCTOS:
                    return self._enviar(400, b'{"error":"activo no valido"}', "application/json")
                return self._enviar(200, json.dumps(estado_json(activo)).encode(), "application/json")
            return self._enviar(404, b'{"error":"no existe"}', "application/json")
        except Exception as e:  # noqa: BLE001
            log("error web:", e)
            return self._enviar(500, b'{"error":"error interno"}', "application/json")


def main():
    log("Long Short BTC v1 en el puerto", PUERTO, "· solo papel, sin órdenes")
    threading.Thread(target=ciclo, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PUERTO), Web).serve_forever()


if __name__ == "__main__":
    main()
