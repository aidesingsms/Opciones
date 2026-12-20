#!/usr/bin/env python3
"""Aidesing Market - modo sombra multi-moneda (BTC, ETH, SOL, XRP) vs Polymarket US. NO envía órdenes.

Por cada moneda y cada ventana de 5 y 15 min:
  - calcula la probabilidad (misma fórmula que Narrador; bloquea al 80% tras el 35% de la ventana)
  - al bloquear, lee el precio de Polymarket (bbo) del mercado cpc-<moneda>-updown-<w>m-<inicio>z
  - al cerrar, registra el resultado y el settlement oficial de Polymarket
Datos en datos/sombra.csv · resumen: python sombra.py resumen · página en :8500/oficina/narrador/
pagina v1 · aidesing-market v1 · multi-activo v1 · régimen v1 · tendencia v1 · contexto v1
"""
import csv, json, math, os, sys, time, logging, threading, signal   # pendientes v1: signal
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from zoneinfo import ZoneInfo
import urllib.request

ET = ZoneInfo("America/New_York")
PUERTO = int(os.environ.get("NARRADOR_PUERTO", "8500"))
PERMITIDOS = {x.strip() for x in os.environ.get("NARRADOR_PERMITIDOS", "127.0.0.1,2.25.176.106").split(",") if x.strip()}
ACTIVOS = [x.strip().upper() for x in os.environ.get("AM_ACTIVOS", "BTC").split(",") if x.strip()]   # solo BTC; para más: AM_ACTIVOS=BTC,ETH
BASE = os.path.dirname(os.path.abspath(__file__))
PAGINA = os.path.join(BASE, "aidesing.html")
BOT_PAGINA = os.path.join(BASE, "bot.html")                      # panel-bot v1
BOT_OPS = os.path.join(BASE, "datos", "bot_operaciones.csv")
BOT_LATIDO = os.path.join(BASE, "datos", "bot_estado.json")
BOT_LOG = os.path.join(BASE, "datos", "bot.log")
BOT_PARAR = os.path.join(BASE, "PARAR")
DATOS = os.path.join(BASE, "datos")
CSV = os.path.join(DATOS, "sombra.csv")
MERCADOS = os.path.join(DATOS, "mercados.jsonl")
PENDIENTES_F = os.path.join(DATOS, "pendientes.json")   # pendientes v1
PM_PRECIOS = os.path.join(DATOS, "pm_precios.csv")   # modelo v2
CDC = "https://api.crypto.com/exchange/v1/public/"
LOCK, LOCK_AFTER, SIGMA_MIN = 0.80, 0.35, 0.0004
VENTANAS = (5, 15)
POLL = 1                # tiempo real v1: el motor corre cada segundo con precios del websocket
VELAS_CADA = 15         # s entre lecturas REST de velas (el websocket arma la vela en curso)
WS_URL = "wss://stream.crypto.com/exchange/v1/market"
CAMPOS = ["activo", "ventana", "inicio_utc", "slug", "objetivo", "cierre", "llamada", "p_bloqueo", "seg_al_bloquear",
          "pm_bid", "pm_ask", "pm_last", "precio_lado", "ventaja", "resultado", "settlement_pm", "pnl_por_acción",
          "eficiencia_60", "rango_60", "eficiencia_15",
          "t1h_cambio", "t1h_ef", "t1h_vol", "t1h_estado", "t4h_cambio", "t4h_ef", "t4h_vol", "t4h_estado",
          "a_favor_1h", "a_favor_4h",
          "resultado_cdc", "z_objetivo", "imanes_atras", "imanes_adelante", "iman_atras_dist", "iman_adel_dist", "compresion15", "p_viejo", "objetivo_oficial", "fuente", "mom_5", "mom_15", "espera_impulso"]   # impulso v1   # fuente-cb v1   # modelo v2   # niveles v1 · compresión v1   # contexto v1: tendencia 1h/4h con volumen al bloquear   # régimen v1: tendencia vs lateral al momento del bloqueo

log = logging.getLogger("sombra")
_estado = {}                     # activo -> bytes JSON completo
_estado_lock = threading.Lock()
_csv_lock = threading.Lock()


# ---------------- matemáticas de Narrador ----------------
def phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))

def sigma1_v0(cerradas):   # modelo v1 (se conserva para comparar: p_viejo)
    c = [b["c"] for b in cerradas[-31:]]
    lr = [math.log(c[i + 1] / c[i]) for i in range(len(c) - 1)]
    if len(lr) > 4:
        m = sum(lr) / len(lr)
        s = math.sqrt(sum((x - m) ** 2 for x in lr) / (len(lr) - 1))
    else:
        s = 0.0
    return max(s, SIGMA_MIN)

def prob_up_v0(px, objetivo, cerradas, ms_restantes):   # modelo v1
    minutos = max(0.05, ms_restantes / 60000)
    return phi(math.log(px / objetivo) / (sigma1_v0(cerradas) * math.sqrt(minutos)))


# modelo v2: volatilidad ponderada de 60 velas y cierre = promedio de los 60 precios del último minuto (como liquida Polymarket)
EW_LAMBDA, EW_N = 0.94, 60


def sigma1(cerradas):
    c = [b["c"] for b in cerradas[-(EW_N + 1):]]
    lr = [math.log(c[i + 1] / c[i]) for i in range(len(c) - 1) if c[i] > 0]
    if len(lr) < 5:
        return SIGMA_MIN
    s2 = wt = 0.0
    for i, x in enumerate(reversed(lr)):
        s2 += (EW_LAMBDA ** i) * x * x; wt += EW_LAMBDA ** i
    return max(math.sqrt(s2 / wt), SIGMA_MIN)


def minutos_efectivos(ms_restantes):
    """El cierre es el promedio del último minuto: su varianza equivale a (minutos − 2/3); dentro del último minuto, ≈ min³/3."""
    m = ms_restantes / 60000
    return max(0.002, m - 2 / 3 if m >= 1 else m ** 3 / 3)


def prob_up(px, objetivo, cerradas, ms_restantes):
    return phi(math.log(px / objetivo) / (sigma1(cerradas) * math.sqrt(minutos_efectivos(ms_restantes))))


MOM5_MAX, MOM15_MAX = 0.5, 0.6   # impulso v1


def impulso(cerradas):
    """impulso v1: movimiento de los últimos 5 y 15 min en unidades de σ. Si es fuerte, no se bloquea: se espera."""
    c = [b["c"] for b in cerradas[-15:]]
    if len(c) < 15 or min(c) <= 0:
        return 0.0, 0.0, False
    s = sigma1(cerradas)
    m5 = math.log(c[-1] / c[-5]) / (s * math.sqrt(5))
    m15 = math.log(c[-1] / c[-15]) / (s * math.sqrt(15))
    return m5, m15, abs(m5) >= MOM5_MAX or abs(m15) >= MOM15_MAX


# ---------------- datos de Crypto.com ----------------
def _get(url, timeout=10):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)["result"]["data"]

def velas(activo):
    rows = _get(f"{CDC}get-candlestick?instrument_name={activo}_USD&timeframe=1m&count=300")
    return sorted(({"t": int(x["t"]), "o": float(x["o"]), "h": float(x["h"]), "l": float(x["l"]),
                    "c": float(x["c"]), "v": float(x.get("v") or 0)} for x in rows), key=lambda b: b["t"])

_tr, _tr_vistos = {}, {}

def trades(activo):
    lista, vistos = _tr.setdefault(activo, []), _tr_vistos.setdefault(activo, set())
    try:
        rows = _get(f"{CDC}get-trades?instrument_name={activo}_USD&count=150", 8)
    except Exception:
        return lista
    clave = lambda x: x.get("d") or f'{x.get("t")}{x.get("p")}{x.get("q")}'
    for x in rows:
        k = clave(x)
        if k in vistos:
            continue
        vistos.add(k)
        lista.append({"t": int(x["t"]), "p": float(x["p"]), "v": float(x["q"]),
                      "s": 1 if str(x.get("s", "")).upper() == "BUY" else -1})
    ahora = time.time() * 1000
    lista[:] = [x for x in lista if ahora - x["t"] <= 150000][-3000:]
    if len(vistos) > 20000:
        _tr_vistos[activo] = {clave(x) for x in rows}
    return lista


