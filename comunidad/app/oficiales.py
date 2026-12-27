"""agenda-oficial v1 — dato previo y real de los eventos económicos, tomados de fuentes públicas oficiales de EE. UU. (nada de Webull):
  - BLS (api.bls.gov, API pública v1 sin clave: 25 consultas al día, 25 series por consulta): inflación (CPI, PPI) y empleo.
  - Fed de Nueva York (markets.newyorkfed.org): rango objetivo de la tasa de fondos federales.
Una sola consulta trae todas las series; se guarda en disco para no gastar cupo al reiniciar. El previo es el valor revisado de hoy."""
import json
import os
import threading
import time
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
ARCHIVO = os.environ.get("OFICIALES_JSON", "/datos/oficiales.json")
BLS = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
NYFED = "https://markets.newyorkfed.org/api/rates/unsecured/effr/last/60.json"
CADA, CADA_ESTRENO, TOPE_DIA = 6 * 3600, 600, 20      # refresco normal, tras un dato recién publicado, y consultas máximas al día

# nombre del evento: (serie, cálculo, decimales, unidad, meses entre el dato y su publicación)
SERIES = {
    "CPI MM, SA": ("CUSR0000SA0", "mm", 1, "%", 1), "CPI MM NSA": ("CUUR0000SA0", "mm", 2, "%", 1), "CPI YY, NSA": ("CUUR0000SA0", "yy", 1, "%", 1),
    "CPI Index SA": ("CUSR0000SA0", "nivel", 2, "", 1), "CPI Index, NSA": ("CUUR0000SA0", "nivel", 2, "", 1),
    "CPI Wage Earner": ("CWUR0000SA0", "nivel", 2, "", 1), "Core CPI Index, SA": ("CUSR0000SA0L1E", "nivel", 2, "", 1),
    "Core CPI MM, SA": ("CUSR0000SA0L1E", "mm", 1, "%", 1), "Core CPI YY, NSA": ("CUUR0000SA0L1E", "yy", 1, "%", 1),
    "PPI Final Demand MM": ("WPSFD4", "mm", 1, "%", 1), "PPI Final Demand YY": ("WPUFD4", "yy", 1, "%", 1),
    "PPI exFood/Energy MM": ("WPSFD49104", "mm", 1, "%", 1), "PPI exFood/Energy YY": ("WPUFD49104", "yy", 1, "%", 1),
    "PPI ex Food/Energy/Tr MM": ("WPSFD49116", "mm", 1, "%", 1), "PPI ex Food/Energy/Tr YY": ("WPUFD49116", "yy", 1, "%", 1),
    "Non-Farm Payrolls": ("CES0000000001", "cambio", 0, "mil", 1), "Unemployment Rate": ("LNS14000000", "nivel", 1, "%", 1),
    "Average Earnings MM": ("CES0500000003", "mm", 1, "%", 1), "JOLTS Job Openings": ("JTS000000000000000JOL", "millones", 2, "M", 2),
}
TASA = "FOMC Decision Fed Funds Tgt Rate"
_estado = {"series": {}, "tasas": [], "at": 0, "dia": "", "n": 0}
_candado = threading.Lock()


# ---------------- cálculo (sin red) ----------------
def mes_mas(m, k):
    a, b = int(m[:4]), int(m[5:7]) - 1 + k
    return f"{a + b // 12}-{b % 12 + 1:02d}"


def valor(serie, calculo, mes):
    """Número del mes, o None si falta algún mes que necesita (nunca se inventa)."""
    x = serie.get(mes)
    if x is None:
        return None
    if calculo in ("nivel", "millones"):
        return x / 1000 if calculo == "millones" else x
    base = serie.get(mes_mas(mes, -12 if calculo == "yy" else -1))
    if not base:
        return None
    return x - base if calculo == "cambio" else (x / base - 1) * 100


def texto(x, dec, unidad):
    if x is None:
        return ""
    x = round(x, dec) + 0.0                          # evita «-0.0»
    signo = "+" if unidad == "mil" and x > 0 else ""
    return f"{signo}{x:.{dec}f}" + (f" {unidad}" if unidad else "")


def tasa_en(tasas, dia, despues):
    """Rango objetivo vigente antes (o después) de la fecha de la decisión; la nueva tasa rige desde el día siguiente."""
    v = [t for t in tasas if (t[0] > dia if despues else t[0] <= dia)]
    t = (min(v) if despues else max(v)) if v else None
    return f"{t[1]:.2f}–{t[2]:.2f} %" if t else ""


