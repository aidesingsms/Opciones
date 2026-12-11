"""kronos-pc v1.3 — Kronos en la tarjeta gráfica del PC de Orlando, cada 15 min en horario de mercado.
v1.1 (oficina-gpu v1): además atiende las simulaciones que se piden en la página de Kronos de la oficina.
v1.2: trayectorias en tandas ("lote" en config.json) para no llenar la memoria de la GPU.
v1.3: una sola ventana a la vez, tope de memoria de la GPU (75 %), tandas que se achican solas y prioridad baja en Windows.

Cada 15 min (9:46 a 15:46 ET, un minuto después del cierre de la vela de 15 min) y por cada ticker:
  1. velas de 5 min de Yahoo (60 días), solo velas cerradas
  2. Kronos en la GPU: N trayectorias desde la última vela hasta las 15:55
  3. "ayudado con nuestros datos": pide al VPS el contexto (GEX de hoy y del siguiente vencimiento, flujo, VIX, motor)
     y pondera las trayectorias: en GEX positivo los muros frenan (pesan menos las que terminan más allá del Call/Put Wall)
     y el imán atrae (pesan más las que terminan cerca del Máx γ). En GEX negativo no se pondera (los dealers amplifican).
  4. entrega la proyección al VPS (/kronos-pc/resultado): la dibujan el Narrador y CallPut Academy, y queda en el historial
     para el marcador de aciertos (original vs ponderada).
Solo lee y proyecta: nunca envía órdenes. El token está en config.json (solo en este PC).

Uso:  python kronos_pc.py            servicio (deja esta ventana abierta)
      python kronos_pc.py --una-vez  corre ya todos los tickers y termina (prueba)
      python kronos_pc.py --una-vez --sin-enviar   prueba sin entregar al VPS
      python kronos_pc.py --prueba   con el mercado cerrado: proyecta el último día desde las 11:00 y mide la GPU (no envía)
"""
import json, os, sys, threading, time, urllib.request, urllib.error
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "Kronos"))
ET = ZoneInfo("America/New_York")
CFG = json.load(open(os.path.join(AQUI, "config.json"), encoding="utf-8-sig"))
URL, TOKEN = CFG["url"].rstrip("/"), CFG["token"]
TKS = CFG.get("tickers", ["SPY", "QQQ", "IWM"])
PATHS = int(CFG.get("trayectorias", 60))
MODELO = CFG.get("modelo", "NeoQuasar/Kronos-small")
LOOKBACK, MIN = 400, 5
LOTE = int(CFG.get("lote", 30))   # trayectorias por tanda en la GPU: más de ~60 de golpe llenan los 8 GB y todo se vuelve 10× más lento
FESTIVOS = {"11-26", "12-25", "01-01"}


def log(*a):
    print(datetime.now(ET).strftime("%H:%M:%S ET"), *a, flush=True)


GPU = threading.Lock()   # oficina-gpu v1: una sola tarea en la GPU a la vez (rondas de 15 min y oficina)


