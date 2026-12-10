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
            if cfg["predictor"] is None:
                cfg["predictor"] = cfg["predictor_fn"]()
            r = sim.simular(*clave, velas_fn=velas_fn, predictor=cfg["predictor"])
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
            return self._json(200, {"ok": True, "modelo": _cfg["predictor"] is not None})
        if ruta == "/api/diario":  # kronos-json v1
            tk = (parse_qs(u.query).get("tk") or ["SPY"])[0].upper()
            if not tk.isalnum() or len(tk) > 8:
                return self._json(400, {"error": "ticker"})
            import glob
            fs = sorted(glob.glob(os.path.join(os.environ.get("KRONOS_DIR", "/kronos"), "diario", f"*_{tk}.json")))
            if not fs:
                return self._json(404, {"error": "Sin trayectoria diaria para " + tk})
            try:
                with open(fs[-1], encoding="utf-8") as f:
                    return self._json(200, json.load(f))
            except (OSError, ValueError):
                return self._json(500, {"error": "No pude leer la trayectoria"})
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

    def log_message(self, *a):  # solo errores
        pass


def crear(puerto=PUERTO):
    return ThreadingHTTPServer(("0.0.0.0", puerto), H)


if __name__ == "__main__":
    configurar()
    print(f"Kronos listo en :{PUERTO}", flush=True)
    crear().serve_forever()