# ---------------- tiempo real (websocket de Crypto.com) ----------------
class Vivo:
    """Recibe cada operación al instante por websocket. Si se cae, el motor vuelve a leer por REST."""
    def __init__(self, activos):
        self.activos = activos
        self.tr = {a: [] for a in activos}
        self.ult_msg = 0.0
        self.lock = threading.Lock()
        self.vistos = set()
        threading.Thread(target=self._bucle, daemon=True).start()

    def ok(self):
        return time.time() - self.ult_msg < 15

    def trades(self, a):
        with self.lock:
            ahora = time.time() * 1000
            self.tr[a] = [x for x in self.tr[a] if ahora - x["t"] <= 150000][-3000:]
            return list(self.tr[a])

    def _bucle(self):
        try:
            import websocket   # websocket-client
        except ImportError:
            log.warning("Falta websocket-client: uso solo REST")
            return
        while True:
            try:
                ws = websocket.create_connection(WS_URL, timeout=20)
                time.sleep(1)   # Crypto.com pide esperar 1 s antes de suscribirse
                ws.send(json.dumps({"id": 1, "method": "subscribe", "nonce": int(time.time() * 1000),
                                    "params": {"channels": [f"trade.{a}_USD" for a in self.activos]}}))
                log.info("Websocket conectado: %s", ", ".join(self.activos))
                while True:
                    m = json.loads(ws.recv())
                    if m.get("method") == "public/heartbeat":
                        ws.send(json.dumps({"id": m.get("id"), "method": "public/respond-heartbeat"}))
                        continue
                    r = m.get("result") or {}
                    if r.get("channel") != "trade":
                        continue
                    a = str(r.get("subscription", "")).split(".")[-1].replace("_USD", "")
                    if a not in self.tr:
                        continue
                    self.ult_msg = time.time()
                    with self.lock:
                        for x in r.get("data") or []:
                            k = x.get("d")
                            if k in self.vistos:
                                continue
                            self.vistos.add(k)
                            self.tr[a].append({"t": int(x["t"]), "p": float(x["p"]), "v": float(x["q"]),
                                               "s": 1 if str(x.get("s", "")).upper() == "BUY" else -1})
                        if len(self.vistos) > 50000:
                            self.vistos = set()
            except Exception as e:
                log.warning("websocket: %s (reconecto en 3 s)", e)
                time.sleep(3)


def con_vivo(vv, tr):
    """Actualiza/abre la vela de 1 min en curso con las operaciones del websocket."""
    if not vv:
        return vv
    vv = [dict(b) for b in vv[-300:]]
    for x in sorted(tr, key=lambda x: x["t"]):
        k = x["t"] // 60000 * 60000
        l = vv[-1]
        if k < l["t"]:
            continue
        if k > l["t"]:
            vv.append({"t": k, "o": x["p"], "h": x["p"], "l": x["p"], "c": x["p"], "v": 0.0, "_vivo": True})
            l = vv[-1]
        if l.get("_vivo") or x["t"] > l.get("_tmax", 0):
            l["c"] = x["p"]; l["h"] = max(l["h"], x["p"]); l["l"] = min(l["l"], x["p"])
            l["_tmax"] = x["t"]
            if l.get("_vivo"):
                l["v"] += x["v"]
    for b in vv:
        b.pop("_vivo", None); b.pop("_tmax", None)
    return vv[-300:]


def slugs(activo, w, inicio_ms):
    """Slug del MERCADO: 'cpc-' + evento, hora de inicio en UTC. Lado largo (Yes) = Up."""
    dt = datetime.fromtimestamp(inicio_ms / 1000, tz=timezone.utc)
    a, t = activo.lower(), f"updown-{w}m-{dt:%Y-%m-%d-%H%M}z"
    return [f"cpc-{a}-{t}", f"cpc{a}-{a}-{t}"]   # BTC: cpc-btc-…  · ETH/SOL/XRP: cpceth-eth-…  (slugs v2)

def num(a):
    if a is None:
        return None
    if isinstance(a, dict):
        a = a.get("value")
    try:
        return float(a)
    except (TypeError, ValueError):
        return None


PM_INTERVALO = 1.2        # s mínimos entre consultas a Polymarket (límite-pm v1)
PM_PAUSA_429 = 300        # s sin consultar tras un bloqueo por exceso (Cloudflare 1015 / 429)
BBO_CADA = 10000          # ms entre refrescos del precio de cada ventana


class Polymarket:
    def _llamar(self, fn, *a):
        """Todas las consultas pasan por aquí: espaciado mínimo y pausa larga si Polymarket nos frena."""
        ahora = time.time()
        if ahora < self.pausa_hasta:
            raise RuntimeError(f"pausa por límite de Polymarket ({int(self.pausa_hasta - ahora)} s)")
        with self._lock:
            espera = self._ultima + PM_INTERVALO - time.time()
            if espera > 0:
                time.sleep(espera)
            self._ultima = time.time()
        try:
            return fn(*a)
        except Exception as e:
            t = (type(e).__name__ + " " + str(e)[:300]).lower()
            if "ratelimit" in t or "rate limit" in t or "1015" in t or "429" in t:
                self.pausa_hasta = time.time() + PM_PAUSA_429
                log.warning("Polymarket limitó las consultas: pauso %d s", PM_PAUSA_429)
            raise

    def __init__(self, cliente=None):
        self.pausa_hasta, self._ultima, self._lock = 0.0, 0.0, threading.Lock()
        if cliente is None:
            from polymarket_us import PolymarketUS
            cliente = PolymarketUS(timeout=5.0, max_retries=0)   # solo datos públicos; sin reintentos lentos (pm-hilo v1)
        self.c = cliente
        self.resuelto = {}
        self.ptb = {}          # modelo v2: slug -> precio oficial de inicio (BRTI)

    def slug_de(self, activo, w, inicio_ms):
        k = (activo, w, inicio_ms)
        if k in self.resuelto:
            return self.resuelto[k]
        for s in slugs(activo, w, inicio_ms):
            try:
                det = self._llamar(self.c.markets.retrieve_by_slug, s)
            except Exception:
                continue
            self.resuelto[k] = s
            try:   # modelo v2
                mk = det.get("market", det) if isinstance(det, dict) else {}
                self.ptb[s] = float(((mk.get("assetPriceTerms") or {}).get("priceToBeat") or {}).get("value"))
            except (TypeError, ValueError, AttributeError):
                pass
            with open(MERCADOS, "a") as f:
                f.write(json.dumps({"slug": s, "visto": datetime.now(timezone.utc).isoformat(), "detalle": det}, default=str) + "\n")
            return s
        try:   # respaldo: leer el evento y tomar el slug de su mercado
            dt = datetime.fromtimestamp(inicio_ms / 1000, tz=timezone.utc)
            e = self._llamar(self.c.events.retrieve_by_slug, f"{activo.lower()}-updown-{w}m-{dt:%Y-%m-%d-%H%M}z")
            e = e.get("event", e) if isinstance(e, dict) else {}
            ms = e.get("markets") or []
            if ms and ms[0].get("slug"):
                self.resuelto[k] = ms[0]["slug"]
                return ms[0]["slug"]
        except Exception:
            pass
        self.resuelto[k] = None
        if len(self.resuelto) > 400:
            for kk in list(self.resuelto)[:200]:
                self.resuelto.pop(kk, None)
        return None

    def bbo(self, slug):
        d = self._llamar(self.c.markets.bbo, slug)
        m = d.get("marketData", d) if isinstance(d, dict) else {}
        return num(m.get("bestBid")), num(m.get("bestAsk")), num(m.get("lastTradePx"))

    def settlement(self, slug):
        try:
            return num(self._llamar(self.c.markets.settlement, slug).get("settlement"))
        except Exception:
            return None


# ---------------- ventanas ----------------
class Ventana:
    def __init__(self, activo, w, inicio, objetivo):
        self.activo, self.w, self.inicio, self.objetivo = activo, w, inicio, objetivo
        self.lock = None
        self.ultimo = objetivo
        self.slug = None


def precio_lado(lado, bid, ask):
    """Costo de comprar el lado. El mercado cotiza 'Up' (Yes). Down = 1 - bid de Up."""
    if lado == "UP":
        return ask
    return None if bid is None else round(1 - bid, 4)


def prom_min(vv, t_ms):
    """Aprox. de BRTI: promedio del minuto ANTES de t (Polymarket promedia 60 precios de ese minuto)."""
    b = next((x for x in vv if x["t"] == t_ms - 60000), None)
    return (b["o"] + b["h"] + b["l"] + b["c"]) / 4 if b else None


def regimen(cerradas, px):
    """Tendencia vs lateral con las velas de 1 min cerradas + precio actual.
    eficiencia = |movimiento neto| / suma de movimientos (1 = línea recta, 0 = va y viene). rango = (máx - mín) / precio."""
    out = {}
    for n, k in ((60, "60"), (15, "15")):
        c = [b["c"] for b in cerradas[-n:]] + [px]
        if len(c) < n // 2:
            continue
        camino = sum(abs(c[i + 1] - c[i]) for i in range(len(c) - 1))
        out["eficiencia_" + k] = round(abs(c[-1] - c[0]) / camino, 3) if camino else 0.0
        if k == "60":
            B = cerradas[-n:]
            out["rango_60"] = round((max(b["h"] for b in B) - min(b["l"] for b in B)) / px * 100, 3)
    return out


def velas_1h(activo):
    rows = _get(f"{CDC}get-candlestick?instrument_name={activo}_USD&timeframe=1h&count=30")
    return sorted(({"t": int(x["t"]), "c": float(x["c"]), "v": float(x.get("v") or 0)} for x in rows), key=lambda b: b["t"])


HORAS = {}   # tendencia v1: velas de 1 h por activo (base de volumen y tendencia de 4 h)


