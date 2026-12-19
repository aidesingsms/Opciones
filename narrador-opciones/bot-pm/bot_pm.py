#!/usr/bin/env python3
"""Bot Aidesing Market -> Polymarket US. bot-pm v1 · latido v2 · calibracion v1 · verificar llenado v3 · stop sombra v4 · bot-pm v5 · bot-pm v6 · stop huecos v1 · salida narrador v1 · bot-pm v7 · bot-pm v8 · bot-pm v8.1 · bot-pm v9 · bot-pm v10 · bot-pm v11 · bot-pm v12 · bot-pm v13 · bot-pm v14
v13 (15-dic-2026): cada revisión de una ventana bloqueada queda en datos/revisiones.csv.
v14 (18-dic-2026): el precio sale del bbo (al momento); el libro, que Polymarket actualiza cada ~30 s, solo cuenta si tiene ≤ 10 s.
v12 (15-dic-2026): la regla de pérdida del stop no vende en los últimos 3 min; la del Narrador sí.
v11 (14-dic-2026): perdida_desde en bot.toml reinicia la cuenta de la pérdida del día.
v10 (14-dic-2026): precios con el libro completo sin órdenes de polvo; resultado 'VENDIDA POR STOP'.
v9 (14-dic-2026): DOWN por v1 BUY_SHORT con precio YES (como la app); v2 ASK no abría la posición.
v8 (14-dic-2026): las DOWN entran y salen por la API v2 (ASK/BID sobre el libro YES).
v7 (14-dic-2026): stop real (pérdida ≥ stop_pct o p Narrador < stop_p), precio DOWN en términos YES, BBO por api.
v5 (11-dic-2026): precio mínimo, calibración por precio del mercado, freno automático y registro del llenado.

Toma la llamada BLOQUEADA de Aidesing Market (servicio pm-sombra en este mismo VPS) y, si pasa los filtros,
envía UNA orden límite IOC por ventana. Límites duros: $ por operación, pérdida máxima del día, precio máximo.
Interruptor: si existe /opt/polymarket/PARAR no abre operaciones nuevas.
Arranque (pide la passphrase de las llaves): tmux new -s bot '/opt/polymarket/correr.sh bot/bot_pm.py'
"""
import csv, json, math, os, sys, time, logging, tomllib, urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

BASE = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(BASE)
CFG_F = os.path.join(BASE, "bot.toml")
OPS = os.path.join(RAIZ, "datos", "bot_operaciones.csv")
PARAR = os.path.join(RAIZ, "PARAR")
REVISIONES = os.path.join(RAIZ, "datos", "revisiones.csv")   # v13: cada revisión con su motivo
LATIDO = os.path.join(RAIZ, "datos", "bot_estado.json")   # lo lee el panel (latido v2)
STOP_F = os.path.join(RAIZ, "datos", "stop_sombra.json")  # stop-loss en sombra (v4): no vende, solo anota
LIBRO_MAX_EDAD = 10.0                                       # v14: segundos; un libro más viejo se ignora
POLVO = 1.0                                                 # v10: niveles con menos contratos se ignoran
STOP_NIVELES = (0.20, 0.30, 0.40, 0.50)                    # se anota el primer cruce de cada nivel para comparar después
P_NIVELES = (0.50, 0.40, 0.30)                             # salida narrador v1: p del Narrador por debajo de cada nivel
ET = ZoneInfo("America/New_York")
CAMPOS = ["ts_et", "modo", "activo", "ventana", "slug", "lado", "p_llamada", "precio_lim", "ventaja", "cantidad", "orden_id",
          "estado", "llenado", "precio_prom", "costo", "comision", "settlement", "pnl", "nota"]
log = logging.getLogger("bot")
FINALES = ("ORDER_STATE_FILLED", "ORDER_STATE_CANCELED", "ORDER_STATE_EXPIRED", "ORDER_STATE_REJECTED")


def cfg():
    with open(CFG_F, "rb") as f:
        c = tomllib.load(f)
    c.setdefault("modo", "real")
    c.setdefault("usar_calibracion", True)
    c.setdefault("calib_min_llamadas", 40)
    c.setdefault("calib_z", 1.28)          # cota baja ~90% (conservadora)
    c.setdefault("horas_bloqueadas", [])
    c.setdefault("stop_modo", "sombra")     # sombra: vigila y anota, no vende · off: nada
    c.setdefault("stop_pct", 0.30)          # nivel principal (pérdida sobre lo invertido) que se reporta en el log
    c.setdefault("stop_cada_seg", 2)
    c.setdefault("stop_p", 0.50)            # v7: vende si la p del Narrador del lado baja de esto
    c.setdefault("stop_desliz", 0.03)       # v7: precio límite de la venta = bid - esto (acepta un poco peor)
    c.setdefault("stop_pct_sin_ultimos_seg", 180)   # v12: la regla de pérdida no vende con menos de esto para el cierre
    c.setdefault("stop_seg_cierre", 15)     # v7: no intenta vender con menos de esto para el cierre
    # bot-pm v5
    c.setdefault("precio_min", 0.0)          # no compra por debajo de esto (precio viejo del libro → selección adversa)
    c.setdefault("calib_modo", "narrador")   # "precio": acierto de la sombra por precio de Polymarket · "narrador": por p del Narrador
    c.setdefault("calib_banda", 0.025)       # ± alrededor del precio actual para buscar llamadas parecidas
    c.setdefault("subida_modo", "off")      # subida v1: "sombra" solo anota · "real" bloquea · "off"
    c.setdefault("subida_seg", 120)
    c.setdefault("subida_min", 0.20)
    c.setdefault("compresion_modo", "off")   # compresión v1: franja amarilla del Narrador · "sombra" anota · "real" bloquea
    c.setdefault("compresion_velas", 3)      # velas de 15m en zona para la franja amarilla (1-2 = aviso gris, no cuenta)
    c.setdefault("compresion_max_edad_s", 180)
    c.setdefault("comision_pct", 0.015)      # comisión estimada sobre el costo (se suma al precio para medir la ventaja)
    c.setdefault("freno_n", 20)              # operaciones llenadas antes de evaluar el freno
    c.setdefault("freno_acierto", 0.90)      # se detiene si el acierto de las llenadas baja de esto
    c.setdefault("freno_perdida", 10.0)      # se detiene si la pérdida acumulada llega a esto
    c.setdefault("reintento_seg", 5)        # bot-pm v6: cada cuántos s se vuelve a mirar el libro de una ventana bloqueada
    c.setdefault("max_ordenes_ventana", 3)  # bot-pm v6: IOC sin llenar permitidas por ventana (una sola posición)
    c.setdefault("perdida_desde", "")       # v11: "AAAA-MM-DD HH:MM:SS": la pérdida del día solo cuenta desde aquí
    c.setdefault("freno_desde", "")          # "AAAA-MM-DD HH:MM:SS": desde cuándo se cuentan las operaciones del freno
    return c