def pedir(ruta, cuerpo=None, timeout=30):
    req = urllib.request.Request(URL + ruta, data=json.dumps(cuerpo).encode() if cuerpo is not None else None,
                                 headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json", "User-Agent": "kronos-pc/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


# ---------------------------------------------------------------- modelo (se carga una vez)
_pred = None


class EnTandas:
    """Envuelve al predictor de Kronos: manda las trayectorias a la GPU en tandas de LOTE para no desbordar la memoria."""

    def __init__(self, p):
        self.p = p

    def predict_batch(self, dfs, xs, ys, **kw):
        import torch
        out, i, lote = [], 0, LOTE
        while i < len(dfs):
            try:
                out += self.p.predict_batch(dfs[i:i + lote], xs[i:i + lote], ys[i:i + lote], **kw); i += lote
            except torch.cuda.OutOfMemoryError:     # v1.3: no cabe → tanda a la mitad (nunca desborda a la RAM del PC)
                torch.cuda.empty_cache()
                if lote <= 5:
                    raise
                lote //= 2; log(f"memoria de la GPU llena: tandas de {lote}")
        return out


def predictor():
    global _pred
    if _pred is None:
        import torch
        from model import Kronos, KronosTokenizer, KronosPredictor
        dev = "cuda:0" if torch.cuda.is_available() else "cpu"
        if dev.startswith("cuda"):   # v1.3: tope de memoria de la GPU; si se llena da error y se achica la tanda
            torch.cuda.set_per_process_memory_fraction(float(CFG.get("memoria_gpu", 0.75)), 0)
        tok = KronosTokenizer.from_pretrained("NeoQuasar/Kronos-Tokenizer-base")
        mdl = Kronos.from_pretrained(MODELO)
        _pred = EnTandas(KronosPredictor(mdl, tok, device=dev, max_context=512))
        log(f"modelo {MODELO} en {dev} · tandas de {LOTE} trayectorias" + (f" ({torch.cuda.get_device_name(0)})" if dev.startswith("cuda") else " — SIN GPU, irá lento"))
    return _pred


def velas(tk):
    import yfinance as yf
    r = yf.download(tk, period="60d", interval="5m", auto_adjust=False, progress=False)
    if isinstance(r.columns, pd.MultiIndex):
        r.columns = r.columns.get_level_values(0)
    r.index = r.index.tz_convert("America/New_York").tz_localize(None)
    df = pd.DataFrame({"timestamps": r.index, "open": r["Open"].values, "high": r["High"].values, "low": r["Low"].values,
                       "close": r["Close"].values, "volume": r["Volume"].values})
    ahora = pd.Timestamp.now(tz="America/New_York").tz_localize(None)
    df = df[(df.volume > 0) & (df.timestamps + pd.Timedelta(minutes=MIN) <= ahora)].dropna().reset_index(drop=True)
    df["amount"] = df.close * df.volume
    return df.tail(LOOKBACK)


def futuro(last):
    n = max(1, int((last.normalize() + pd.Timedelta("15h55min") - last) / pd.Timedelta(minutes=MIN)))
    return pd.DatetimeIndex([last + pd.Timedelta(minutes=MIN * (i + 1)) for i in range(n)])


# ---------------------------------------------------------------- "ayudado con nuestros datos"
def pesos(P, ctx):
    """Peso por trayectoria según el GEX. Devuelve (pesos, explicación)."""
    w = np.ones(len(P))
    g = (ctx or {}).get("gex") or {}
    if not g or g.get("gex_oi") is None:
        return w, "sin GEX: sin ponderar"
    if g["gex_oi"] <= 0:
        return w, "GEX negativo: los dealers amplifican, sin ponderar"
    fin = P[:, -1]; nota = []
    cw, pw, mg = g.get("call_wall"), g.get("put_wall"), g.get("max_gamma")
    if cw:
        w[fin > cw] *= 0.5; nota.append(f"Call Wall {cw}")
    if pw:
        w[fin < pw] *= 0.5; nota.append(f"Put Wall {pw}")
    if mg:
        w[np.abs(fin - mg) / mg < 0.0025] *= 1.25; nota.append(f"imán {mg}")
    return w, "GEX positivo: " + ", ".join(nota)


def proyectar(tk, enviar=True, prueba=False):
    t0 = time.time()
    x = velas(tk)
    if prueba:   # mercado cerrado: proyecta el último día desde las 11:00
        dia = x.timestamps.iloc[-1].normalize()
        x = x[x.timestamps <= dia + pd.Timedelta("10h55min")].tail(LOOKBACK)
    if len(x) < 100:
        log(tk, "pocas velas, se salta"); return
    last = x.timestamps.iloc[-1]
    if not prueba and last.date() != datetime.now(ET).date():
        log(tk, "sin velas de hoy todavía"); return
    fut = futuro(last)
    cols = ["open", "high", "low", "close", "volume", "amount"]
    with GPU:
        out = predictor().predict_batch([x[cols]] * PATHS, [x.timestamps] * PATHS, [pd.Series(fut)] * PATHS,
                                        pred_len=len(fut), T=1.0, top_p=0.9, sample_count=1, verbose=False)
    P = np.array([o["close"].values for o in out])
    try:
        ctx = pedir(f"/kronos-pc/contexto?tk={tk}")
    except (urllib.error.URLError, ValueError) as e:
        ctx = None; log(tk, "sin contexto del VPS:", e)
    w, nota = pesos(P, ctx)
    c0, fin = float(x.close.iloc[-1]), P[:, -1]
    up = float((fin > c0).mean()); up_w = float(((fin > c0) * w).sum() / w.sum())
    r4 = lambda a: [round(float(v), 4) for v in a]
    d = {"ticker": tk, "intervalo": "5m", "calculado": datetime.now(ET).strftime("%Y-%m-%d %H:%M"), "dia": f"{fut[0]:%Y-%m-%d}",
         "t": [f"{t:%Y-%m-%d %H:%M}" for t in fut], "media": r4(P.mean(0)), "media_ponderada": r4((P * w[:, None]).sum(0) / w.sum()),
         "p10": r4(np.percentile(P, 10, 0)), "p90": r4(np.percentile(P, 90, 0)), "min": r4(P.min(0)), "max": r4(P.max(0)),
         "ultimo": round(c0, 4), "arriba": round(up, 3), "sesgo": "CALL" if up >= 0.6 else "PUT" if up <= 0.4 else "NEUTRAL",
         "trayectorias": PATHS, "modelo": MODELO, "horizonte": "hasta 15:55",
         "contexto": {"nota": nota, "arriba_ponderada": round(up_w, 3), "gex": (ctx or {}).get("gex"), "vix": ((ctx or {}).get("vix") or {}).get("vix")}}
    log(f"{tk}: {len(fut)} velas · {PATHS} trayectorias · {d['sesgo']} ({up:.0%} arriba; ponderada {up_w:.0%}) · {nota} · {time.time() - t0:.0f} s")
    if enviar:
        pedir("/kronos-pc/resultado", d); log(tk, "entregado al VPS")
    else:
        json.dump(d, open(os.path.join(AQUI, f"prueba_{tk}.json"), "w")); log(tk, f"guardado en prueba_{tk}.json (sin enviar)")


def ronda(enviar=True, prueba=False):
    for tk in TKS:
        try:
            proyectar(tk, enviar, prueba)
        except Exception as e:  # noqa: BLE001 — un ticker con problema no detiene a los demás
            log(tk, "error:", type(e).__name__, str(e)[:200])


# ---------------------------------------------------------------- oficina-gpu v1: simulaciones de /oficina/kronos/
def velas_oficina(ticker, intervalo):
    import yfinance as yf
    periodo = {"1m": "7d", "5m": "30d", "15m": "60d", "1h": "1y"}[intervalo]
    r = yf.download(ticker, period=periodo, interval=intervalo, auto_adjust=False, progress=False)
    if r is None or len(r) == 0:
        return pd.DataFrame()
    if isinstance(r.columns, pd.MultiIndex):
        r.columns = r.columns.get_level_values(0)
    r.index = r.index.tz_convert("America/New_York").tz_localize(None)
    df = pd.DataFrame({"timestamps": r.index, "open": r["Open"].values, "high": r["High"].values,
                       "low": r["Low"].values, "close": r["Close"].values, "volume": r["Volume"].values})
    return df[df.volume > 0]


def atender_oficina():
    """Pregunta al VPS cada pocos segundos si alguien pidió una simulación en la oficina y la calcula en la GPU."""
    import sim
    sim.PATHS = PATHS
    gpu = None
    try:
        import torch
        gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
    except Exception:  # noqa: BLE001
        pass
    while True:
        try:
            req = urllib.request.Request(URL + "/kronos-pc/trabajo", headers={"Authorization": "Bearer " + TOKEN, "User-Agent": "kronos-pc/1.1"})
            with urllib.request.urlopen(req, timeout=40) as r:
                if r.status == 204:
                    continue
                tr = json.loads(r.read() or b"{}")
        except Exception as e:  # noqa: BLE001 — sin conexión: reintenta en un rato
            log("oficina: sin conexión con el VPS:", type(e).__name__); time.sleep(30); continue
        t0 = time.time()
        try:
            with GPU:
                res = sim.simular(tr["ticker"], tr["h"], int(tr["dias"]), velas_fn=velas_oficina, predictor=predictor())
            res.update(gpu=gpu, trayectorias=PATHS)
            log(f"oficina: {tr['ticker']} {tr['h']} ({tr['dias']} d) en {time.time() - t0:.0f} s · {res['resumen']['sesgo']}")
        except Exception as e:  # noqa: BLE001 — se avisa al VPS para que la haga él
            res = {"error": f"{type(e).__name__}: {str(e)[:160]}"}; log("oficina: error", res["error"])
        try:
            pedir("/kronos-pc/trabajo?id=" + urllib.request.quote(tr["id"]), res)
        except Exception as e:  # noqa: BLE001
            log("oficina: no pude entregar el resultado:", e)


def una_sola_ventana():
    """v1.3: si ya hay otro Kronos abierto en este PC, este no arranca (dos a la vez congelan la GPU y Windows)."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 47321))
    except OSError:
        print("Ya hay otra ventana de Kronos abierta en este PC. Ciérrala antes de abrir otra (o usa esa)."); sys.exit(1)
    return s


def prioridad_baja():
    """v1.3: Windows le da prioridad a lo que estés usando; Kronos trabaja con lo que sobre."""
    try:
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)   # BELOW_NORMAL
    except Exception:  # noqa: BLE001 — fuera de Windows no aplica
        pass


def servicio():
    log(f"kronos-pc v1.3 · {', '.join(TKS)} · {PATHS} trayectorias · cada 15 min de 9:46 a 15:46 ET. Deja esta ventana abierta.")
    try:
        log("VPS:", pedir("/kronos-pc/salud"))
    except Exception as e:  # noqa: BLE001
        log("No pude hablar con el VPS (revisa url y token en config.json):", e)
    predictor()
    threading.Thread(target=atender_oficina, daemon=True).start()   # oficina-gpu v1
    log("atendiendo también las simulaciones de la oficina (/oficina/kronos/)")
    hecho = None
    while True:
        n = datetime.now(ET)
        m = n.hour * 60 + n.minute
        slot = (n.date(), m // 15)
        if n.weekday() < 5 and n.strftime("%m-%d") not in FESTIVOS and 586 <= m <= 946 and m % 15 >= 1 and slot != hecho:
            hecho = slot; ronda()
        time.sleep(20)


if __name__ == "__main__":
    a = sys.argv[1:]
    _candado = una_sola_ventana(); prioridad_baja()
    if "--prueba" in a:
        predictor(); ronda(enviar=False, prueba=True)
    elif "--una-vez" in a:
        predictor(); ronda(enviar="--sin-enviar" not in a)
    else:
        servicio()
