"""Servicio kronos: página + API de simulación para /oficina/kronos/ (detrás del login de la oficina).
Una simulación a la vez (fila con un solo trabajador; la página pregunta cada 2 s) y caché de 60 s por (ticker, h, dias). Solo lee datos; no envía señales ni órdenes."""
import json, os, queue, sys, threading, time, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.dirname(__file__))
import sim

PUERTO = int(os.environ.get("PUERTO", "8400"))
PREFIJO = "/oficina/kronos"
AQUI = os.path.dirname(os.path.abspath(__file__))
CACHE_SEG = 60
GUARDADO = os.environ.get("GUARDADO", "/datos/ultima.json")  # solo la última simulación

_mx = threading.Lock()       # protege _cache/_jobs/_cfg
_cola = queue.Queue()        # un solo trabajador: una simulación a la vez
_cache, _jobs = {}, {}
_cfg = {"velas_fn": None, "predictor_fn": None, "predictor": None, "trabajador": None}


def velas_yahoo(ticker, intervalo):
    import pandas as pd, yfinance as yf
    periodo = {"1m": "7d", "5m": "30d", "15m": "60d", "1h": "1y"}[intervalo]
    r = yf.download(ticker, period=periodo, interval=intervalo,
                    auto_adjust=False, progress=False)
    if r is None or len(r) == 0:
        return pd.DataFrame()
    if isinstance(r.columns, pd.MultiIndex):
        r.columns = r.columns.get_level_values(0)
    r.index = r.index.tz_convert("America/New_York").tz_localize(None)
    df = pd.DataFrame({"timestamps": r.index, "open": r["Open"].values, "high": r["High"].values,
                       "low": r["Low"].values, "close": r["Close"].values, "volume": r["Volume"].values})
    return df[df.volume > 0]


def predictor_kronos():
    sys.path.insert(0, os.environ.get("KRONOS_DIR", "/kronos"))
    from model import Kronos, KronosTokenizer, KronosPredictor
    tok = KronosTokenizer.from_pretrained("NeoQuasar/Kronos-Tokenizer-base")
    mdl = Kronos.from_pretrained(os.environ.get("KRONOS_MODELO", "NeoQuasar/Kronos-small"))
    return KronosPredictor(mdl, tok, max_context=512)


def configurar(velas_fn=velas_yahoo, predictor_fn=predictor_kronos):
    with _mx:
        _cfg.update(velas_fn=velas_fn, predictor_fn=predictor_fn, predictor=None)
        _cache.clear(); _jobs.clear()


def _trabajador():
    while True:
        clave = _cola.get()
        with _mx:
            job = _jobs.get(clave)
            if job is None:
                continue
            job.update(estado="corriendo", inicio=time.time())
            velas_fn, cfg = _cfg["velas_fn"], _cfg
        try:
            r = pc_simular(clave)   # oficina-gpu v1: si el PC está conectado, lo calcula su GPU
            if r is None:
                if cfg["predictor"] is None:
                    cfg["predictor"] = cfg["predictor_fn"]()
                r = sim.simular(*clave, velas_fn=velas_fn, predictor=cfg["predictor"])
                r["equipo"] = "VPS (procesador)"
            r["segundos"] = round(time.time() - job["inicio"], 1)
            with _mx:
                _cache[clave] = (time.time(), r); _jobs.pop(clave, None)
            guardar(r)
        except RuntimeError as e:
            with _mx: job.update(estado="error", codigo=502, error=str(e))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            with _mx: job.update(estado="error", codigo=500, error=f"Error al simular: {e}")


def guardar(r):
    """Reemplaza la simulación guardada (la anterior se borra). Si no se puede escribir, solo avisa en el log."""
    try:
        os.makedirs(os.path.dirname(GUARDADO) or ".", exist_ok=True)
        tmp = GUARDADO + ".nuevo"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(dict(r, guardada=time.time()), f, ensure_ascii=False)
        os.replace(tmp, GUARDADO)
    except OSError as e:
        print(f"No pude guardar la simulación: {e}", flush=True)