def corto(e, n=160):
    """bot-pm v6: texto corto de un error (sin páginas HTML enteras)."""
    s = str(e)
    if "<html" in s.lower() or "<!doctype" in s.lower():
        return "el servidor respondió una página de error (Cloudflare)"
    return " ".join(s.split())[:n]


def num(a):
    if isinstance(a, dict):
        a = a.get("value")
    try:
        return float(a)
    except (TypeError, ValueError):
        return None

def px_api(precio_lado, lado):
    """v7: el precio de las órdenes va en términos del lado YES; para DOWN (NO) se manda 1 - precio."""
    return round(precio_lado if lado == "UP" else 1 - precio_lado, 2)

def px_lado(precio_api, lado):
    """v7: precio que devuelve la API (YES) -> precio del lado de la operación."""
    return precio_api if lado == "UP" else 1 - precio_api

SOMBRA_CSV = os.path.join(RAIZ, "datos", "sombra.csv")
_cal = {"t": 0, "filas": []}

def resultados_sombra():
    """Llamadas de la sombra (BTC) con su resultado real: settlement de Polymarket si existe, si no la vela."""
    if time.time() - _cal["t"] < 60:
        return _cal["filas"]
    out = []
    try:
        with open(SOMBRA_CSV) as f:
            for r in csv.DictReader(f):
                if (r.get("activo") or "BTC") != "BTC" or not r.get("llamada") or r.get("resultado") not in ("W", "L"):
                    continue
                try:
                    p = float(r["p_bloqueo"])
                except (TypeError, ValueError):
                    continue
                s = r.get("settlement_pm")
                gano = ((float(s) >= 0.5) == (r["llamada"] == "UP")) if s not in ("", None) else r["resultado"] == "W"
                out.append((r["ventana"], p, gano, num(r.get("precio_lado"))))   # v5: + precio de Polymarket al bloquear
    except OSError:
        pass
    _cal.update(t=time.time(), filas=out)
    return out

def wilson_bajo(g, n, z):
    if n == 0:
        return None
    ph = g / n
    return (ph + z * z / (2 * n) - z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n))) / (1 + z * z / n)

def p_calibrada(C, ventana, p):
    """Acierto real de llamadas parecidas (misma ventana, p ±2.5 pts; si faltan datos, toda la ventana).
    Devuelve (p_conservadora, n, cómo) o (None, n, motivo) si no hay suficientes datos."""
    F = [x for x in resultados_sombra() if x[0] == ventana]
    cerca = [x for x in F if abs(x[1] - p) <= 0.025]
    for grupo, como in ((cerca, f"p {p*100:.0f}±2.5"), (F, f"todas {ventana}")):
        if len(grupo) >= C["calib_min_llamadas"]:
            g = sum(x[2] for x in grupo)
            return wilson_bajo(g, len(grupo), C["calib_z"]), len(grupo), como
    return None, len(F), "pocos datos"


def p_calibrada_precio(C, ventana, precio):
    """v5: acierto real de la sombra en llamadas de la misma ventana cuyo precio de Polymarket al bloquear estaba a
    ±calib_banda de este precio. Devuelve (p_conservadora, n, cómo) o (None, n, motivo)."""
    F = [x for x in resultados_sombra() if x[0] == ventana and len(x) > 3 and x[3] is not None and abs(x[3] - precio) <= C["calib_banda"]]
    if len(F) < C["calib_min_llamadas"]:
        return None, len(F), "pocos datos en esa banda de precio"
    g = sum(x[2] for x in F)
    return wilson_bajo(g, len(F), C["calib_z"]), len(F), f"precio {precio:.2f}±{C['calib_banda']:.3f}, acierto {g / len(F) * 100:.0f}%"


def resumen_v5(C, filas=None):
    """v5: órdenes reales desde freno_desde: enviadas, llenadas, acierto y PnL de las llenadas con resultado."""
    desde = C.get("freno_desde") or ""
    R = [r for r in (filas if filas is not None else leer_ops()) if r.get("modo") == "real" and r.get("orden_id") and r["ts_et"] >= desde]
    llen = [r for r in R if num(r.get("llenado")) and num(r.get("llenado")) > 0]
    res = [r for r in llen if r.get("pnl") not in ("", None)]
    gan = sum(1 for r in res if float(r["pnl"]) > 0)
    return {"desde": desde, "enviadas": len(R), "llenadas": len(llen), "con_resultado": len(res), "ganadas": gan,
            "acierto": round(gan / len(res), 3) if res else None, "pnl": round(sum(float(r["pnl"]) for r in res), 2)}



# ---------- subida v1 (19-dic, Orlando): no entrar si el lado viene de subir fuerte (persecución) ----------
def registrar_lado(h: list, t: float, pm, cada_s: float = 5, guardar_s: float = 300) -> None:
    """subida v1: una muestra cada `cada_s` s del precio medio UP de Polymarket (campo pm del Narrador)."""
    if not pm or pm.get("bid") is None or pm.get("ask") is None:
        return
    if h and t - h[-1][0] < cada_s:
        return
    h.append((t, (pm["bid"] + pm["ask"]) / 2))
    while h and t - h[0][0] > guardar_s:
        h.pop(0)


def subida_lado(h: list, t: float, lado: str, seg: float, tolerancia: float = 20):
    """Cuánto subió el precio medio del lado en los últimos `seg` s; None si no hay muestra de entonces."""
    viejas = [x for x in h if x[0] <= t - seg]
    if not viejas or (t - seg) - viejas[-1][0] > tolerancia:
        return None
    d = h[-1][1] - viejas[-1][1]
    return round(d if lado == "UP" else -d, 4)


def decidir_subida(C: dict, sube) -> tuple:
    """(bloquear, texto para la nota). Modo sombra: no bloquea, solo anota."""
    if C["subida_modo"] not in ("sombra", "real") or sube is None or sube < C["subida_min"]:
        return False, ""
    if C["subida_modo"] == "real":
        return True, f"subida: el lado subió {sube:+.2f} en {C['subida_seg']:g} s"
    return False, f"subida sombra: el lado subió {sube:+.2f} en {C['subida_seg']:g} s (la habría filtrado)"