def tendencia(vv, H, px):
    """Tendencia de 1 h y 4 h con volumen. Solo informa: no cambia reglas del bot ni de la sombra.
    Calibrado con el viernes 4-dic (12-22 ET: 4h eficiencia 1.0, volumen x1.3-2.3) vs sábado noche (lateral, x0.4-0.6)."""
    now = time.time() * 1000
    hc = [b for b in H if b["t"] + 3600000 <= now]            # horas completas
    if len(hc) < 12 or len(vv) < 70:
        return None
    vh = sum(b["v"] for b in hc[-24:]) / len(hc[-24:])         # volumen promedio por hora (24 h)
    out = {}
    for n, pts, mins, cmin, efmin in (
            ("1h", [b["c"] for b in vv[-61::5]] + [px], 60, 0.8, 0.40),     # pasos de 5 min
            ("4h", [b["c"] for b in hc[-4:]] + [px], 240, 2.0, 0.50)):      # pasos de 1 h
        camino = sum(abs(pts[i + 1] - pts[i]) for i in range(len(pts) - 1))
        cambio = (px - pts[0]) / pts[0] * 100
        ef = abs(px - pts[0]) / camino if camino else 0.0
        vol = sum(b.get("v", 0) for b in vv[-mins:]) / (vh * mins / 60) if vh else 0.0
        if abs(cambio) >= cmin and ef >= efmin and vol >= 1.3:
            est = "TENDENCIA CON VOLUMEN"
        elif abs(cambio) >= cmin * 0.6 and ef >= efmin:
            est = "Tendencia sin volumen" if vol < 1.3 else "Tendencia"
        elif ef < 0.30 or abs(cambio) < cmin * 0.4:
            est = "Lateral"
        else:
            est = "Mixto"
        out[n] = {"cambio": round(cambio, 2), "eficiencia": round(ef, 2), "vol": round(vol, 2),
                  "dir": "UP" if cambio > 0 else "DOWN", "estado": est}
    fuerte = [k for k in ("1h", "4h") if out[k]["estado"] == "TENDENCIA CON VOLUMEN"]
    out["alerta"] = bool(fuerte) and (len(fuerte) == 2 and out["1h"]["dir"] == out["4h"]["dir"] or fuerte == ["4h"])
    return out


CAMPOS_CTX = ["t1h_cambio", "t1h_ef", "t1h_vol", "t1h_estado", "t4h_cambio", "t4h_ef", "t4h_vol", "t4h_estado", "a_favor_1h", "a_favor_4h"]


def contexto_lock(vv, H, px, lado):
    """contexto v1: foto de la tendencia 1h/4h en el momento del bloqueo (solo registro)."""
    try:
        T = tendencia(vv, H, px)
    except Exception:
        T = None
    if not T:
        return {}
    out = {}
    for k in ("1h", "4h"):
        x = T[k]
        out.update({f"t{k}_cambio": x["cambio"], f"t{k}_ef": x["eficiencia"], f"t{k}_vol": x["vol"], f"t{k}_estado": x["estado"],
                    f"a_favor_{k}": "si" if x["dir"] == lado else "no"})
    return out


# ---------------- niveles v1: imanes, liquidez y order blocks cerca del precio al bloquear (solo registro) ----------------
CAMPOS_NIV = ["z_objetivo", "imanes_atras", "imanes_adelante", "iman_atras_dist", "iman_adel_dist"]