def completar(evento, est, ahora):
    """Devuelve el evento con previo, real y fuente cuando hay dato oficial; si no, lo deja como llegó."""
    nombre, t = " ".join(str(evento.get("nombre") or "").split()), (evento.get("t") or 0) / 1000
    d = datetime.fromtimestamp(t, ET)
    if nombre == TASA and est["tasas"]:
        dia = d.strftime("%Y-%m-%d")
        return {**evento, "previo": tasa_en(est["tasas"], dia, False), "real": tasa_en(est["tasas"], dia, True) if ahora >= t else "", "fuente": "Fed"}
    if nombre not in SERIES:
        return evento
    sid, calculo, dec, unidad, retraso = SERIES[nombre]
    serie, mes = est["series"].get(sid) or {}, mes_mas(d.strftime("%Y-%m"), -retraso)
    previo = texto(valor(serie, calculo, mes_mas(mes, -1)), dec, unidad)
    real = texto(valor(serie, calculo, mes), dec, unidad) if ahora >= t else ""
    return {**evento, "previo": previo, "real": real, "fuente": "BLS"} if previo or real else evento


# ---------------- lectura de las fuentes ----------------
def _json(url, cuerpo=None):
    req = urllib.request.Request(url, data=json.dumps(cuerpo).encode() if cuerpo else None,
                                 headers={"User-Agent": "Mozilla/5.0 (compatible; agenda/1.0)", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def leer_bls(anio):
    ids = sorted({x[0] for x in SERIES.values()})
    d = _json(BLS, {"seriesid": ids, "startyear": str(anio - 2), "endyear": str(anio)})
    if d.get("status") != "REQUEST_SUCCEEDED":
        raise RuntimeError("BLS: " + str(d.get("message"))[:120])
    out = {}
    for s in d["Results"]["series"]:
        v = {}
        for x in s["data"]:
            if x["period"][0] == "M" and x["period"] != "M13":
                try:
                    v[f"{x['year']}-{x['period'][1:]}"] = float(x["value"].replace(",", ""))
                except ValueError:
                    continue                          # mes sin publicar («-»)
        out[s["seriesID"]] = v
    return out


def leer_tasas():
    return [[x["effectiveDate"], x["targetRateFrom"], x["targetRateTo"]] for x in _json(NYFED)["refRates"] if x.get("targetRateFrom") is not None]


def toca(est, eventos, ahora):
    """¿Hay que consultar? Cada 6 h, o cada 10 min en las 3 h siguientes a un dato que aún no aparece; con tope diario."""
    hoy = datetime.fromtimestamp(ahora, ET).strftime("%Y-%m-%d")
    if est["dia"] == hoy and est["n"] >= TOPE_DIA:
        return False
    if ahora - est["at"] >= CADA:
        return True
    falta = any(0 <= ahora - (e.get("t") or 0) / 1000 < 3 * 3600 and " ".join(str(e.get("nombre")).split()) in SERIES and not completar(e, est, ahora).get("real")
                for e in eventos)
    return falta and ahora - est["at"] >= CADA_ESTRENO


def refrescar(log):
    ahora = datetime.now(ET)
    hoy = ahora.strftime("%Y-%m-%d")
    nuevo = {**_estado, "at": time.time(), "dia": hoy, "n": (_estado["n"] if _estado["dia"] == hoy else 0) + 1}
    for clave, leer in (("series", lambda: leer_bls(ahora.year)), ("tasas", leer_tasas)):
        try:
            nuevo[clave] = leer()
        except Exception as e:  # noqa: BLE001 — si una fuente falla se conserva lo último y se reintenta
            log("agenda oficial", clave, type(e).__name__, str(e)[:120])
    _estado.update(nuevo)
    try:
        with open(ARCHIVO + ".tmp", "w", encoding="utf-8") as f:
            json.dump(_estado, f)
        os.replace(ARCHIVO + ".tmp", ARCHIVO)
    except OSError as e:
        log("agenda oficial: no se pudo guardar", type(e).__name__)


def _en_segundo_plano(log):
    try:
        refrescar(log)
    finally:
        _candado.release()


def agenda(eventos, log):
    """Eventos con sus cifras oficiales. La consulta corre aparte: la página nunca espera a las fuentes."""
    if not _estado["at"] and os.path.exists(ARCHIVO):
        try:
            with open(ARCHIVO, encoding="utf-8") as f:
                _estado.update(json.load(f))
        except (OSError, ValueError) as e:
            log("agenda oficial: archivo ilegible", type(e).__name__)
    ahora = time.time()
    if toca(_estado, eventos, ahora) and _candado.acquire(blocking=False):
        threading.Thread(target=_en_segundo_plano, args=(log,), daemon=True).start()
    return [completar(e, _estado, ahora) for e in eventos]