# ---------- compresión v1 (19-dic, Orlando): no entrar en la franja amarilla del Narrador ----------
def decidir_compresion(C: dict, comp, ahora_ms_: float) -> tuple:
    """(bloquear, texto para la nota). comp = campo `compresion` del Narrador (velas de 15m muy pequeñas).
    Solo cuenta la franja amarilla (>= compresion_velas velas en zona); el aviso gris de 1-2 velas no.
    Si el dato está viejo no bloquea (el cálculo del Narrador falló), pero lo anota."""
    if C["compresion_modo"] not in ("sombra", "real") or not comp:
        return False, ""
    if comp.get("estado") not in ("zona", "fuerte") or (comp.get("velas") or 0) < C["compresion_velas"]:
        return False, ""
    edad = (ahora_ms_ - (comp.get("ts") or 0)) / 1000
    if edad > C["compresion_max_edad_s"]:
        return False, f"compresión: dato viejo ({edad:.0f} s), no se aplicó"
    txt = f"compresión 15m ({comp['velas']} velas, rango {comp.get('razon', 0) * 100:.0f}% de lo normal)"
    if C["compresion_modo"] == "real":
        return True, txt
    return False, txt + " · sombra: la habría filtrado"


def estado(activo):
    with urllib.request.urlopen(f"http://127.0.0.1:8500/oficina/narrador/api/estado?activo={activo}", timeout=3) as r:
        return json.load(r)

def hoy_et():
    return datetime.now(ET).strftime("%Y-%m-%d")

def leer_ops():
    if not os.path.exists(OPS):
        return []
    with open(OPS) as f:
        return list(csv.DictReader(f))

def guardar_ops(filas):
    tmp = OPS + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, CAMPOS)
        w.writeheader()
        for r in filas:
            w.writerow({k: r.get(k, "") for k in CAMPOS})
    os.replace(tmp, OPS)