def _agrupar(vv, n):
    out = []
    for b in vv:
        k = b["t"] // (n * 60000) * (n * 60000)
        if out and out[-1]["t"] == k:
            o = out[-1]; o["h"] = max(o["h"], b["h"]); o["l"] = min(o["l"], b["l"]); o["c"] = b["c"]; o["v"] += b.get("v", 0)
        else:
            out.append({"t": k, "o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b.get("v", 0)})
    return out


def _fvgs(B):
    """centros de huecos de 3 velas que siguen sin llenarse"""
    out = []
    for i in range(2, len(B)):
        a, c = B[i - 2], B[i]
        if c["l"] > a["h"]:
            g = (a["h"], c["l"])
        elif c["h"] < a["l"]:
            g = (c["h"], a["l"])
        else:
            continue
        resto = B[i + 1:]
        if not (any(b["l"] <= g[0] for b in resto) and any(b["h"] >= g[1] for b in resto)):
            out.append((g[0] + g[1]) / 2)
    return out


def _liquidez(B, tol=0.0006):
    """máximos o mínimos iguales (swing de 2 velas por lado) que el precio no ha barrido"""
    hs, ls, out = [], [], []
    for i in range(2, len(B) - 2):
        vec = (B[i - 2], B[i - 1], B[i + 1], B[i + 2])
        if B[i]["h"] >= max(b["h"] for b in vec): hs.append((i, B[i]["h"]))
        if B[i]["l"] <= min(b["l"] for b in vec): ls.append((i, B[i]["l"]))
    for arr, alto in ((hs, True), (ls, False)):
        for a in range(len(arr)):
            for b in range(a + 1, len(arr)):
                (i1, p1), (i2, p2) = arr[a], arr[b]
                if abs(p1 - p2) / p1 > tol:
                    continue
                lvl = max(p1, p2) if alto else min(p1, p2)
                if not any((x["h"] > lvl) if alto else (x["l"] < lvl) for x in B[i2 + 1:]):
                    out.append(lvl)
    return out


def _obs(B):
    """order blocks no rotos: (tipo, lo, hi). Alcista = última vela bajista antes de un impulso que rompe las 5 previas."""
    if len(B) < 25:
        return []
    rng = sum(b["h"] - b["l"] for b in B) / len(B)
    res = []
    for i in range(6, len(B) - 1):
        imp, ob, prev = B[i + 1], B[i], B[i - 5:i + 1]
        if abs(imp["c"] - imp["o"]) < 1.5 * rng:
            continue
        if imp["c"] > imp["o"] and imp["c"] > max(b["h"] for b in prev) and ob["c"] < ob["o"]:
            z = ("alc", ob["l"], max(ob["o"], ob["c"]))
        elif imp["c"] < imp["o"] and imp["c"] < min(b["l"] for b in prev) and ob["c"] > ob["o"]:
            z = ("baj", min(ob["o"], ob["c"]), ob["h"])
        else:
            continue
        if not any((b["c"] < z[1]) if z[0] == "alc" else (b["c"] > z[2]) for b in B[i + 2:]):
            res.append(z)
    return res


def niveles_lock(cerradas, px, objetivo, lado, U):
    """Ubica cada nivel en unidades de U (movimiento esperado hasta el cierre): + = a favor de la llamada, - = hacia el objetivo.
    'atrás' = entre el precio y el objetivo (+0.5 U de margen); 'adelante' = hasta 1 U a favor. Solo registro."""
    a = 1 if lado == "UP" else -1
    x = lambda lvl: a * (lvl - px) / U
    z = x(objetivo)
    B5 = _agrupar(cerradas, 5)
    vol, sv = {}, 0.0
    for b in cerradas:
        tp = (b["h"] + b["l"] + b["c"]) / 3
        k = round(tp / 25) * 25
        vol[k] = vol.get(k, 0) + b.get("v", 0); sv += b.get("v", 0)
    vw = sum((b["h"] + b["l"] + b["c"]) / 3 * b.get("v", 0) for b in cerradas) / sv if sv else None
    imanes = {"poc5h": [max(vol, key=vol.get)] if vol else [], "vwap5h": [vw] if vw else [],
              "fvg5m": _fvgs(B5), "liq1m": _liquidez(cerradas[-120:]), "liq5m": _liquidez(B5),
              "redondo": [math.floor(px / 500) * 500, math.ceil(px / 500) * 500]}
    atras, adel, d_at, d_ad = [], [], [], []
    for k, lv in imanes.items():
        xs = [x(l) for l in lv if l]
        at = [v for v in xs if z - 0.5 <= v < 0]
        ad = [v for v in xs if 0 <= v <= 1.0]
        if at: atras.append(k); d_at.append(max(at))
        if ad: adel.append(k); d_ad.append(min(ad))
    for nom, B in (("1m", cerradas[-120:]), ("5m", B5)):
        for tipo, lo, hi in _obs(B):
            favor = (tipo == "alc") == (a == 1)
            x0, x1 = sorted((x(lo), x(hi)))
            if favor and x1 >= z and x0 <= 0:
                atras.append(f"ob{nom}_colchon")
            if not favor and x0 <= 1.0 and x1 >= -0.2:
                adel.append(f"ob{nom}_contra")
    return {"z_objetivo": round(z, 3), "imanes_atras": ";".join(sorted(set(atras))), "imanes_adelante": ";".join(sorted(set(adel))),
            "iman_atras_dist": round(max(d_at), 3) if d_at else "", "iman_adel_dist": round(min(d_ad), 3) if d_ad else ""}


def niveles_seguro(cerradas, px, objetivo, lado, ms_restantes):
    try:
        U = px * sigma1(cerradas) * math.sqrt(max(0.05, ms_restantes / 60000))
        return niveles_lock(cerradas, px, objetivo, lado, U)
    except Exception as e:
        log.warning("niveles: %s", e)
        return {}


# ---------------- compresión v1: velas de 15m muy pequeñas (zona sin ventaja) + velas 1h/4h/día para la página ----------------
TF_PAGINA = {"60": "1h", "240": "4h", "1440": "1D"}
HTF = {}                  # (activo, tf de Crypto.com) -> lista de velas
COMP = {}                 # activo -> estado de compresión
COMP_N, COMP_REF = 4, 284             # 4 velas de 15m contra la mediana de ~3 días
COMP_ZONA, COMP_FUERTE = 0.7, 0.5     # rango de las 4 velas / rango normal de 4 velas


def velas_tf(activo, tf):
    rows = _get(f"{CDC}get-candlestick?instrument_name={activo}_USD&timeframe={tf}&count=300")
    return sorted(({"t": int(x["t"]), "o": float(x["o"]), "h": float(x["h"]), "l": float(x["l"]),
                    "c": float(x["c"]), "v": float(x.get("v") or 0)} for x in rows), key=lambda b: b["t"])


def compresion(B15, now):
    """Rango de las últimas 4 velas de 15m cerradas comparado con lo normal (mediana del rango de una vela x raíz de 4).
    < 0.7 = zona de compresión (velas muy pequeñas). También cuenta cuántas velas lleva así y da los bordes de la zona."""
    B = [b for b in B15 if b["t"] + 900000 <= now]
    if len(B) < COMP_N + 50:
        return None
    ref = B[-(COMP_REF + COMP_N):-COMP_N]
    rangos = sorted((b["h"] - b["l"]) / b["c"] for b in ref)
    normal = rangos[len(rangos) // 2] * math.sqrt(COMP_N)
    cuerpos = sorted(abs(b["c"] - b["o"]) / b["c"] for b in ref)

    def razon(fin):
        X = B[fin - COMP_N:fin]
        return (max(b["h"] for b in X) - min(b["l"] for b in X)) / X[-1]["c"] / normal

    r = razon(len(B))
    velas_zona, fin = 0, len(B)
    while fin - COMP_N >= 0 and razon(fin) < COMP_ZONA and velas_zona < 96:
        velas_zona += 1; fin -= 1
    X = B[-(COMP_N + max(0, velas_zona - 1)):] if velas_zona else B[-COMP_N:]
    cuerpo = sum(abs(b["c"] - b["o"]) / b["c"] for b in B[-COMP_N:]) / COMP_N / cuerpos[len(cuerpos) // 2]
    estado = "fuerte" if r < COMP_FUERTE else "zona" if r < COMP_ZONA else "normal"
    return {"razon": round(r, 3), "cuerpo": round(cuerpo, 3), "estado": estado, "velas": velas_zona,
            "desde": X[0]["t"], "lo": min(b["l"] for b in X), "hi": max(b["h"] for b in X), "ts": int(now)}


def hilo_htf():
    """Cada 30 s: velas de 15m (compresión) y 1h/4h/día (gráfica). Fuera del motor para no frenarlo."""
    while True:
        for a in ACTIVOS:
            for tf in ("15m", "1h", "4h", "1D"):
                try:
                    HTF[(a, tf)] = velas_tf(a, tf)
                except Exception as e:
                    log.warning("velas %s %s: %s", a, tf, e)
                time.sleep(0.3)
            try:
                c = compresion(HTF.get((a, "15m"), []), time.time() * 1000)
                antes = (COMP.get(a) or {}).get("estado")
                COMP[a] = c
                if c and antes and (antes == "normal") != (c["estado"] == "normal"):
                    log.info("COMPRESIÓN %s: %s -> %s (rango %.2f de lo normal)", a, antes, c["estado"], c["razon"])
            except Exception as e:
                log.warning("compresión %s: %s", a, e)
        time.sleep(30)


def migrar_csv():
    """Agrega la columna 'activo' a un sombra.csv viejo (todo lo anterior era BTC)."""
    if not os.path.exists(CSV):
        with open(CSV, "w", newline="") as f:
            csv.writer(f).writerow(CAMPOS)
        return
    with open(CSV) as f:
        filas = list(csv.DictReader(f))
        f.seek(0)
        cab = next(csv.reader(f), [])
    if cab == CAMPOS:
        return
    copia = CSV + (".pre-multi" if "activo" not in cab else ".pre-" + datetime.now(ET).strftime("%Y%m%d-%H%M%S"))
    os.replace(CSV, copia)
    with open(CSV, "w", newline="") as f:
        w = csv.DictWriter(f, CAMPOS)
        w.writeheader()
        for r in filas:
            r["activo"] = r.get("activo") or "BTC"
            if "resultado_cdc" not in cab and r.get("llamada") and r.get("settlement_pm") not in ("", None):   # niveles v1
                r["resultado_cdc"] = r.get("resultado", "")
                r["resultado"] = "W" if (float(r["settlement_pm"]) >= 0.5) == (r["llamada"] == "UP") else "L"
            w.writerow({k: r.get(k, "") for k in CAMPOS})
    log.info("sombra.csv actualizado a las columnas nuevas (%d filas; copia en %s)", len(filas), os.path.basename(copia))


# ---------------- fuente-cb v1: precio de Coinbase para la probabilidad ----------------
CB_URL = "https://api.exchange.coinbase.com/products/"
CB_FRESCO_MS = 5000        # un precio de Coinbase más viejo que esto no se usa
CB_DESVIO_MAX = 0.003      # si Coinbase y Crypto.com difieren más de 30 pb en el movimiento de la ventana, se usa Crypto.com
CB_TRADE_MAX_S = 30        # fuente-cb v2: si la última operación de Coinbase tiene más de esto, el ticker no se usa
CB_MIN_TICKS = 30          # lecturas mínimas en el minuto antes del inicio para promediarlas (si no, la vela de 1 min)


def _get_cb(ruta, timeout=4):
    req = urllib.request.Request(CB_URL + ruta, headers={"User-Agent": "aidesing-sombra/1.0"})   # sin nombre Coinbase responde 403
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def ticker_fresco(d, ahora_s):
    """fuente-cb v2: True si la última operación del ticker (campo time) tiene <= CB_TRADE_MAX_S. Sin hora legible: True."""
    try:
        t = datetime.strptime(str(d["time"])[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except (KeyError, ValueError):
        return True
    return ahora_s - t <= CB_TRADE_MAX_S


class Coinbase:
    """Lee el precio de Coinbase cada segundo y el promedio del minuto antes de cada inicio de ventana."""
    def __init__(self, activos):
        self.activos = activos
        self.tk = {a: [] for a in activos}     # activo -> [(t_ms, precio)] de los últimos 20 min
        self.prom_vela = {}                    # (activo, t0) -> (promedio o None, cuándo se intentó)
        self.lock = threading.Lock()
        self.ult_aviso = 0.0
        threading.Thread(target=self._bucle, daemon=True).start()

    def px(self, a):
        with self.lock:
            t = self.tk.get(a) or []
            if t and time.time() * 1000 - t[-1][0] <= CB_FRESCO_MS:
                return t[-1][1]
        return None

    def prom(self, a, t0):
        with self.lock:
            v = [p for t, p in self.tk.get(a, []) if t0 - 60000 <= t < t0]
            if len(v) >= CB_MIN_TICKS:
                return sum(v) / len(v)
            return (self.prom_vela.get((a, t0)) or (None, 0))[0]

    def _vela(self, a, t0):
        """Promedio OHLC/4 de la vela de 1 min anterior a t0 (al arrancar a mitad de ventana no hay lecturas propias)."""
        ini = datetime.fromtimestamp((t0 - 60000) / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        fin = datetime.fromtimestamp(t0 / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for f in _get_cb(f"{a}-USD/candles?granularity=60&start={ini}&end={fin}"):
            if int(f[0]) * 1000 == t0 - 60000:          # [tiempo, mín, máx, apertura, cierre, volumen]
                return (float(f[1]) + float(f[2]) + float(f[3]) + float(f[4])) / 4
        return None

    def _bucle(self):
        while True:
            t_vuelta = time.time()
            for a in self.activos:
                try:
                    d = _get_cb(f"{a}-USD/ticker")
                    if not ticker_fresco(d, time.time()):   # fuente-cb v2: Coinbase sin operaciones recientes
                        if time.time() - self.ult_aviso > 300:
                            self.ult_aviso = time.time()
                            log.warning("Coinbase %s: última operación vieja (%s), uso Crypto.com", a, d.get("time"))
                        continue
                    with self.lock:
                        ahora = time.time() * 1000
                        self.tk[a] = [x for x in self.tk[a] if ahora - x[0] <= 1200000] + [(ahora, float(d["price"]))]
                    now = int(time.time() * 1000)
                    for w in VENTANAS:
                        t0 = now // (w * 60000) * (w * 60000)
                        with self.lock:
                            n = sum(1 for t, _ in self.tk[a] if t0 - 60000 <= t < t0)
                            previo = self.prom_vela.get((a, t0))
                        if n < CB_MIN_TICKS and (previo is None or (previo[0] is None and time.time() - previo[1] > 30)):
                            val = self._vela(a, t0)
                            with self.lock:
                                self.prom_vela[(a, t0)] = (val, time.time())
                                if len(self.prom_vela) > 200:
                                    self.prom_vela = dict(list(self.prom_vela.items())[-50:])
                except Exception as e:  # noqa: BLE001 — si Coinbase falla, la sombra sigue con Crypto.com
                    if time.time() - self.ult_aviso > 300:
                        self.ult_aviso = time.time()
                        log.warning("Coinbase %s: %s (uso Crypto.com mientras tanto)", a, e)
            time.sleep(max(0.2, 1 - (time.time() - t_vuelta)))


def migrar_pm_precios():
    """fuente-cb v1: si pm_precios.csv tiene columnas viejas, se guarda aparte y se empieza uno nuevo."""
    if not os.path.exists(PM_PRECIOS):
        return
    with open(PM_PRECIOS) as f:
        cab = next(csv.reader(f), [])
    if "fuente" not in cab:
        copia = PM_PRECIOS + ".pre-" + datetime.now(ET).strftime("%Y%m%d-%H%M%S")
        os.replace(PM_PRECIOS, copia)
        log.info("pm_precios.csv con columnas nuevas (copia del anterior en %s)", os.path.basename(copia))


class Motor:
    def __init__(self, pm, ahora=lambda: time.time() * 1000):
        self.pm, self.ahora = pm, ahora
        self.cur = {}             # (activo, w) -> Ventana
        self.pendientes = []
        self.eventos = []
        self.pm_vivo = {}
        self.ult = {}             # activo -> {"px", "velas", "trades", "ts"}
        self.arranque = self.ahora()
        os.makedirs(DATOS, exist_ok=True)
        migrar_csv()
        self.cargar_pendientes()   # pendientes v1
        migrar_pm_precios()        # fuente-cb v1
        self.cb = None             # fuente-cb v1: main() le pone Coinbase

    def paso(self, activo, vv, tr=None):
        now = self.ahora()
        cerradas = [b for b in vv if b["t"] + 60000 <= now]
        px = vv[-1]["c"]
        if tr:
            ult = max(tr, key=lambda x: x["t"])
            if ult["t"] >= vv[-1]["t"]:
                px = ult["p"]
        for w in VENTANAS:
            ms = w * 60000
            st = (int(now) // ms) * ms
            C = self.cur.get((activo, w))
            if C and C.inicio != st:
                self.cerrar(C, vv)
                C = None
            if C is None:
                C = self.cur[(activo, w)] = Ventana(activo, w, st, prom_min(vv, st) or px)
                log.info("Nueva %s %sm %s objetivo %.4f", activo, w, iso(st), C.objetivo)
            C.ultimo = px
            C.imp_ahora = False   # impulso v1
            if C.lock or len(cerradas) < 6:
                continue
            px_m, obj_m, fuente = self.precio_modelo(activo, C, px)   # fuente-cb v1
            p = prob_up(px_m, obj_m, cerradas, st + ms - now)
            lado, pl = ("UP", p) if p >= 0.5 else ("DOWN", 1 - p)
            pv = prob_up_v0(px, C.objetivo, cerradas, st + ms - now)   # modelo v2: el viejo, para comparar
            if (now - st) / ms >= LOCK_AFTER and pl >= LOCK:
                m5, m15, fuerte = impulso(cerradas)   # impulso v1
                if fuerte:
                    if not getattr(C, "espera_imp", ""):
                        C.espera_imp = lado
                        log.info("ESPERA %s %sm %s %.1f%%: impulso fuerte (mom5 %.2f, mom15 %.2f)", activo, w, lado, pl * 100, m5, m15)
                        self.evento("espera", activo, w, f"{activo} {w}m espera: impulso fuerte {'↑' if lado == 'UP' else '↓'} {pl*100:.0f}%")
                    C.imp_ahora = True
                    continue
                bid = ask = last = None
                c = self.pm_vivo.get(C.slug) if C.slug else None
                fresco = bool(c and now - c[0] <= 8000 and c[1:] != (None, None, None))
                if fresco:
                    bid, ask, last = c[1], c[2], c[3]
                pr = precio_lado(lado, bid, ask)
                C.lock = {"lado": lado, "p": pl, "seg": round((now - st) / 1000), "bid": bid, "ask": ask, "last": last, "precio": pr,
                          **regimen(cerradas, px), **contexto_lock(vv, HORAS.get(activo, []), px, lado),
                          **niveles_seguro(cerradas, px, C.objetivo, lado, st + ms - now),
                          "compresion15": (COMP.get(activo) or {}).get("razon", ""),
                          "p_viejo": round(pv if lado == "UP" else 1 - pv, 4), "fuente": fuente,
                          "mom_5": round(m5, 3), "mom_15": round(m15, 3)}   # impulso v1   # modelo v2 · fuente-cb v1
                if not fresco:
                    C.lock["_pend"] = True      # el hilo de Polymarket completa el precio en segundos
                log.info("LLAMADA %s %sm %s %.1f%% | PM bid %s ask %s -> %s", activo, w, lado, pl * 100, bid, ask, pr)
                self.evento("lock", activo, w, f"{activo} {w}m bloqueada {'↑ ARRIBA' if lado == 'UP' else '↓ ABAJO'} {pl*100:.1f}%"
                            + (f" · PM {pr:.2f} · ventaja {(pl-pr)*100:+.1f}" if pr is not None else " · sin precio PM"), lado=lado)
        self.ult[activo] = {"px": px, "velas": vv[-300:], "trades": [x for x in (tr or []) if now - x["t"] <= 65000][-1500:], "ts": int(now), "cerradas": cerradas}

    # ---------- página ----------
    def evento(self, tipo, activo, w, texto, **extra):
        self.eventos.insert(0, {"ts": int(self.ahora()), "tipo": tipo, "activo": activo, "w": w, "texto": texto, **extra})
        del self.eventos[60:]

    def pm_actual(self, slug, now):
        if not slug:
            return None
        c = self.pm_vivo.get(slug)
        if not c:
            return None
        return {"bid": c[1], "ask": c[2], "last": c[3], "ts": int(c[0])}

    # ---------- hilo de Polymarket: nada de esto frena al motor (pm-hilo v1) ----------
    def hilo_pm(self):
        while True:
            t0 = time.time()
            try:
                self.ciclo_pm()
            except Exception as e:
                log.warning("hilo Polymarket: %s", e)
            time.sleep(max(0.5, 3 - (time.time() - t0)))

    def ciclo_pm(self):
        for C in list(self.cur.values()):
            if C.slug is None and not getattr(C, "slug_intentado", False) and time.time() >= self.pm.pausa_hasta:
                C.slug_intentado = True
                C.slug = self.pm.slug_de(C.activo, C.w, C.inicio)
                if C.slug is None and time.time() < self.pm.pausa_hasta:
                    C.slug_intentado = False; self.pm.resuelto.pop((C.activo, C.w, C.inicio), None)
                if C.slug:
                    C.ptb = self.pm.ptb.get(C.slug)   # modelo v2
                    log.info("Mercado %s %sm %s -> %s · objetivo oficial %s", C.activo, C.w, iso(C.inicio), C.slug, C.ptb)
            if not C.slug:
                continue
            now = self.ahora()
            c = self.pm_vivo.get(C.slug)
            pend = bool(C.lock and C.lock.get("_pend"))
            if time.time() < self.pm.pausa_hasta:
                break
            if pend or not c or now - c[0] > BBO_CADA:
                try:
                    bid, ask, last = self.pm.bbo(C.slug)
                except Exception:
                    bid = ask = last = None
                self.pm_vivo[C.slug] = (self.ahora(), bid, ask, last)
                self.registrar_pm(C, bid, ask, last)   # modelo v2
                if pend and (bid is not None or ask is not None):
                    L = C.lock
                    L.update(bid=bid, ask=ask, last=last, precio=precio_lado(L["lado"], bid, ask))
                    L.pop("_pend", None)
                    log.info("Precio PM al bloquear %s %sm: bid %s ask %s -> %s", C.activo, C.w, bid, ask, L["precio"])
        if len(self.pm_vivo) > 40:
            for k in sorted(self.pm_vivo, key=lambda k: self.pm_vivo[k][0])[:20]:
                self.pm_vivo.pop(k, None)
        self.revisar_settlements()

    def registrar_pm(self, C, bid, ask, last):
        """modelo v2: precio de Polymarket de la ventana cada ~10 s, con la probabilidad nueva y la vieja (para estudiar entrar antes)."""
        try:
            U, now = self.ult.get(C.activo), self.ahora()
            if not U or len(U.get("cerradas") or []) < 6:
                return
            rest = C.inicio + C.w * 60000 - now
            px_m, obj_m, fuente = self.precio_modelo(C.activo, C, U["px"])   # fuente-cb v1
            p, pv = prob_up(px_m, obj_m, U["cerradas"], rest), prob_up_v0(U["px"], C.objetivo, U["cerradas"], rest)
            nuevo = not os.path.exists(PM_PRECIOS)
            with open(PM_PRECIOS, "a", newline="") as f:
                w = csv.writer(f)
                if nuevo:
                    w.writerow(["ts_utc", "activo", "slug", "ventana", "seg", "bid", "ask", "last", "px", "objetivo", "objetivo_oficial", "p_up", "p_up_viejo", "lock", "fuente", "px_cb", "obj_cb"])
                w.writerow([iso(now) + f":{int(now / 1000) % 60:02d}", C.activo, C.slug, f"{C.w}m", round((now - C.inicio) / 1000), fmt(bid), fmt(ask), fmt(last),
                            round(U["px"], 4), round(C.objetivo, 4), getattr(C, "ptb", "") or "", round(p, 4), round(pv, 4), (C.lock or {}).get("lado", ""),
                            fuente, round(px_m, 4) if fuente == "coinbase" else "", round(obj_m, 4) if fuente == "coinbase" else ""])
        except Exception as e:  # noqa: BLE001 — el registro nunca frena a la sombra
            log.warning("registro de precios PM: %s", e)

    def precio_modelo(self, activo, C, px):
        """fuente-cb v1: (precio, objetivo, fuente) para la probabilidad. Coinbase contra su propio promedio del minuto antes
        del inicio; si falta, está viejo o se separa de Crypto.com, Crypto.com como antes."""
        cb = getattr(self, "cb", None)
        if cb:
            pc, oc = cb.px(activo), cb.prom(activo, C.inicio)
            if pc and oc and C.objetivo:
                if abs(math.log(pc / oc) - math.log(px / C.objetivo)) <= CB_DESVIO_MAX:
                    return pc, oc, "coinbase"
                if getattr(C, "_aviso_cb", False) is False:
                    C._aviso_cb = True
                    log.warning("Coinbase se separa de Crypto.com en %s %sm (%.5f vs %.5f): uso Crypto.com", activo, C.w, pc / oc, px / C.objetivo)
        return px, C.objetivo, "crypto.com"

    def ventanas_de(self, activo, now):
        U = self.ult.get(activo)
        V = {}
        for w in VENTANAS:
            C = self.cur.get((activo, w))
            if not C or not U:
                continue
            ms = w * 60000
            cer = U["cerradas"]
            px_m, obj_m, _ = self.precio_modelo(activo, C, U["px"])   # fuente-cb v1
            p = prob_up(px_m, obj_m, cer, C.inicio + ms - now) if len(cer) >= 6 else None
            V[str(w)] = {"w": w, "inicio": C.inicio, "fin": C.inicio + ms, "objetivo": C.objetivo,
                         "p_up": None if p is None else round(p, 4), "lock": C.lock, "slug": C.slug,
                         "pm": self.pm_actual(C.slug, now), "impulso": bool(getattr(C, "imp_ahora", False) and not C.lock)}   # impulso v1
        return V

    def publicar(self):
        now = self.ahora()
        rec_all = record_csv()
        resumen = {}
        for a in ACTIVOS:
            U = self.ult.get(a)
            if not U:
                continue
            vv = U["velas"]
            V = self.ventanas_de(a, now)
            hoy = [b for b in vv if datetime.fromtimestamp(b["t"] / 1000, ET).date() == datetime.now(ET).date()]
            resumen[a] = {"px": U["px"], "apertura": hoy[0]["o"] if hoy else None, "ts": U["ts"],
                          "ventanas": {k: {"p_up": v["p_up"], "lock": v["lock"], "objetivo": v["objetivo"], "fin": v["fin"]} for k, v in V.items()},
                          "record": {w: (rec_all.get(a, {}).get(w, {}) or {}).get("hoy") for w in ("5m", "15m")}}
            U["V"] = V
        bytes_por = {}
        for a in ACTIVOS:
            U = self.ult.get(a)
            if not U:
                continue
            d = {"ok": True, "activo": a, "activos": ACTIVOS, "ts": int(now), "px": U["px"], "velas": U["velas"], "trades": U["trades"],
                 "ventanas": U.get("V", {}), "record": rec_all.get(a, {}), "resumen": resumen,
                 "eventos": [e for e in self.eventos if e.get("activo") == a][:25], "eventos_todos": self.eventos[:25],
                 "arranque": int(self.arranque), "pendientes": len(self.pendientes),
                 "tendencia": tendencia(U["velas"], HORAS.get(a, []), U["px"]) if HORAS.get(a) else None,
                 "compresion": COMP.get(a)}
            bytes_por[a] = json.dumps(d, default=str).encode()
        with _estado_lock:
            _estado.clear()
            _estado.update(bytes_por)

    def cerrar(self, C, vv):
        ms = C.w * 60000
        cierre = prom_min(vv, C.inicio + ms) or C.ultimo
        L = C.lock
        if L:
            L.pop("_pend", None)
        if not L:
            res = "P"
        else:
            arriba = cierre >= C.objetivo          # Polymarket: Up si fin >= inicio
            res = "W" if arriba == (L["lado"] == "UP") else "L"
        fila = {"activo": C.activo, "ventana": f"{C.w}m", "inicio_utc": iso(C.inicio), "slug": C.slug or "",
                "objetivo": round(C.objetivo, 6), "cierre": round(cierre, 6), "llamada": L["lado"] if L else "",
                "p_bloqueo": round(L["p"], 4) if L else "", "seg_al_bloquear": L["seg"] if L else "",
                "pm_bid": fmt(L and L["bid"]), "pm_ask": fmt(L and L["ask"]), "pm_last": fmt(L and L["last"]),
                "precio_lado": fmt(L and L["precio"]),
                "ventaja": round(L["p"] - L["precio"], 4) if L and L["precio"] is not None else "",
                "resultado": res, "settlement_pm": "", "pnl_por_acción": "",
                "eficiencia_60": L.get("eficiencia_60", "") if L else "", "rango_60": L.get("rango_60", "") if L else "",
                "eficiencia_15": L.get("eficiencia_15", "") if L else "",
                **{k: (L.get(k, "") if L else "") for k in CAMPOS_CTX + CAMPOS_NIV + ["compresion15", "p_viejo", "fuente"]},
                "objetivo_oficial": getattr(C, "ptb", "") or "",   # modelo v2
                "mom_5": L.get("mom_5", "") if L else "", "mom_15": L.get("mom_15", "") if L else "",
                "espera_impulso": getattr(C, "espera_imp", "") or ""}   # impulso v1
        log.info("CIERRE %s %sm %s objetivo %.4f cierre %.4f -> %s", C.activo, C.w, iso(C.inicio), C.objetivo, cierre, res)
        if L:
            self.evento("res", C.activo, C.w, f"{C.activo} {C.w}m {'GANADA' if res == 'W' else 'PERDIDA'} · llamada {'↑' if L['lado'] == 'UP' else '↓'} · cierre {cierre:,.4g} vs {C.objetivo:,.4g}", res=res)
        if C.slug and L:
            self.pendientes.append((self.ahora() + 90000, fila))
        else:
            self.escribir(fila)

    def cargar_pendientes(self):
        """pendientes v1: retoma las ventanas que esperaban liquidación cuando la sombra se apagó."""
        if not os.path.exists(PENDIENTES_F):
            return
        try:
            with open(PENDIENTES_F) as f:
                guardadas = json.load(f)
            with open(CSV) as f:
                ya = {(r.get("ventana"), r.get("inicio_utc"), r.get("activo")) for r in csv.DictReader(f)}
            nuevas = [(d, fl) for d, fl in guardadas if (fl.get("ventana"), fl.get("inicio_utc"), fl.get("activo")) not in ya]
            self.pendientes.extend(nuevas)
            os.replace(PENDIENTES_F, PENDIENTES_F + ".usado")
            log.info("Retomo %d ventanas pendientes de liquidar (de %d guardadas)", len(nuevas), len(guardadas))
        except (OSError, ValueError) as e:
            log.warning("No pude retomar los pendientes: %s", e)

    def guardar_pendientes(self):
        with open(PENDIENTES_F, "w") as f:
            json.dump(list(self.pendientes), f)
        log.info("Apagado: %d ventanas pendientes guardadas en %s", len(self.pendientes), os.path.basename(PENDIENTES_F))

    def revisar_settlements(self):
        if time.time() < self.pm.pausa_hasta:
            return
        now, quedan = self.ahora(), []
        lista = list(self.pendientes)   # pendientes v1: la lista no se vacía mientras se consulta
        for due, fila in lista:
            if now < due:
                quedan.append((due, fila)); continue
            s = self.pm.settlement(fila["slug"])
            intentos = fila.pop("_intentos", 0)
            if s is None and intentos < 10:
                fila["_intentos"] = intentos + 1
                quedan.append((now + 60000, fila)); continue
            fila["settlement_pm"] = fmt(s)
            if s is not None:   # niveles v1: el W/L oficial es el de Polymarket; el de Crypto.com queda en resultado_cdc
                fila["resultado_cdc"] = fila["resultado"]
                fila["resultado"] = "W" if (s >= 0.5) == (fila["llamada"] == "UP") else "L"
                if fila["resultado"] != fila["resultado_cdc"]:
                    log.info("CORRECCIÓN %s %s %s: Crypto.com %s, Polymarket %s", fila["activo"], fila["ventana"], fila["inicio_utc"],
                             fila["resultado_cdc"], fila["resultado"])
                    self.evento("res", fila["activo"], int(fila["ventana"][:-1]),
                                f"{fila['activo']} {fila['ventana']} {fila['inicio_utc']} corregida por Polymarket: "
                                f"{'GANADA' if fila['resultado'] == 'W' else 'PERDIDA'}", res=fila["resultado"])
            pr = num(fila["precio_lado"])
            if s is not None and pr is not None:
                gano = (s >= 0.5) == (fila["llamada"] == "UP")
                fila["pnl_por_acción"] = round((1 - pr) if gano else -pr, 4)
            self.escribir(fila)
        ids = {id(x[1]) for x in lista}
        self.pendientes = [x for x in self.pendientes if id(x[1]) not in ids] + quedan   # pendientes v1: conserva las que llegaron mientras tanto

    def escribir(self, fila):
        fila.pop("_intentos", None)
        with _csv_lock, open(CSV, "a", newline="") as f:
            csv.DictWriter(f, CAMPOS).writerow(fila)


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")

def fmt(x):
    return "" if x is None or x is False else x


# ---------------- récord ----------------
_rec_cache = {"mt": None, "d": None}

def record_csv():
    try:
        mt = os.path.getmtime(CSV)
    except OSError:
        return {}
    if _rec_cache["mt"] == mt:
        return _rec_cache["d"]
    filas = list(csv.DictReader(open(CSV)))
    hoy = datetime.now(ET).date()
    def dia(f):
        try:
            return datetime.strptime(f["inicio_utc"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).astimezone(ET).date()
        except ValueError:
            return None
    def resumen_de(F):
        L = [f for f in F if f["llamada"]]
        pr = [float(f["precio_lado"]) for f in L if f["precio_lado"]]
        va = [float(f["ventaja"]) for f in L if f["ventaja"]]
        pnl = [float(f["pnl_por_acción"]) for f in L if f["pnl_por_acción"]]
        w = sum(f["resultado"] == "W" for f in L)
        return {"ventanas": len(F), "llamadas": len(L), "w": w, "l": len(L) - w,
                "precio": round(sum(pr) / len(pr), 3) if pr else None,
                "ventaja": round(sum(va) / len(va), 3) if va else None,
                "pnl": round(sum(pnl), 2) if pnl else None, "con_precio": len(pnl),
                "p_prom": round(sum(float(f["p_bloqueo"]) for f in L) / len(L), 4) if L else None}
    out = {}
    for a in sorted({f.get("activo") or "BTC" for f in filas} | set(ACTIVOS)):
        Fa = [f for f in filas if (f.get("activo") or "BTC") == a]
        out[a] = {w: {"hoy": resumen_de([f for f in Fa if f["ventana"] == w and dia(f) == hoy]),
                      "total": resumen_de([f for f in Fa if f["ventana"] == w])} for w in ("5m", "15m")}
        out[a]["ultimas"] = [{k: f.get(k, "") for k in ("ventana", "inicio_utc", "llamada", "p_bloqueo", "precio_lado", "ventaja", "resultado", "settlement_pm", "pnl_por_acción")}
                             for f in Fa[-40:]][::-1]
    _rec_cache.update(mt=mt, d=out)
    return out


# ---------------- web ----------------
def bot_datos():
    """Todo lo que muestra el panel del bot (solo lectura de sus archivos)."""
    lat = None
    try:
        with open(BOT_LATIDO) as f:
            lat = json.load(f)
    except (OSError, ValueError):
        pass
    ops = []
    try:
        with open(BOT_OPS) as f:
            ops = list(csv.DictReader(f))
    except OSError:
        pass
    reales = [r for r in ops if r.get("modo") == "real" and r.get("orden_id") and float(r.get("llenado") or 0) > 0]
    liq = [r for r in reales if r.get("pnl") not in ("", None)]
    hoy = datetime.now(ET).strftime("%Y-%m-%d")
    pnl = lambda F: round(sum(float(r["pnl"]) for r in F), 2)
    curva, acum = [], 0.0
    for r in liq:
        acum += float(r["pnl"]); curva.append({"t": r["ts_et"], "pnl": round(acum, 2)})
    cola = []
    try:
        with open(BOT_LOG, "rb") as f:
            f.seek(max(0, os.path.getsize(BOT_LOG) - 6000))
            cola = [l for l in f.read().decode("utf-8", "replace").splitlines()[1:] if "HTTP Request" not in l][-25:]
    except OSError:
        pass
    vivo = bool(lat and time.time() * 1000 - lat.get("ts", 0) < 15000)
    return {"ok": True, "ts": int(time.time() * 1000), "vivo": vivo, "latido": lat, "parado": os.path.exists(BOT_PARAR),
            "resumen": {"ops": len(reales), "liquidadas": len(liq), "ganadas": sum(float(r["pnl"]) > 0 for r in liq),
                        "pnl_total": pnl(liq), "pnl_hoy": pnl([r for r in liq if r["ts_et"].startswith(hoy)]),
                        "ops_hoy": sum(r["ts_et"].startswith(hoy) for r in reales),
                        "invertido": round(sum(float(r.get("costo") or 0) for r in reales), 2),
                        "pendientes": len(reales) - len(liq)},
            "curva": curva[-300:], "operaciones": ops[-60:][::-1], "log": cola}


# kalshi-panel v1: datos del bot de Kalshi para su panel (solo lectura)
KALSHI_DIR = os.path.join(BASE, "kalshi")
KALSHI_PAGINA = os.path.join(KALSHI_DIR, "kalshi.html")
KALSHI_PARAR = os.path.join(KALSHI_DIR, "PARAR")


def kalshi_datos():
    D = os.path.join(KALSHI_DIR, "datos")
    out = {"ok": True, "ts": int(time.time() * 1000), "parado": os.path.exists(KALSHI_PARAR)}
    try:
        with open(os.path.join(D, "kalshi_estado.json")) as f:
            out["estado"] = json.load(f)
    except (OSError, ValueError):
        out["estado"] = None
    try:
        with open(os.path.join(D, "kalshi_operaciones.csv"), newline="") as f:
            out["ops"] = list(csv.DictReader(f))[-60:]
    except OSError:
        out["ops"] = []
    try:
        with open(os.path.join(D, "kalshi_stop.json")) as f:
            out["stop"] = json.load(f)
    except (OSError, ValueError):
        out["stop"] = {}
    try:
        with open(os.path.join(D, "kalshi.log"), encoding="utf-8", errors="replace") as f:
            out["log"] = f.readlines()[-30:]
    except OSError:
        out["log"] = []
    try:
        with _estado_lock:
            b = _estado.get("BTC")
        E = json.loads(b) if b else {}
        V = (E.get("ventanas") or {}).get("15") or {}
        out["pm"] = {"objetivo": V.get("objetivo"), "p_up": V.get("p_up"), "lock": V.get("lock"), "pm": V.get("pm"), "px": E.get("px"), "slug": V.get("slug")}
    except Exception:  # noqa: BLE001
        out["pm"] = None
    return out


class Web(BaseHTTPRequestHandler):
    def _enviar(self, codigo, cuerpo, tipo):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self):  # noqa: N802
        ip = self.client_address[0]
        if PERMITIDOS and "*" not in PERMITIDOS and ip not in PERMITIDOS:
            return self._enviar(403, b"no permitido", "text/plain")
        u = urlparse(self.path)
        ruta = u.path
        if ruta in ("/salud", "/oficina/narrador/salud"):
            return self._enviar(200, b'{"ok":true}', "application/json")
        if ruta in ("/oficina/narrador/bot", "/oficina/narrador/bot/", "/oficina/narrador/bot/index.html"):
            try:
                with open(BOT_PAGINA, "rb") as f:
                    return self._enviar(200, f.read(), "text/html; charset=utf-8")
            except OSError:
                return self._enviar(500, b"falta bot.html", "text/plain")
        if ruta in ("/oficina/narrador/kalshi", "/oficina/narrador/kalshi/", "/oficina/narrador/kalshi/index.html"):   # kalshi-panel v1
            try:
                with open(KALSHI_PAGINA, "rb") as f:
                    return self._enviar(200, f.read(), "text/html; charset=utf-8")
            except OSError:
                return self._enviar(500, b"falta kalshi.html", "text/plain")
        if ruta == "/oficina/narrador/kalshi/api":
            return self._enviar(200, json.dumps(kalshi_datos(), default=str).encode(), "application/json; charset=utf-8")
        if ruta == "/oficina/narrador/bot/api":
            return self._enviar(200, json.dumps(bot_datos(), default=str).encode(), "application/json; charset=utf-8")
        if ruta == "/oficina/narrador/api/estado":
            a = (parse_qs(u.query).get("activo") or [ACTIVOS[0]])[0].upper()
            with _estado_lock:
                b = _estado.get(a) or _estado.get(ACTIVOS[0])
            return self._enviar(200, b or b'{"ok":false,"msg":"arrancando"}', "application/json; charset=utf-8")
        if ruta == "/oficina/narrador/api/velas":   # compresión v1: velas 1h / 4h / día
            q = parse_qs(u.query)
            a = (q.get("activo") or [ACTIVOS[0]])[0].upper()
            tf = TF_PAGINA.get((q.get("tf") or [""])[0])
            if not tf or a not in ACTIVOS:
                return self._enviar(400, b'{"ok":false,"msg":"tf o activo"}', "application/json")
            return self._enviar(200, json.dumps({"ok": True, "activo": a, "tf": tf, "velas": HTF.get((a, tf), [])}).encode(),
                                "application/json; charset=utf-8")
        if ruta in ("/", "/oficina/narrador", "/oficina/narrador/", "/oficina/narrador/index.html"):
            try:
                with open(PAGINA, "rb") as f:
                    return self._enviar(200, f.read(), "text/html; charset=utf-8")
            except OSError:
                return self._enviar(500, b"falta aidesing.html", "text/plain")
        return self._enviar(404, b"no", "text/plain")

    def do_POST(self):  # noqa: N802  — solo parar/reanudar el bot (la oficina ya validó login y PIN)
        ip = self.client_address[0]
        if PERMITIDOS and "*" not in PERMITIDOS and ip not in PERMITIDOS:
            return self._enviar(403, b"no permitido", "text/plain")
        ruta = urlparse(self.path).path
        if ruta in ("/oficina/narrador/kalshi/api/parar", "/oficina/narrador/kalshi/api/reanudar"):   # kalshi-panel v1
            if ruta.endswith("/parar"):
                with open(KALSHI_PARAR, "w") as f:
                    f.write(datetime.now(ET).isoformat(timespec="seconds") + " desde el panel\n")
            else:
                try:
                    os.remove(KALSHI_PARAR)
                except OSError:
                    pass
            log.info("Bot Kalshi %s desde el panel", "PARADO" if ruta.endswith("/parar") else "REANUDADO")
            return self._enviar(200, json.dumps({"ok": True, "parado": ruta.endswith("/parar")}).encode(), "application/json")
        if ruta == "/oficina/narrador/bot/api/parar":
            with open(BOT_PARAR, "w") as f:
                f.write(datetime.now(ET).isoformat(timespec="seconds") + " desde el panel\n")
            log.info("Bot PARADO desde el panel")
            return self._enviar(200, b'{"ok":true,"parado":true}', "application/json")
        if ruta == "/oficina/narrador/bot/api/reanudar":
            try:
                os.remove(BOT_PARAR)
            except OSError:
                pass
            log.info("Bot REANUDADO desde el panel")
            return self._enviar(200, b'{"ok":true,"parado":false}', "application/json")
        return self._enviar(404, b"no", "text/plain")

    def log_message(self, *a):
        pass


def servir():
    srv = ThreadingHTTPServer(("0.0.0.0", PUERTO), Web)
    log.info("Aidesing Market en :%s/oficina/narrador/ · %s · permitidos %s", PUERTO, ",".join(ACTIVOS), ",".join(sorted(PERMITIDOS)))
    srv.serve_forever()


# ---------------- resumen CLI ----------------
def resumen():
    if not os.path.exists(CSV):
        print("Todavía no hay datos."); return
    R = record_csv()
    print(f"{'Activo':7}{'Ventana':8}{'Llamadas':>9}{'Win%':>7}{'Precio prom':>12}{'Ventaja prom':>13}{'PnL/acción':>11}{'Con precio':>11}")
    for a, X in R.items():
        for w in ("5m", "15m"):
            r = X[w]["total"]
            if not r["ventanas"]:
                continue
            wr = r["w"] / r["llamadas"] * 100 if r["llamadas"] else 0
            fm = lambda v, f: f.format(v) if v is not None else "—"
            print(f"{a:7}{w:8}{r['llamadas']:>9}{wr:>6.1f}%{fm(r['precio'], '{:.3f}'):>12}{fm(r['ventaja'], '{:+.3f}'):>13}{fm(r['pnl'], '{:+.2f}'):>11}{r['con_precio']:>11}")
    print("\nPnL/acción: ganancia sumada por acción de $1 (sin comisiones). Se necesitan ~100 llamadas por fila antes de concluir.")
    # ---------- régimen: acierto según tendencia vs lateral al bloquear ----------
    filas = [f for f in csv.DictReader(open(CSV)) if f.get("llamada") and f.get("eficiencia_60") not in ("", None)]
    if not filas:
        print("\nRégimen: todavía no hay llamadas con eficiencia registrada (empieza a contar desde esta versión).")
        return
    def tabla(titulo, campo, cortes, fmt):
        print(f"\n{titulo}")
        print(f"{'Tramo':16}{'Ventana':8}{'Llamadas':>9}{'Acierto':>9}{'PnL/acc':>9}")
        for lo, hi in cortes:
            for w in ("5m", "15m"):
                G = [f for f in filas if f["ventana"] == w and lo <= float(f[campo]) < hi]
                if not G:
                    continue
                ac = sum(f["resultado"] == "W" for f in G) / len(G) * 100
                pn = [float(f["pnl_por_acción"]) for f in G if f.get("pnl_por_acción")]
                print(f"{fmt(lo, hi):16}{w:8}{len(G):>9}{ac:>8.0f}%{(f'{sum(pn):+.2f}' if pn else '—'):>9}")
    tabla("Acierto por EFICIENCIA de los últimos 60 min (0 = lateral, 1 = tendencia limpia)", "eficiencia_60",
          [(0, .15), (.15, .3), (.3, .45), (.45, 9)], lambda a, b: f"{a:.2f}–{b:.2f}" if b < 9 else f"≥ {a:.2f}")
    def grupo(titulo, clave):
        G = [f for f in csv.DictReader(open(CSV)) if f.get("llamada")]
        print(f"\n{titulo}")
        print(f"{'Grupo':34}{'Ventana':8}{'Llamadas':>9}{'Acierto':>9}{'PnL/acc':>9}")
        cubos = {}
        for f in G:
            k = clave(f) if callable(clave) else f[clave]
            if k:
                cubos.setdefault((k, f["ventana"]), []).append(f)
        for (k, w), F in sorted(cubos.items()):
            ac = sum(f["resultado"] == "W" for f in F) / len(F) * 100
            pn = [float(f["pnl_por_acción"]) for f in F if f.get("pnl_por_acción")]
            print(f"{k:34}{w:8}{len(F):>9}{ac:>8.0f}%{(f'{sum(pn):+.2f}' if pn else '—'):>9}")
    def ctx(f):
        if not f.get("t4h_estado"):
            return ""
        return f"{f['t4h_estado']} · {'a favor' if f['a_favor_4h'] == 'si' else 'en contra'}"
    def vol4(f):
        if not f.get("t4h_vol"):
            return ""
        v = float(f["t4h_vol"]); return "vol 4h ≥ x1.3" if v >= 1.3 else ("vol 4h x0.8–1.3" if v >= 0.8 else "vol 4h < x0.8")
    grupo("Acierto por CONTEXTO 4h (estado · llamada a favor o en contra de la tendencia)", ctx)
    grupo("Acierto por LLAMADA a favor/en contra de la tendencia 1h", lambda f: {"si": "a favor 1h", "no": "en contra 1h"}.get(f.get("a_favor_1h"), ""))
    grupo("Acierto por VOLUMEN de las últimas 4 h", vol4)
    tabla("Acierto por RANGO de los últimos 60 min (% del precio)", "rango_60",
          [(0, .5), (.5, 1), (1, 2), (2, 999)], lambda a, b: f"{a}–{b}%" if b < 999 else f"≥ {a}%")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(os.path.join(DATOS, "sombra.log"))])
    logging.getLogger("httpx").setLevel(logging.WARNING)
    m = Motor(Polymarket())
    def _apagar(sig, frm):   # pendientes v1: systemd envía SIGTERM al detener o reiniciar
        try:
            m.guardar_pendientes()
        finally:
            os._exit(0)
    signal.signal(signal.SIGTERM, _apagar)
    threading.Thread(target=servir, daemon=True).start()
    vivo = Vivo(ACTIVOS)
    m.cb = Coinbase(ACTIVOS)   # fuente-cb v1
    threading.Thread(target=m.hilo_pm, daemon=True).start()
    base = {}

    def hilo_velas():   # las velas REST tampoco frenan al motor
        t_h = 0
        while True:
            for a in ACTIVOS:
                try:
                    base[a] = velas(a)
                except Exception as e:
                    log.warning("velas %s: %s", a, e)
            if time.time() - t_h > 60:
                t_h = time.time()
                for a in ACTIVOS:
                    try:
                        HORAS[a] = velas_1h(a)
                    except Exception as e:
                        log.warning("velas 1h %s: %s", a, e)
            time.sleep(VELAS_CADA)
    threading.Thread(target=hilo_velas, daemon=True).start()
    threading.Thread(target=hilo_htf, daemon=True).start()
    log.info("Modo sombra iniciado (sin órdenes, tiempo real): %s", ", ".join(ACTIVOS))
    while True:
        t_vuelta = time.time()
        for a in ACTIVOS:
            try:
                if a not in base:
                    continue
                tr = vivo.trades(a) if vivo.ok() else trades(a)
                m.paso(a, con_vivo(base[a], tr), tr)
            except Exception as e:
                log.warning("error %s: %s", a, e)
        try:
            m.publicar()
        except Exception as e:
            log.warning("error publicando: %s", e)
        dur = time.time() - t_vuelta
        if dur > 3:
            log.warning("vuelta lenta: %.1f s", dur)
        time.sleep(max(0.2, POLL - dur))


if __name__ == "__main__":
    os.makedirs(DATOS, exist_ok=True)
    if len(sys.argv) > 1 and sys.argv[1] == "resumen":
        resumen()
    else:
        main()