def ultima():
    try:
        with open(GUARDADO, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return 404, {"error": "Sin simulación guardada"}
    return 200, dict(d, guardada_hace_seg=round(time.time() - d.get("guardada", time.time())))


def simular(ticker, h, dias):
    """Devuelve (codigo, dict). 200 = resultado; 202 = en fila o corriendo (volver a preguntar); 502/500 = error."""
    clave = (ticker, h, dias)
    with _mx:
        hit = _cache.get(clave)
        if hit and time.time() - hit[0] < CACHE_SEG:
            return 200, dict(hit[1], edad_seg=round(time.time() - hit[0]))
        job = _jobs.get(clave)
        if job and job["estado"] == "error":
            _jobs.pop(clave)
            return job["codigo"], {"error": job["error"]}
        if job is None:
            job = _jobs[clave] = {"estado": "en_fila", "pedido": time.time()}
            _cola.put(clave)
            if _cfg["trabajador"] is None or not _cfg["trabajador"].is_alive():
                _cfg["trabajador"] = threading.Thread(target=_trabajador, daemon=True)
                _cfg["trabajador"].start()
        seg = round(time.time() - job.get("inicio", job["pedido"]))
        delante = sum(1 for j in _jobs.values() if j["estado"] == "en_fila" and j["pedido"] < job["pedido"])
        return 202, {"estado": job["estado"], "seg": seg, "delante": delante}


# ---------------------------------------------------------------- kronos-pc v1: la GPU del PC de Orlando proyecta y entrega aquí
import hmac, glob, re, urllib.request
PC_TOKEN = os.environ.get("KRONOS_PC_TOKEN", "")
PC_DIR = os.environ.get("KRONOS_PC_DIR", "/datos/pc")
NOPC_URL = os.environ.get("NOPC_URL", "http://narrador-opciones:8650")
PC_TKS = {"SPY", "QQQ", "IWM", "TSLA", "NVDA", "SPCX", "AAPL", "AMZN", "GOOGL", "MSFT", "META", "AMD", "MRVL", "MSTR", "PLTR", "MU"}
PC_MAX_BYTES = 400_000


def pc_autorizado(h):
    """Bearer token constante en el tiempo; sin token configurado nadie entra."""
    tok = (h.headers.get("Authorization") or "")[7:] if (h.headers.get("Authorization") or "").startswith("Bearer ") else ""
    return bool(PC_TOKEN) and bool(tok) and hmac.compare_digest(tok, PC_TOKEN)


def pc_contexto(tk):
    """Nuestros datos para ayudar a Kronos: GEX (muros, imán, zero gamma), VWAP y gatillos del motor (del Narrador, solo lectura)."""
    with urllib.request.urlopen(f"{NOPC_URL}/api/contexto?tk={tk}", timeout=15) as r:
        c = json.loads(r.read() or b"{}")
    sel = lambda g: {k: g.get(k) for k in ("vencimiento", "spot", "call_wall", "put_wall", "max_gamma", "zero_gamma", "gex_oi", "dex") if k in g} if g else None
    return {"tk": tk, "ts": c.get("ts"), "gex": sel(c.get("gex")), "gex2": sel(c.get("gex2")), "flujo": c.get("flujo"), "vix": c.get("vix"),
            "estado_gatillos": c.get("estado_gatillos") or [], "gatillos": (c.get("gatillos") or [])[-10:]}


def _lista_num(v, n=None):
    return isinstance(v, list) and 0 < len(v) <= 500 and (n is None or len(v) == n) and all(isinstance(x, (int, float)) and x == x for x in v)


def pc_validar(d):
    """Solo se guarda una trayectoria con la forma que dibuja el Narrador (nada de código ni campos raros)."""
    if not isinstance(d, dict) or str(d.get("ticker", "")).upper() not in PC_TKS:
        return "ticker"
    t = d.get("t")
    if not (isinstance(t, list) and 0 < len(t) <= 500 and all(isinstance(x, str) and re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", x) for x in t)):
        return "t"
    for k in ("media", "p10", "p90", "min", "max"):
        if not _lista_num(d.get(k), len(t)):
            return k
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", str(d.get("dia", ""))):
        return "dia"
    return None


def pc_guardar(d):
    tk, dia = d["ticker"].upper(), d["dia"]
    limpio = {k: d[k] for k in ("ticker", "intervalo", "calculado", "dia", "t", "media", "p10", "p90", "min", "max", "ultimo", "arriba",
                                "sesgo", "trayectorias", "modelo", "contexto", "media_ponderada", "horizonte") if k in d}
    limpio.update(ticker=tk, fuente="pc", recibido=time.strftime("%Y-%m-%d %H:%M:%S"))
    os.makedirs(os.path.join(PC_DIR, "hist"), exist_ok=True)
    txt = json.dumps(limpio, ensure_ascii=False)
    tmp = os.path.join(PC_DIR, f"{dia}_{tk}.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(txt)
    os.replace(tmp, os.path.join(PC_DIR, f"{dia}_{tk}.json"))
    with open(os.path.join(PC_DIR, "hist", f"{dia}_{tk}_{time.strftime('%H%M%S')}.json"), "w", encoding="utf-8") as f:
        f.write(txt)                                                    # historial para el marcador de aciertos


def diario_mas_reciente(tk):
    """La proyección más nueva de ese ticker: la del PC (cada 15 min) o la del VPS (9:36)."""
    fs = glob.glob(os.path.join(os.environ.get("KRONOS_DIR", "/kronos"), "diario", f"*_{tk}.json")) + glob.glob(os.path.join(PC_DIR, f"*_{tk}.json"))
    return max(fs, key=lambda f: (os.path.basename(f)[:10], os.path.getmtime(f))) if fs else None


# ---------------------------------------------------------------- oficina-gpu v1: simulaciones de la oficina en la GPU del PC
_pc_fila = queue.Queue()
_pc = {"visto": 0.0, "trabajos": {}}
PC_EN_LINEA_SEG, PC_TOMAR_SEG, PC_RESULTADO_SEG = 45, 15, 300


def pc_en_linea():
    return time.time() - _pc["visto"] < PC_EN_LINEA_SEG


def pc_simular(clave):
    """Ofrece la simulación al PC. Devuelve el resultado, o None para que la haga el VPS (PC desconectado, no la tomó o falló)."""
    if not (PC_TOKEN and pc_en_linea()):
        return None
    tid = f"{int(time.time() * 1000)}-{clave[0]}-{clave[1]}"
    tr = {"clave": clave, "tomado": threading.Event(), "listo": threading.Event(), "r": None}
    _pc["trabajos"][tid] = tr
    _pc_fila.put(tid)
    try:
        if not tr["tomado"].wait(PC_TOMAR_SEG) or not tr["listo"].wait(PC_RESULTADO_SEG):
            print(f"oficina-gpu: el PC no respondió {clave}; lo hace el VPS", flush=True)
            return None
        r = tr["r"]
        if not isinstance(r, dict) or r.get("error"):
            print(f"oficina-gpu: el PC falló {clave}: {(r or {}).get('error')}; lo hace el VPS", flush=True)
            return None
        return r
    finally:
        _pc["trabajos"].pop(tid, None)


def pc_tomar(espera=20):
    """El PC pregunta si hay trabajo (espera hasta 20 s). También sirve de señal de que está conectado."""
    _pc["visto"] = time.time()
    fin = time.time() + espera
    while time.time() < fin:
        try:
            tid = _pc_fila.get(timeout=max(0.1, fin - time.time()))
        except queue.Empty:
            break
        tr = _pc["trabajos"].get(tid)
        if tr and not tr["tomado"].is_set():
            tr["tomado"].set(); _pc["visto"] = time.time()
            t_, h_, d_ = tr["clave"]
            return {"id": tid, "ticker": t_, "h": h_, "dias": d_}
    _pc["visto"] = time.time()
    return None


def pc_valido(r, clave):
    """Mismo formato que sim.simular, sin campos raros."""
    if not isinstance(r, dict) or r.get("error"):
        return isinstance(r, dict)
    if (r.get("ticker"), r.get("h"), r.get("dias")) != clave:
        return False
    n = len(r.get("futuro") or [])
    if not (0 < n <= 600 and all(_lista_num(r.get(k), n) for k in ("media", "p10", "p90", "min", "max"))):
        return False
    hi = r.get("historia")
    return isinstance(hi, list) and len(hi) <= 600 and isinstance(r.get("resumen"), dict)


def pc_entregar(tid, r):
    tr = _pc["trabajos"].get(tid)
    if not tr:
        return 404
    if not pc_valido(r, tr["clave"]):
        return 400
    limpio = {k: r[k] for k in ("ticker", "h", "dias", "intervalo", "historia", "futuro", "media", "p10", "p90", "min", "max",
                                "resumen", "calculado", "error", "trayectorias") if k in r}
    limpio["equipo"] = "GPU del PC" + (f" · {r['gpu']}" if isinstance(r.get("gpu"), str) and len(r["gpu"]) < 60 else "")
    tr["r"] = limpio; tr["listo"].set()
    return 200


class H(BaseHTTPRequestHandler):
    def _enviar(self, codigo, cuerpo, tipo):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, codigo, d):
        self._enviar(codigo, json.dumps(d, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self):  # noqa: N802
        u = urlparse(self.path)
        ruta = u.path[len(PREFIJO):] if u.path.startswith(PREFIJO) else u.path
        if ruta in ("", "/", "/index.html"):
            with open(os.path.join(AQUI, "index.html"), "rb") as f:
                return self._enviar(200, f.read(), "text/html; charset=utf-8")
        if ruta == "/salud":
            return self._json(200, {"ok": True, "modelo": _cfg["predictor"] is not None, "pc_gpu": pc_en_linea()})
        if ruta == "/api/diario":  # kronos-json v1
            tk = (parse_qs(u.query).get("tk") or ["SPY"])[0].upper()
            if not tk.isalnum() or len(tk) > 8:
                return self._json(400, {"error": "ticker"})
            f_ = diario_mas_reciente(tk)   # kronos-pc v1: la del PC si es más nueva
            if not f_:
                return self._json(404, {"error": "Sin trayectoria diaria para " + tk})
            try:
                with open(f_, encoding="utf-8") as f:
                    return self._json(200, json.load(f))
            except (OSError, ValueError):
                return self._json(500, {"error": "No pude leer la trayectoria"})
        if ruta.startswith("/kronos-pc/"):   # kronos-pc v1
            if not pc_autorizado(self):
                return self._json(401, {"error": "token"})
            if ruta == "/kronos-pc/salud":
                _pc["visto"] = time.time()
                return self._json(200, {"ok": True, "hora": time.strftime("%Y-%m-%d %H:%M:%S")})
            if ruta == "/kronos-pc/trabajo":   # oficina-gpu v1
                tr = pc_tomar()
                return self._json(200, tr) if tr else self._enviar(204, b"", "text/plain")
            if ruta == "/kronos-pc/contexto":
                tk = (parse_qs(u.query).get("tk") or [""])[0].upper()
                if tk not in PC_TKS:
                    return self._json(400, {"error": "ticker"})
                try:
                    return self._json(200, pc_contexto(tk))
                except Exception as e:  # noqa: BLE001 — sin contexto, el PC proyecta igual
                    return self._json(503, {"error": "contexto no disponible", "tipo": type(e).__name__})
            return self._json(404, {"error": "No existe"})
        if ruta == "/api/ultima":
            return self._json(*ultima())
        if ruta == "/api/simular":
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                t, h, d = sim.validar(q.get("ticker"), q.get("h", "15"), q.get("dias", "1"))
            except ValueError as e:
                return self._json(400, {"error": str(e)})
            codigo, d = simular(t, h, d)
            return self._json(codigo, d)
        return self._json(404, {"error": "No existe"})

    def do_POST(self):  # noqa: N802 — kronos-pc v1: el PC entrega su proyección
        ruta_post = urlparse(self.path).path
        if ruta_post not in ("/kronos-pc/resultado", "/kronos-pc/trabajo"):
            return self._json(404, {"error": "No existe"})
        if not pc_autorizado(self):
            return self._json(401, {"error": "token"})
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 < n <= PC_MAX_BYTES:
            return self._json(413, {"error": "tamaño"})
        try:
            d = json.loads(self.rfile.read(n))
        except ValueError:
            return self._json(400, {"error": "json"})
        if ruta_post == "/kronos-pc/trabajo":   # oficina-gpu v1: resultado de una simulación de la oficina
            tid = (parse_qs(urlparse(self.path).query).get("id") or [""])[0]
            cod = pc_entregar(tid, d)
            return self._json(cod, {"ok": cod == 200})
        malo = pc_validar(d)
        if malo:
            return self._json(400, {"error": "campo inválido: " + malo})
        pc_guardar(d)
        return self._json(200, {"ok": True})

    def log_message(self, *a):  # solo errores
        pass


def crear(puerto=PUERTO):
    return ThreadingHTTPServer(("0.0.0.0", puerto), H)


if __name__ == "__main__":
    configurar()
    print(f"Kronos listo en :{PUERTO}", flush=True)
    crear().serve_forever()