def registrar_revision(slug, lado, restan, motivo):
    """v13: una línea por revisión. Si falla la escritura, se avisa en el log y el bot sigue."""
    try:
        nuevo = not os.path.exists(REVISIONES)
        with open(REVISIONES, "a", newline="") as f:
            w = csv.writer(f)
            if nuevo:
                w.writerow(["ts_et", "slug", "lado", "seg_restantes", "motivo"])
            w.writerow([datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S"), slug, lado, round(restan), motivo])
    except OSError as e:
        log.warning("no pude registrar la revisión: %s", e)


def fin_ventana(slug, ventana):
    """slug ...-2026-12-06-1455z + '5m' -> epoch del cierre (la hora del slug es el inicio, en UTC)."""
    try:
        partes = slug.split("-")
        d, hm = "-".join(partes[-4:-1]), partes[-1].rstrip("zZ")
        ini = datetime.strptime(f"{d} {hm}", "%Y-%m-%d %H%M").replace(tzinfo=timezone.utc)
        return ini.timestamp() + int(ventana.rstrip("m")) * 60
    except Exception:
        return None



def edad_libro(md, ahora=None):
    """v14: segundos desde la última actualización del libro (marketData.transactTime); None si no la trae."""
    t = (md or {}).get("transactTime")
    if not t:
        return None
    try:
        ts = datetime.fromisoformat(t.rstrip("Z")[:26] + "+00:00").timestamp()
    except ValueError:
        return None
    return (time.time() if ahora is None else ahora) - ts


def combinar_precios(bbo_bid, bbo_ask, libro_bid, libro_ask, edad_libro):
    """v14: (bid, ask). Sin bbo, el libro. Con bbo: el libro solo si es reciente, y de forma prudente
    (para comprar el precio más alto de los dos, para vender el más bajo)."""
    if bbo_bid is None and bbo_ask is None:
        return libro_bid, libro_ask
    if edad_libro is None or edad_libro > LIBRO_MAX_EDAD:
        return bbo_bid, bbo_ask
    bids = [x for x in (bbo_bid, libro_bid) if x is not None]
    asks = [x for x in (bbo_ask, libro_ask) if x is not None]
    return (min(bids) if bids else None), (max(asks) if asks else None)

class Bot:
    def __init__(self):
        from polymarket_us import PolymarketUS
        kid, sec = os.environ.get("POLYMARKET_KEY_ID"), os.environ.get("POLYMARKET_SECRET_KEY")
        if not kid or not sec:
            sys.exit("Faltan las llaves: arranca con /opt/polymarket/correr.sh bot/bot_pm.py")
        self.c = PolymarketUS(key_id=kid, secret_key=sec, timeout=8.0, max_retries=0)
        self.hechas = {(r["slug"]) for r in leer_ops()}       # una operación por ventana, aun tras reiniciar
        self.sube = {}                                        # subida v1: slug -> precio medio UP
        self.comp = {}                                        # compresión v1: activo -> campo compresion del Narrador
        self.seg = {}                                         # bot-pm v6: ventanas bloqueadas en seguimiento
        self.ult_aviso = 0
        self.saldo, self.saldo_ts, self.ultimo = None, 0, ""
        self.inicio = time.time()
        self.t_stop = 0

    def bbo(self, slug):
        """v7: BBO por api.polymarket.us (autenticado); si falla, por el gateway público (que da 429 seguido)."""
        try:
            return self.c.markets._client.get(f"/v1/markets/{slug}/bbo", authenticated=True).get("marketData", {})
        except Exception:
            return self.c.markets.bbo(slug).get("marketData", {})

    def crear_v2(self, slug, side, precio_yes, qty):
        """v8: orden límite IOC por la API v2. side BID compra YES, ASK vende YES (sin posición = queda en NO/DOWN)."""
        body = {"marketSlug": slug, "side": side, "price": {"value": f"{precio_yes:.2f}", "currency": "USD"},
                "quantity": str(int(qty)), "time_in_force": "TIME_IN_FORCE_IMMEDIATE_OR_CANCEL"}
        return self.c.markets._client.post("/v2/orders", body=body, authenticated=True) or {}

    def leer_orden(self, oid, v2=False):
        """v8: lee la orden por v2 (GET /v2/order/{id}, también ve las de v1) o por v1."""
        if v2:
            return (self.c.markets._client.get(f"/v2/order/{oid}", authenticated=True) or {}).get("order") or {}
        return (self.c.orders.retrieve(oid) or {}).get("order") or {}

    def precios(self, slug, necesito):
        """v14: (bid, ask) para `necesito` contratos. El precio sale del bbo (al momento). El libro sin polvo (v10) solo se
        combina si tiene ≤ LIBRO_MAX_EDAD s: para comprar el más alto, para vender el más bajo. Si el bbo falla, el libro."""
        try:
            m = self.bbo(slug)
            bb, ba = num(m.get("bestBid")), num(m.get("bestAsk"))
        except Exception:
            bb = ba = None
        try:
            d = (self.c.markets._client.get(f"/v1/markets/{slug}/book", authenticated=True) or {}).get("marketData") or {}
        except Exception:
            d = {}

        def nivel(filas):
            junto = 0.0
            for f in filas or []:
                px, q = num(f.get("px")), num(f.get("qty")) or 0
                if px is None or q < POLVO:
                    continue
                junto += q
                if junto >= necesito:
                    return px
            return None
        return combinar_precios(bb, ba, nivel(d.get("bids")), nivel(d.get("offers")), edad_libro(d))

    # ---------- stop-loss en sombra (v4) ----------
    @staticmethod
    def leer_stop():
        try:
            with open(STOP_F) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    @staticmethod
    def guardar_stop(S):
        tmp = STOP_F + ".tmp"
        with open(tmp, "w") as f:
            json.dump(S, f)
        os.replace(tmp, STOP_F)

    def vigilar_stop(self, C):
        """Mientras una operación llenada está abierta, lee cuánto valdría venderla ya (bid del lado) y anota
        el mínimo y el primer momento en que la pérdida llega a 20/30/40/50 %. No envía ninguna orden."""
        if C["stop_modo"] not in ("sombra", "real") or time.time() - self.t_stop < C["stop_cada_seg"]:
            return
        self.t_stop = time.time()
        abiertas = [r for r in leer_ops() if r["modo"] == "real" and r["pnl"] in ("", None)
                    and float(r.get("llenado") or 0) > 0 and float(r.get("costo") or 0) > 0]
        if not abiertas:
            return
        S, cambio = self.leer_stop(), False
        for r in abiertas:
            slug = r["slug"]
            q, costo = float(r["llenado"]), float(r["costo"])
            st = S.setdefault(slug, {"ts_et": r["ts_et"], "ventana": r["ventana"], "lado": r["lado"], "qty": q, "costo": costo,
                                     "px_entrada": float(r.get("precio_prom") or 0), "min_px": None, "min_ts": "", "cruces": {}, "final": None})
            if st.get("final") or (st.get("venta") or {}).get("cerrada"):
                continue
            fin_v = fin_ventana(slug, r["ventana"])
            if fin_v is not None and time.time() > fin_v - 3:
                continue                                   # ventana cerrada: ya no se podría vender
            ahora = datetime.now(ET).strftime("%H:%M:%S")
            p = self.p_narrador(r, st, ahora)                   # salida narrador v1
            try:
                bid, ask = self.precios(slug, q)               # v10: libro sin polvo, para toda la posición
            except Exception as e:
                self.anotar_hueco(st, "error_api", ahora, e)   # stop huecos v1
                cambio = True
                continue
            px = bid if r["lado"] == "UP" else (None if ask is None else round(1 - ask, 4))   # lo que pagarían al vender ya
            if px is None:
                self.anotar_hueco(st, "sin_bid", ahora)        # nadie compra: un stop real no habría llenado
                cambio = True
                continue
            st["ult_px"], st["ult_ts"] = px, ahora
            if st["min_px"] is None or px < st["min_px"]:
                st["min_px"], st["min_ts"] = px, ahora
            valor = q * px
            perdida = 1 - valor / costo
            for n in STOP_NIVELES:
                k = f"{int(n*100)}"
                if k not in st["cruces"] and perdida >= n:
                    st["cruces"][k] = {"ts": ahora, "px": px, "pnl_salida": round(valor - costo, 4)}
                    if abs(n - C["stop_pct"]) < 1e-9:
                        log.info("STOP SOMBRA %s %s: habría vendido a %.2f · valor %.2f de %.2f (%.0f%%) · no se vendió",
                                 slug, r["lado"], px, valor, costo, -perdida * 100)
            for n in (P_NIVELES if p is not None else ()):    # salida narrador v1
                k = f"p{int(n*100)}"
                if k not in st["cruces"] and p < n:
                    st["cruces"][k] = {"ts": ahora, "px": px, "p": p, "pnl_salida": round(valor - costo, 4)}
                    log.info("SALIDA NARRADOR SOMBRA %s %s: p %.2f < %.1f · habría vendido a %.2f (%+.2f) · no se vendió",
                             slug, r["lado"], p, n, px, valor - costo)
            if C["stop_modo"] == "real":                     # v7: stop real
                quedan = (fin_v - time.time()) if fin_v is not None else 0     # v12
                motivo = (f"pérdida {perdida*100:.0f}% ≥ {C['stop_pct']*100:.0f}%"
                          if perdida >= C["stop_pct"] and quedan > C["stop_pct_sin_ultimos_seg"] else
                          f"Narrador p {p:.2f} < {C['stop_p']:.2f}" if p is not None and p < C["stop_p"] else None)
                if motivo and fin_v is not None and fin_v - time.time() > C["stop_seg_cierre"]:
                    self.vender(C, r, st, slug, q, bid, ask, motivo)
            cambio = True
        if cambio:
            self.guardar_stop(S)

    def vender(self, C, r, st, slug, q, bid, ask, motivo):
        """v7: vende con IOC límite lo que quede de la posición. UP: SELL_LONG a bid - desliz. DOWN: SELL_SHORT
        (recompra YES) a ask + desliz. Reintenta en la siguiente vuelta si no llenó todo."""
        V = st.setdefault("venta", {"motivo": motivo, "ts": datetime.now(ET).strftime("%H:%M:%S"), "intentos": 0,
                                    "vendidas": 0.0, "ingreso": 0.0, "comision": 0.0, "ordenes": [], "cerrada": False})
        resto = int(round(q - V["vendidas"]))
        if resto < 1:
            V["cerrada"] = True
            return
        if r["lado"] == "UP":
            if bid is None:
                return
            intent, precio_api = "ORDER_INTENT_SELL_LONG", max(0.01, round(bid - C["stop_desliz"], 2))
        else:
            if ask is None:
                return
            intent, precio_api = "ORDER_INTENT_SELL_SHORT", min(0.99, round(ask + C["stop_desliz"], 2))
        req = {"marketSlug": slug, "intent": intent, "type": "ORDER_TYPE_LIMIT",
               "price": {"value": f"{precio_api:.2f}", "currency": "USD"}, "quantity": resto,
               "tif": "TIME_IN_FORCE_IMMEDIATE_OR_CANCEL", "manualOrderIndicator": "MANUAL_ORDER_INDICATOR_AUTOMATIC"}
        V["intentos"] += 1
        v2 = False                                      # v9: DOWN se cierra por v1 SELL_SHORT (precio YES)
        try:
            oid = (self.crear_v2(slug, "BID", precio_api, resto) if v2 else self.c.orders.create(req) or {}).get("id", "")
        except Exception as e:
            V["error"] = corto(e, 120)
            log.warning("STOP REAL %s %s: la venta falló (%s) · %s", slug, r["lado"], motivo, corto(e))
            return
        V["ordenes"].append(oid)
        o = self.verificar(oid, (0.3, 0.7, 1.0), v2=v2) if oid else None
        if not o:
            V["sin_confirmar"] = oid                  # liquidar() lo revisa; no se manda otra hasta confirmarla
            V["cerrada"] = True
            log.warning("STOP REAL %s %s: orden %s enviada sin confirmar · revisar a mano", slug, r["lado"], oid)
            return
        n = o["llenado"]
        if n > 0:
            px = px_lado(o["costo_bruto"] / n, r["lado"])
            V["vendidas"] += n
            V["ingreso"] = round(V["ingreso"] + n * px, 4)
            V["comision"] = round(V["comision"] + o["comision"], 4)
        if V["vendidas"] >= q - 1e-9:
            V["cerrada"] = True
        log.info("STOP REAL %s %s: %s · vendió %s de %s a %s (límite %.2f en YES) · ingreso %.2f de costo %.2f",
                 slug, r["lado"], motivo, n, resto, round(px_lado(o["costo_bruto"] / n, r["lado"]), 3) if n else "—",
                 precio_api, V["ingreso"] - V["comision"], float(r["costo"]))
        self.ultimo = f'{datetime.now(ET).strftime("%H:%M")} STOP {r["lado"]} · {motivo} · vendió {V["vendidas"]:.0f}/{q:.0f}'

    def p_narrador(self, r, st, ahora):
        """salida narrador v1: p del lado de la operación según el Narrador; None si falla, está viejo o es otra ventana."""
        try:
            d = estado(r.get("activo") or "BTC")
        except Exception as e:
            self.anotar_hueco(st, "error_narrador", ahora, e)
            return None
        V = (d.get("ventanas") or {}).get(r["ventana"].rstrip("m")) or {}
        pu = num(V.get("p_up"))
        if V.get("slug") != r["slug"] or pu is None or time.time() * 1000 - d.get("ts", 0) > 10000:
            self.anotar_hueco(st, "sin_p", ahora)
            return None
        p = round(pu if r["lado"] == "UP" else 1 - pu, 4)
        if st.get("p_min") is None or p < st["p_min"]:
            st["p_min"], st["p_min_ts"] = p, ahora
        return p

    @staticmethod
    def anotar_hueco(st, tipo, ahora, err=None):
        """stop huecos v1: cuenta las lecturas sin bid o con error de la API (antes se saltaban en silencio)."""
        h = st.setdefault("huecos", {}).setdefault(tipo, {"n": 0, "desde": ahora})
        h["n"] += 1
        h["hasta"] = ahora
        if err is not None:
            h["msg"] = str(err).split("\n")[0][:80]

    def cerrar_stop(self, slug, pnl, gano):
        S = self.leer_stop()
        if slug in S and not S[slug].get("final"):
            S[slug]["final"] = {"pnl_real": pnl, "gano": gano}
            self.guardar_stop(S)

    def latido(self, C):
        if time.time() - self.saldo_ts > 60:
            try:
                bs = (self.c.account.balances() or {}).get("balances") or []
                b = next((x for x in bs if x.get("currency") == "USD"), bs[0] if bs else {})
                self.saldo = {"cash": b.get("currentBalance"), "poder": b.get("buyingPower"), "retirable": b.get("availableToWithdraw")}
            except Exception as e:
                self.saldo = self.saldo or {"error": str(e)[:120]}
            self.saldo_ts = time.time()
        real, abierto = self.pnl_dia(C)
        d = {"ts": int(time.time() * 1000), "inicio": int(self.inicio * 1000), "modo": C["modo"], "parado": os.path.exists(PARAR),
             "cfg": {k: C[k] for k in ("activos", "ventanas", "usd_por_op", "perdida_max_dia", "precio_max", "ventaja_min", "seg_min_restantes",
                                       "usar_calibracion", "calib_min_llamadas", "horas_bloqueadas")},
             "calibracion": {f"{w}m": (lambda F: {"n": len(F), "acierto": round(sum(x[2] for x in F) / len(F), 4) if F else None,
                                                 "conservadora": round(wilson_bajo(sum(x[2] for x in F), len(F), C["calib_z"]) or 0, 4) if F else None})(
                                 [x for x in resultados_sombra() if x[0] == f"{w}m"]) for w in (5, 15)},
             "pnl_hoy": round(real, 2), "en_juego": round(abierto, 2), "limite_alcanzado": real - abierto <= -abs(C["perdida_max_dia"]),
             "saldo": self.saldo, "saldo_ts": int(self.saldo_ts * 1000), "ultimo": self.ultimo, "v5": resumen_v5(C)}
        tmp = LATIDO + ".tmp"
        with open(tmp, "w") as f:
            json.dump(d, f)
        os.replace(tmp, LATIDO)

    # ---------- riesgo ----------
    def pnl_dia(self, C=None):
        """Pérdida realizada de hoy + lo que se puede perder en lo que sigue abierto (conservador)."""
        real = abierto = 0.0
        for r in leer_ops():
            if not r["ts_et"].startswith(hoy_et()) or r["modo"] != "real" or r["ts_et"] < (C or {}).get("perdida_desde", ""):
                continue
            if r["pnl"] not in ("", None):
                real += float(r["pnl"])
            elif r["costo"]:
                abierto += float(r["costo"])
        return real, abierto

    def puede(self, C):
        if os.path.exists(PARAR):
            return "interruptor PARAR activo"
        f = self.freno(C)   # v5
        if f:
            return f
        real, abierto = self.pnl_dia(C)
        if real - abierto <= -abs(C["perdida_max_dia"]):
            return f"límite del día: realizado {real:+.2f}, en juego {abierto:.2f}"
        return None

    def freno(self, C):
        """v5: si las operaciones llenadas desde freno_desde no aguantan, crea PARAR (como el botón del panel) y se detiene."""
        v = resumen_v5(C)
        motivo = None
        if v["con_resultado"] >= C["freno_n"] and (v["acierto"] or 0) < C["freno_acierto"]:
            motivo = f"freno v5: acierto {v['acierto'] * 100:.0f}% en {v['con_resultado']} llenadas (< {C['freno_acierto'] * 100:.0f}%)"
        elif v["pnl"] <= -abs(C["freno_perdida"]):
            motivo = f"freno v5: pérdida acumulada {v['pnl']:+.2f} (límite -{abs(C['freno_perdida']):.2f})"
        if motivo:
            try:
                with open(PARAR, "w") as fh:
                    fh.write(datetime.now(ET).isoformat(timespec="seconds") + " " + motivo + "\n")
                log.warning("%s · se creó PARAR: revisar antes de volver a encender", motivo)
            except OSError as e:
                log.warning("freno v5: no pude crear PARAR: %s", e)
        return motivo

    # ---------- entrada ----------
    def revisar(self, C):
        for a in C["activos"]:
            try:
                d = estado(a)
            except Exception as e:
                if time.time() - self.ult_aviso > 60:
                    log.warning("Sin estado de Aidesing Market (%s): %s", a, e); self.ult_aviso = time.time()
                continue
            if time.time() * 1000 - d.get("ts", 0) > 10000:
                continue                                  # estado viejo: no operar a ciegas
            for w in C["ventanas"]:
                V = (d.get("ventanas") or {}).get(str(w))
                if V and V.get("slug"):   # subida v1
                    registrar_lado(self.sube.setdefault(V["slug"], []), time.time(), V.get("pm"))
                    while len(self.sube) > 6:
                        self.sube.pop(next(iter(self.sube)))
                if not V or not V.get("lock") or not V.get("slug") or V["slug"] in self.hechas:
                    continue
                self.comp[a] = d.get("compresion")   # compresión v1
                self.entrar(C, a, w, V)
        self.vencidas()   # bot-pm v6

    # ---------- entrada (bot-pm v6: reintentos durante la ventana) ----------
    def _fila(self, C, a, w, V):
        L = V["lock"]
        return {"ts_et": datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S"), "modo": C["modo"], "activo": a, "ventana": f"{w}m",
                "slug": V["slug"], "lado": L["lado"], "p_llamada": round(L["p"], 4)}

    def anotar(self, fila, nota, **x):
        fila.update(x, nota=nota)
        filas = leer_ops(); filas.append(fila); guardar_ops(filas)
        op = "OPERACIÓN" if fila.get("orden_id") else "SIN OPERAR"
        log.info("%s %s %s %s · %s", op, fila["activo"], fila["ventana"], fila["lado"], nota)
        self.ultimo = f'{fila["ts_et"][11:16]} {op} {fila["activo"]} {fila["ventana"]} {fila["lado"]} · {nota}'

    def terminar(self, slug, fila, nota, **x):
        """La ventana ya no se revisa más; queda una fila con el motivo (y la última razón si hubo varias revisiones)."""
        self.hechas.add(slug)
        S = self.seg.pop(slug, None)
        if S and S["n"] > 1 and not x.get("orden_id") and not S["ordenes"] and S["nota"]:
            nota = f"{nota} · {S['n']} revisiones, última: {S['nota']}"
        self.anotar(fila, nota, **x)

    def vencidas(self):
        """Ventanas que cerraron mientras se seguían revisando (por ejemplo, si faltó el estado del Narrador)."""
        ahora = time.time() * 1000
        for slug, S in list(self.seg.items()):
            if ahora > S["fin"]:
                self.terminar(slug, S["fila"], "la ventana cerró sin entrar")

    def entrar(self, C, a, w, V):
        """Revisa la ventana bloqueada cada reintento_seg hasta seg_min_restantes antes del cierre y opera la primera vez
        que precio y ventaja lo permiten."""
        L, slug = V["lock"], V["slug"]
        S = self.seg.get(slug)
        if S is None:
            S = self.seg[slug] = {"t": 0, "n": 0, "nota": "", "ordenes": 0, "fin": V["fin"], "fila": self._fila(C, a, w, V)}
        if time.time() - S["t"] < C["reintento_seg"]:
            return
        S["t"] = time.time()
        S["n"] += 1
        hora = datetime.now(ET).hour
        if hora in C["horas_bloqueadas"]:
            return self.terminar(slug, S["fila"], f"hora bloqueada ({hora:02d}:00 ET)")
        restan = (V["fin"] - time.time() * 1000) / 1000
        if restan < C["seg_min_restantes"]:
            return self.terminar(slug, S["fila"], f"faltaban {restan:.0f} s (< {C['seg_min_restantes']})")
        motivo = self.puede(C)
        if motivo:
            return self.terminar(slug, S["fila"], motivo)
        bloquear_c, S["comp"] = decidir_compresion(C, self.comp.get(a), time.time() * 1000)   # compresión v1
        if bloquear_c:
            return self.terminar(slug, S["fila"], S["comp"])
        nota = self.intentar(C, w, L, slug, S)
        if nota:
            S["nota"] = nota
        registrar_revision(slug, L["lado"], restan, nota or "orden enviada")   # v13

    def calibrar(self, C, w, L, base):
        """(p_usada, texto) o (None, motivo)"""
        if C["usar_calibracion"] and C["calib_modo"] == "precio":
            pc, n, como = p_calibrada_precio(C, f"{w}m", base)
            if pc is None:
                return None, f"calibración por precio sin datos suficientes ({n} llamadas {w}m cerca de {base:.2f}, mínimo {C['calib_min_llamadas']})"
            return pc, f"calibrada por precio {pc*100:.1f}% (n={n}, {como})"
        if C["usar_calibracion"]:
            pc, n, como = p_calibrada(C, f"{w}m", L["p"])
            if pc is None:
                return None, f"calibración sin datos suficientes ({n} llamadas {w}m, mínimo {C['calib_min_llamadas']})"
            return pc, f"calibrada {pc*100:.1f}% (n={n}, {como})"
        return L["p"], "Narrador"

    def intentar(self, C, w, L, slug, S):
        """Una revisión del libro. Devuelve el motivo para no operar todavía, o None si ya envió una orden."""
        try:
            bid, ask = self.precios(slug, max(1, int(C["usd_por_op"] / max(C["precio_min"], 0.5))))   # v10
        except Exception as e:
            return f"bbo falló: {corto(e)}"
        if L["lado"] == "UP":
            intent, base = "ORDER_INTENT_BUY_LONG", ask
        else:
            intent, base = "ORDER_INTENT_BUY_SHORT", (None if bid is None else round(1 - bid, 4))
        if base is None:
            return "sin precio en el libro"
        if base < C["precio_min"]:
            return f"precio {base:.2f} < mínimo {C['precio_min']:.2f} (el mercado no confirma)"
        if base > C["precio_max"]:
            return f"precio {base:.2f} > máximo {C['precio_max']:.2f}"
        p_usada, cal_txt = self.calibrar(C, w, L, base)
        if p_usada is None:
            return cal_txt
        tope = math.floor((p_usada - C["ventaja_min"]) / (1 + C["comision_pct"]) * 100 + 1e-9) / 100
        precio = round(min(base + C["deslizamiento"], C["precio_max"], tope), 2)
        if precio < round(base, 2):
            v_ask = p_usada - base * (1 + C["comision_pct"])
            return f"ventaja {v_ask*100:+.1f} pts < mínimo {C['ventaja_min']*100:.1f} · prob. {cal_txt} vs precio {base:.2f}"
        bloquear_s, sb = decidir_subida(C, subida_lado(self.sube.get(slug, []), time.time(), L["lado"], C["subida_seg"]))   # subida v1
        if bloquear_s:
            return sb
        ventaja = p_usada - precio * (1 + C["comision_pct"])
        qty = int(math.floor(C["usd_por_op"] / precio))
        if qty < 1:
            return "cantidad 0"
        precio_api = px_api(precio, L["lado"])        # v7: DOWN se manda en términos YES (1 - precio del NO)
        req = {"marketSlug": slug, "intent": intent, "type": "ORDER_TYPE_LIMIT",
               "price": {"value": f"{precio_api:.2f}", "currency": "USD"}, "quantity": qty,
               "tif": "TIME_IN_FORCE_IMMEDIATE_OR_CANCEL", "manualOrderIndicator": "MANUAL_ORDER_INDICATOR_AUTOMATIC"}
        v2 = False                                      # v9: DOWN por v1 BUY_SHORT con precio YES, como la app
        if not v2:
            try:
                pv = self.c.orders.preview({"request": req}).get("order", {})
            except Exception as e:
                return f"preview rechazado: {corto(e)}"
            pv_px = num(pv.get("price"))
            if pv_px is not None and abs(pv_px - precio_api) > 0.011:
                return f"preview cambió el precio ({pv_px} vs {precio_api})"
        fila = dict(S["fila"], ts_et=datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S"), precio_lim=precio,
                    ventaja=round(ventaja, 4), cantidad=qty)
        if C["modo"] != "real":
            self.terminar(slug, fila, f"modo preview: orden armada, no enviada · prob. {cal_txt}", costo=round(qty * precio, 2))
            return None
        try:
            r = self.crear_v2(slug, "ASK", precio_api, qty) if v2 else self.c.orders.create(req)
        except Exception as e:   # no se reintenta: la orden pudo haber llegado
            self.terminar(slug, fila, f"orden rechazada: {corto(e)}")
            return None
        S["ordenes"] += 1
        oid = r.get("id", "")
        ex = r.get("executions") or []
        tipos = ("EXECUTION_TYPE_FILL", "EXECUTION_TYPE_PARTIAL_FILL")
        llen = sum(float(x.get("lastShares") or 0) for x in ex if x.get("type") in tipos)
        costo = sum(float(x.get("lastShares") or 0) * px_lado(num(x.get("lastPx")) or 0, L["lado"]) for x in ex if x.get("type") in tipos)
        com = sum(num(x.get("commissionNotionalCollected")) or 0 for x in ex)
        est = (ex[-1].get("order") or {}).get("state", "") if ex else ""
        o = self.verificar(oid, v2=v2) if oid else None
        if o:
            llen, com, est = o["llenado"], o["comision"], o["estado"]
            costo = llen * px_lado(o["costo_bruto"] / llen, L["lado"]) if llen else 0.0
        elif oid:
            est = est or "SIN_VERIFICAR"
        texto = ("llenada" if llen else ("IOC sin llenar" if o else "enviada, sin confirmar")) + f" · prob. {cal_txt} vs {precio:.2f}"
        if sb:
            texto += f" · {sb}"   # subida v1
        if S.get("comp"):
            texto += f" · {S['comp']}"   # compresión v1
        if L["lado"] != "UP":
            texto += f" · BUY_SHORT YES {precio_api:.2f}"
            if not llen:                                   # bot-pm v8.1: por qué no llenó la DOWN
                ev = [{k: x.get(k) for k in ("type", "text", "lastShares", "orderRejectReason")} | {"estado": (x.get("order") or {}).get("state"),
                       "px": ((x.get("order") or {}).get("price") or {}).get("value"), "lado": (x.get("order") or {}).get("side"),
                       "leaves": (x.get("order") or {}).get("leavesQuantity")} for x in ex]
                log.info("DIAG DOWN %s: pending=%s eventos=%s", oid, r.get("pending"), json.dumps(ev, ensure_ascii=False)[:600])
        datos = dict(orden_id=oid, estado=est, llenado=llen, precio_prom=round(costo / llen, 4) if llen else "",
                     costo=round(costo + com, 4) if llen else "", comision=round(com, 4))
        if llen or not o or S["ordenes"] >= C["max_ordenes_ventana"]:
            self.terminar(slug, fila, texto, **datos)      # llenada, sin confirmar o sin más intentos
        else:
            self.anotar(fila, texto, **datos)               # IOC sin llenar: queda la fila y se sigue revisando
        return None

    def verificar(self, oid, intentos=(0.5, 1.0, 2.0, 3.0), v2=False):
        """Lee la orden en Polymarket hasta verla en estado final. Devuelve llenado, costo, comisión y estado, o None."""
        o = None
        for espera in intentos:
            time.sleep(espera)
            try:
                o = self.leer_orden(oid, v2)
            except Exception as e:
                log.warning("no pude leer la orden %s: %s", oid, corto(e))
                continue
            if o.get("state") in FINALES:
                break
        if not o or o.get("state") not in FINALES:
            return None
        q = float(o.get("cumQuantity") or 0)
        px = num(o.get("avgPx")) or 0
        return {"llenado": q, "costo_bruto": q * px, "comision": num(o.get("commissionNotionalTotalCollected")) or 0, "estado": o["state"]}

    def reconciliar(self, filas):
        """Órdenes enviadas cuyo llenado no quedó confirmado: se corrigen con lo que diga Polymarket."""
        cambio = False
        for r in filas:
            if r["modo"] != "real" or not r.get("orden_id") or r.get("estado") in FINALES:
                continue
            try:
                oo = self.leer_orden(r["orden_id"], r["lado"] != "UP")   # v8
            except Exception as e:
                if any(t in str(e).lower() for t in ("404", "not found")):
                    r["estado"] = "NO_ENCONTRADA"; cambio = True
                continue
            if oo.get("state") not in FINALES:
                continue
            q0 = float(oo.get("cumQuantity") or 0)
            o = {"llenado": q0, "costo_bruto": q0 * px_lado(num(oo.get("avgPx")) or 0, r["lado"]) if q0 else 0.0,
                 "comision": num(oo.get("commissionNotionalTotalCollected")) or 0, "estado": oo["state"]}
            q = o["llenado"]
            r["estado"], r["llenado"] = o["estado"], q
            if q > 0:
                r["precio_prom"] = round(o["costo_bruto"] / q, 4)
                r["costo"] = round(o["costo_bruto"] + o["comision"], 4)
                r["comision"] = round(o["comision"], 4)
                r["nota"] = (r.get("nota") or "").replace("IOC sin llenar", "llenada (corregida)").replace("enviada, sin confirmar", "llenada (corregida)")
                log.info("CORREGIDA %s %s: %s contratos a %.2f · costo %.2f", r["ts_et"], r["slug"], q, r["precio_prom"], r["costo"])
            cambio = True
        return cambio

    # ---------- resultado ----------
    def liquidar(self):
        filas = leer_ops()
        cambio = self.reconciliar(filas)
        for r in filas:
            if r["modo"] != "real" or r["pnl"] not in ("", None) or not r.get("llenado") or float(r["llenado"] or 0) <= 0:
                continue
            try:
                s = num(self.c.markets.settlement(r["slug"]).get("settlement"))
            except Exception:
                continue
            if s is None:
                continue
            gano = (s >= 0.5) == (r["lado"] == "UP")
            q, costo = float(r["llenado"]), float(r["costo"] or 0)
            V = (self.leer_stop().get(r["slug"]) or {}).get("venta") or {}    # v7: lo vendido por el stop
            vend = float(V.get("vendidas") or 0)
            neto_venta = float(V.get("ingreso") or 0) - float(V.get("comision") or 0)
            r["settlement"], r["pnl"] = s, round(neto_venta + ((q - vend) if gano else 0) - costo, 4)
            if vend:
                r["nota"] = (r.get("nota") or "") + f" · STOP vendió {vend:.0f} por {neto_venta:.2f} ({V.get('motivo')})"
            cambio = True
            self.cerrar_stop(r["slug"], r["pnl"], gano)
            txt = ("VENDIDA POR STOP (el mercado cerró " + ("a favor" if gano else "en contra") + ")") if vend else ("GANADA" if gano else "PERDIDA")
            log.info("RESULTADO %s %s: %s · PnL %+.2f", r["slug"], r["lado"], txt, r["pnl"])   # v10
        if cambio:
            guardar_ops(filas)


def resumen():
    filas = [r for r in leer_ops() if r["modo"] == "real" and r.get("orden_id")]
    pn = [float(r["pnl"]) for r in filas if r["pnl"] not in ("", None)]
    print(f"Órdenes reales: {len(filas)} · liquidadas: {len(pn)} · ganadas: {sum(p > 0 for p in pn)} · PnL total: {sum(pn):+.2f} USD")
    for r in filas[-10:]:
        print(f"  {r['ts_et']}  {r['ventana']} {r['lado']:<4} x{r['llenado'] or 0:<4} a {r['precio_prom'] or '—':<6} costo {r['costo'] or '—':<6} PnL {r['pnl'] or 'pendiente'}  {r['nota']}")


def resumen_stop():
    S = Bot.leer_stop()
    fin = [v for v in S.values() if v.get("final")]
    abiertas = len(S) - len(fin)
    print(f"Stop-loss en sombra · operaciones cerradas: {len(fin)} · abiertas vigiladas: {abiertas}")
    if not fin:
        return
    real = sum(v["final"]["pnl_real"] for v in fin)
    print(f"  Sin stop (real):  PnL {real:+.2f} · ganadas {sum(v['final']['gano'] for v in fin)}/{len(fin)}")
    for n in STOP_NIVELES:
        k = f"{int(n*100)}"
        con = sum(v["cruces"][k]["pnl_salida"] if k in v["cruces"] else v["final"]["pnl_real"] for v in fin)
        disp = [v for v in fin if k in v["cruces"]]
        salvadas = sum(1 for v in disp if not v["final"]["gano"])
        cortadas = sum(1 for v in disp if v["final"]["gano"])
        print(f"  Stop {k}%:  PnL {con:+.2f} ({con - real:+.2f} vs sin stop) · disparó {len(disp)} · "
              f"en perdedoras {salvadas} · cortó ganadoras {cortadas}")
    for n in P_NIVELES:                                       # salida narrador v1
        k = f"p{int(n*100)}"
        con = sum(v["cruces"][k]["pnl_salida"] if k in v["cruces"] else v["final"]["pnl_real"] for v in fin)
        disp = [v for v in fin if k in v["cruces"]]
        salvadas = sum(1 for v in disp if not v["final"]["gano"])
        print(f"  Narrador < {n:.1f}:  PnL {con:+.2f} ({con - real:+.2f} vs sin stop) · disparó {len(disp)} · "
              f"en perdedoras {salvadas} · cortó ganadoras {len(disp) - salvadas}")
    print("  (precio de salida = bid del momento; sin comisión de venta)")
    for v in sorted(fin, key=lambda x: x["ts_et"])[-10:]:
        c30 = v["cruces"].get("30")
        print(f"  {v['ts_et']} {v['ventana']} {v['lado']:<4} costo {v['costo']:.2f} · mín. {v['min_px']} a las {v['min_ts']} · "
              f"30%: {('a ' + str(c30['px']) + ' ' + c30['ts']) if c30 else 'no'} · real {v['final']['pnl_real']:+.2f}")
        if v.get("p_min") is not None:                 # salida narrador v1
            ps = [f"<{int(k[1:]) / 100:.1f}: {c['px']} a las {c['ts']}" for k, c in sorted(v["cruces"].items()) if k.startswith("p")]
            print(f"      Narrador p mín. {v['p_min']} a las {v.get('p_min_ts')}" + (" · " + " · ".join(ps) if ps else ""))
        for tipo, h in v.get("huecos", {}).items():   # stop huecos v1
            print(f"      {tipo}: {h['n']} lecturas de {h['desde']} a {h['hasta']}"
                  f" · última válida {v.get('ult_px')} a las {v.get('ult_ts')}" + (f" · {h['msg']}" if h.get("msg") else ""))


def main():
    os.makedirs(os.path.dirname(OPS), exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(os.path.join(RAIZ, "datos", "bot.log"))])
    logging.getLogger("httpx").setLevel(logging.WARNING)
    b = Bot()
    C = cfg()
    log.info("Bot iniciado · modo %s · %s %s · $%s/op · pérdida máx. día $%s · precio máx. %.2f · ventaja mín. %.1f pts",
             C["modo"].upper(), C["activos"], [f"{w}m" for w in C["ventanas"]], C["usd_por_op"], C["perdida_max_dia"],
             C["precio_max"], C["ventaja_min"] * 100)
    t_liq = 0
    while True:
        try:
            C = cfg()                                   # bot.toml se relee: cambios sin reiniciar
            b.revisar(C)
            b.latido(C)
            b.vigilar_stop(C)
            if time.time() - t_liq > 30:
                b.liquidar(); t_liq = time.time()
        except Exception as e:
            log.warning("error: %s", corto(e))
        time.sleep(1)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "resumen":
        resumen()
    elif len(sys.argv) > 1 and sys.argv[1] == "stop":
        resumen_stop()
    elif len(sys.argv) > 1 and sys.argv[1] == "v5":   # v5: llenado y acierto desde freno_desde
        print(json.dumps(resumen_v5(cfg()), ensure_ascii=False, indent=1))
    else:
        main()
