#!/usr/bin/env python3
"""banco v2 — banco de pruebas de estrategias del Laboratorio (solo lectura).

Datos (se unen y se deduplican por minuto):
  - /app/datos/velas/<TK>.json        1 min sesión regular (Tradier, semilla de nov–dic)
  - /app/datos/velas/<TK>_5all.json   5 min con premercado (Tradier, semilla)
  - /fuentes/narrador/narrador_opciones.db, tabla barras_v: 1 min con premercado y volumen que el Narrador guarda cada día
Estrategias = recetas (dicts) con bloques fijos; la IA semanal solo podrá escribir recetas, nunca código.
Examen (igual para todas): n mínimo, R medio con costo, 1R/2R, las dos mitades del período, días nuevos (último 30 %),
comparación contra el azar (misma entrada y stop, dirección al azar) y R medio sin los 3 mejores días.

v2: recetas "generica" (bloques fijos: series, condiciones, stop, objetivo, salida) que la IA semanal puede escribir;
validar() las revisa antes de probarlas. Ver RECETA_GENERICA_DOC.

Uso: python banco.py --listar | --probar <nombre> | --todas | --json '<receta>'
"""
import json, math, os, random, sqlite3, statistics as st, sys, zlib, datetime as D
from collections import defaultdict
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
VELAS = os.environ.get("LAB_VELAS", "/app/datos/velas")
NARR = os.environ.get("NARRADOR_DB", "/fuentes/narrador/narrador_opciones.db")
COSTO_R = float(os.environ.get("LAB_COSTO_R", "0.10"))
N_MIN = 30
N_MEJORES_DIAS = 3  # sin-mejores v1: el R medio debe seguir > 0 al quitar estos días (los de más R total)
TKS = ["SPY", "QQQ", "IWM", "TSLA", "NVDA", "SPCX", "AAPL", "AMZN", "GOOGL", "MSFT", "META", "AMD", "MRVL", "MSTR", "PLTR", "MU"]


# ---------------------------------------------------------------- datos
def _agregar(dst, t, o, h, l, c, v):
    d = D.datetime.fromtimestamp(t, ET)
    dst[d.date()][d.hour * 60 + d.minute] = (o, h, l, c, v)


def dias(tk, resol=1):
    """{fecha: {minuto_ET: (o,h,l,c,v)}} con premercado si existe. resol=1 usa 1 min; resol=5 agrega a 5 min."""
    M = defaultdict(dict)
    for nombre in (f"{tk}.json", f"{tk}_all.json"):
        p = os.path.join(VELAS, nombre)
        if os.path.exists(p):
            for r in json.load(open(p)): _agregar(M, *r)
    if os.path.exists(NARR):
        filas = []
        for uri in (f"file:{NARR}?mode=ro", f"file:{NARR}?mode=ro&immutable=1"):  # montaje de solo lectura: WAL necesita immutable
            try:
                c = sqlite3.connect(uri, uri=True)
                try:
                    filas = c.execute("SELECT t, o, h, l, c, v FROM barras_v WHERE tk=?", (tk,)).fetchall(); break
                finally:
                    c.close()
            except sqlite3.OperationalError:
                continue
        for t, o, h, l, cl, v in filas:
            _agregar(M, t / 1000, o, h, l, cl, v)
    if resol == 5:  # premercado de 5 min de la semilla, para días sin 1 min de premercado
        p = os.path.join(VELAS, f"{tk}_5all.json"); M5 = defaultdict(dict)
        if os.path.exists(p):
            for r in json.load(open(p)): _agregar(M5, *r)
        out = {}
        for dia in set(M) | set(M5):
            agg = {}
            for m, b in sorted(M.get(dia, {}).items()):
                k = m // 5 * 5
                agg[k] = (agg[k][0], max(agg[k][1], b[1]), min(agg[k][2], b[2]), b[3], agg[k][4] + b[4]) if k in agg else b
            for m, b in M5.get(dia, {}).items(): agg.setdefault(m, b)
            out[dia] = agg
        return dict(sorted(out.items()))
    return dict(sorted(M.items()))


def semilla(*partes):
    """Semilla estable entre ejecuciones (hash() de Python cambia en cada proceso)."""
    return zlib.crc32("|".join(map(str, partes)).encode())


# ---------------------------------------------------------------- simulación
def simular(M, m0, paso, up, ent, stop, k, fin=630, con_salida=False):
    """Resultado en R: stop por toque, objetivo k R; si una vela toca los dos, cuenta stop; sale a 'fin' al precio.
    con_salida=True devuelve (R, minuto de salida) para no abrir otra operación antes de cerrar la anterior."""
    R = abs(ent - stop)
    if R <= ent * 0.0003: return None
    obj = ent + k * R if up else ent - k * R; ult = ent
    out = lambda r, m: (r, m) if con_salida else r
    for m in range(m0, fin, paso):
        b = M.get(m)
        if not b: continue
        if (b[2] <= stop) if up else (b[1] >= stop): return out(-1.0, m)
        if (b[1] >= obj) if up else (b[2] <= obj): return out(float(k), m)
        ult = b[3]
    return out(((ult - ent) if up else (ent - ult)) / R, fin)


# ---------------------------------------------------------------- recetas
def senales_ruptura_premercado(M, rec, tk=None):
    pre = [b for m, b in M.items() if 240 <= m < 570]
    if len(pre) < 20 or 570 not in M: return []
    pmh, pml = max(b[1] for b in pre), min(b[2] for b in pre)
    for m in range(570, rec.get("hasta", 585), 5):
        b = M.get(m)
        if not b: continue
        rng = [M[x] for x in range(570, m + 5, 5) if x in M]; hi, lo = max(x[1] for x in rng), min(x[2] for x in rng)
        nivel = (rec.get("stops") or {}).get(tk, rec.get("stop")) == "nivel"
        if b[3] > pmh: return [(m + 5, True, b[3], pmh if nivel else lo)]
        if b[3] < pml: return [(m + 5, False, b[3], pml if nivel else hi)]
    return []


def senales_orb5(M, rec, tk=None):
    b = M.get(570)
    if not b or b[1] == b[2] or abs(b[3] - b[0]) / (b[1] - b[2]) < 0.1: return []
    up = b[3] > b[0]; e = M.get(575, (b[3],))[0]
    return [(575, up, e, b[2] if up else b[1])]


# ---------------------------------------------------------------- recetas genéricas (banco v2)
RECETA_GENERICA_DOC = """Receta "generica" (JSON). Solo estos campos:
  tipo: "generica" · nombre: minúsculas_con_guion_bajo (3–40) · descripcion: texto · fuente: URL https
  velas: 1 o 5 (minutos) · ventana: ["HH:MM","HH:MM"] hora ET de APERTURA de la vela de señal, entre 09:30 y 15:30
  direccion: "ambas" | "call" | "put"
  condiciones_call / condiciones_put: lista (1–6) de {"a": SERIE, "op": OP, "b": SERIE o número}; todas deben cumplirse
      al CIERRE de la vela de señal. OP: ">", "<", ">=", "<=", "cruza_arriba", "cruza_abajo"
  stop: {"tipo":"atr","k":0.5–3} (k × ATR14 de las velas) | {"tipo":"vela"} (otro extremo de la vela de señal)
        | {"tipo":"rango"} (mín./máx. desde 9:30 hasta la señal) | {"tipo":"pct","valor":0.1–2} (% del precio)
        | {"tipo":"nivel","call":SERIE,"put":SERIE} (debe quedar del lado correcto)
  objetivo: 0.5–5 (en R) · salida: "HH:MM" (salida por tiempo, ≤ 15:55) · max_dia: 1 o 2 · tks (opcional): lista de tickers
SERIES (de la vela de señal; "prev:SERIE" = la vela anterior):
  cierre, apertura, maximo, minimo, volumen, cuerpo (0–1 = |cierre−apertura| / rango), vwap,
  pm_alto, pm_bajo (premercado 4:00–9:29), ayer_alto, ayer_bajo, ayer_cierre, apertura_dia, alto_dia, bajo_dia (antes de esta vela),
  or5_alto, or5_bajo, or15_alto, or15_bajo, or30_alto, or30_bajo (rango de apertura; solo existe después de formarse),
  gap_pct, cambio_dia_pct (en %),
  ema:N, sma:N, rsi:N, atr:N, max:N, min:N (máx./mín. de las N velas ANTERIORES), vol_rel:N (volumen / media de las N anteriores),
  bb_sup:N:K, bb_inf:N:K, bb_med:N:K, bb_ancho:N:K (Bollinger; ancho en % del medio). N entre 2 y 200, K entre 0.5 y 4.
Entrada al cierre de la vela de señal; stop por toque; si una vela toca stop y objetivo, cuenta stop; costo fijo en R."""

import re as _re
OPS = (">", "<", ">=", "<=", "cruza_arriba", "cruza_abajo")
SIMPLES = {"cierre", "apertura", "maximo", "minimo", "volumen", "cuerpo", "vwap", "pm_alto", "pm_bajo", "ayer_alto", "ayer_bajo",
           "ayer_cierre", "apertura_dia", "alto_dia", "bajo_dia", "or5_alto", "or5_bajo", "or15_alto", "or15_bajo", "or30_alto",
           "or30_bajo", "gap_pct", "cambio_dia_pct"}
PARAM = {"ema": 1, "sma": 1, "rsi": 1, "atr": 1, "max": 1, "min": 1, "vol_rel": 1, "bb_sup": 2, "bb_inf": 2, "bb_med": 2, "bb_ancho": 2}
CAMPOS = {"tipo", "nombre", "descripcion", "fuente", "velas", "ventana", "direccion", "condiciones_call", "condiciones_put",
          "stop", "objetivo", "salida", "max_dia", "tks", "idea"}
SEPARACION_MIN = 30  # la 2.ª operación del día espera al menos esto tras cerrar la 1.ª


def _hm(s):
    if not isinstance(s, str) or not _re.fullmatch(r"\d{2}:\d{2}", s): return None
    h, m = int(s[:2]), int(s[3:]); return h * 60 + m if h < 24 and m < 60 else None


def _serie_ok(s):
    if isinstance(s, bool): return False
    if isinstance(s, (int, float)): return math.isfinite(s)
    if not isinstance(s, str): return False
    s = s[5:] if s.startswith("prev:") else s
    if s in SIMPLES: return True
    p = s.split(":")
    if p[0] not in PARAM or len(p) != PARAM[p[0]] + 1: return False
    try:
        n = int(p[1]); k = float(p[2]) if len(p) > 2 else 2.0
    except ValueError:
        return False
    return 2 <= n <= 200 and 0.5 <= k <= 4


def validar(rec):
    """Lista de errores (vacía = receta válida). Nada de la receta se ejecuta como código."""
    e = []
    if not isinstance(rec, dict): return ["la receta no es un objeto JSON"]
    if rec.get("tipo") != "generica": e.append('tipo debe ser "generica"')
    extra = set(rec) - CAMPOS
    if extra: e.append("campos no permitidos: " + ", ".join(sorted(extra)))
    if not _re.fullmatch(r"[a-z0-9_]{3,40}", str(rec.get("nombre", ""))): e.append("nombre: minúsculas, números y _ (3–40)")
    f = rec.get("fuente")
    if f is not None and not (isinstance(f, str) and f.startswith("https://") and len(f) < 400): e.append("fuente: URL https")
    if rec.get("velas") not in (1, 5): e.append("velas: 1 o 5")
    v = rec.get("ventana")
    if not (isinstance(v, list) and len(v) == 2 and _hm(v[0]) is not None and _hm(v[1]) is not None and 570 <= _hm(v[0]) <= _hm(v[1]) <= 930):
        e.append("ventana: [\"HH:MM\",\"HH:MM\"] entre 09:30 y 15:30")
    d = rec.get("direccion")
    if d not in ("ambas", "call", "put"): e.append("direccion: ambas, call o put")
    for lado in ("call", "put"):
        if d in (lado, "ambas"):
            C = rec.get("condiciones_" + lado)
            if not (isinstance(C, list) and 1 <= len(C) <= 6): e.append(f"condiciones_{lado}: lista de 1 a 6"); continue
            for i, c in enumerate(C):
                if not (isinstance(c, dict) and set(c) == {"a", "op", "b"} and c["op"] in OPS and isinstance(c["a"], str)
                        and _serie_ok(c["a"]) and _serie_ok(c["b"])):
                    e.append(f"condiciones_{lado}[{i}] inválida: {json.dumps(c, ensure_ascii=False)[:120]}")
    s = rec.get("stop")
    ok_stop = isinstance(s, dict) and (
        (s.get("tipo") == "atr" and set(s) == {"tipo", "k"} and isinstance(s["k"], (int, float)) and 0.5 <= s["k"] <= 3)
        or (s.get("tipo") in ("vela", "rango") and set(s) == {"tipo"})
        or (s.get("tipo") == "pct" and set(s) == {"tipo", "valor"} and isinstance(s["valor"], (int, float)) and 0.1 <= s["valor"] <= 2)
        or (s.get("tipo") == "nivel" and set(s) <= {"tipo", "call", "put"} and all(isinstance(s.get(x), str) and _serie_ok(s[x])
                                                                                  for x in ("call", "put") if d in (x, "ambas"))))
    if not ok_stop: e.append("stop inválido")
    o = rec.get("objetivo")
    if not (isinstance(o, (int, float)) and not isinstance(o, bool) and 0.5 <= o <= 5): e.append("objetivo: 0.5 a 5 R")
    sal = _hm(rec.get("salida"))
    if sal is None or sal > 955 or (isinstance(v, list) and _hm(v[1]) is not None and sal <= _hm(v[1])): e.append("salida: HH:MM después de la ventana y ≤ 15:55")
    if rec.get("max_dia", 1) not in (1, 2): e.append("max_dia: 1 o 2")
    t = rec.get("tks")
    if t is not None and not (isinstance(t, list) and t and all(x in TKS for x in t)): e.append("tks: solo tickers de " + ",".join(TKS))
    return e


class Velas:
    """Velas de sesión regular continuas de un ticker + datos de cada día (premercado, ayer, rango de apertura)."""

    def __init__(self, tk, resol):
        self.paso = resol; self.b = []; self.dia = {}; self.cache = {}
        minimo = 200 if resol == 1 else 40; ayer = None
        for d, M in dias(tk, resol).items():
            rth = [(m, M[m]) for m in sorted(M) if 570 <= m < 960]
            if len(rth) < minimo: continue
            pre = [M[m] for m in M if 240 <= m < 570]
            info = {"M": M, "pm_alto": max(x[1] for x in pre) if len(pre) >= 20 // resol else None,
                    "pm_bajo": min(x[2] for x in pre) if len(pre) >= 20 // resol else None,
                    "apertura_dia": rth[0][1][0], "ayer_alto": ayer and ayer[0], "ayer_bajo": ayer and ayer[1], "ayer_cierre": ayer and ayer[2]}
            for n in (5, 15, 30):
                xs = [b for m, b in rth if m < 570 + n]
                info[f"or{n}"] = (max(x[1] for x in xs), min(x[2] for x in xs), 570 + n) if xs else None
            i0 = len(self.b); vw_pv = vw_v = 0.0; hi = lo = None
            for m, (o, h, l, c, v) in rth:
                vw_pv += (h + l + c) / 3 * v; vw_v += v
                self.b.append({"d": d, "m": m, "o": o, "h": h, "l": l, "c": c, "v": v, "vwap": vw_pv / vw_v if vw_v else None,
                               "alto_dia": hi, "bajo_dia": lo})
                hi = h if hi is None else max(hi, h); lo = l if lo is None else min(lo, l)
            info["i"] = (i0, len(self.b)); self.dia[d] = info
            ayer = (max(b[1][1] for b in rth), min(b[1][2] for b in rth), rth[-1][1][3])

    def _lista(self, nombre):
        if nombre in self.cache: return self.cache[nombre]
        p = nombre.split(":"); f = p[0]; n = int(p[1]); k = float(p[2]) if len(p) > 2 else 2.0
        c = [x["c"] for x in self.b]; out = [None] * len(c)
        if f == "ema":
            a = 2 / (n + 1); e = None
            for i, x in enumerate(c): e = x if e is None else e + a * (x - e); out[i] = e if i >= n - 1 else None
        elif f in ("sma", "bb_sup", "bb_inf", "bb_med", "bb_ancho"):
            for i in range(n - 1, len(c)):
                w = c[i - n + 1:i + 1]; mu = sum(w) / n; sd = (sum((x - mu) ** 2 for x in w) / n) ** 0.5
                out[i] = {"sma": mu, "bb_med": mu, "bb_sup": mu + k * sd, "bb_inf": mu - k * sd, "bb_ancho": 2 * k * sd / mu * 100 if mu else None}[f]
        elif f == "rsi":
            g = p_ = None
            for i in range(1, len(c)):
                d = c[i] - c[i - 1]; up, dn = max(d, 0), max(-d, 0)
                if i <= n: g = (g or 0) + up / n; p_ = (p_ or 0) + dn / n
                else: g = (g * (n - 1) + up) / n; p_ = (p_ * (n - 1) + dn) / n
                if i >= n: out[i] = 100.0 if p_ == 0 else 100 - 100 / (1 + g / p_)
        elif f == "atr":
            a = None
            for i, x in enumerate(self.b):
                tr = x["h"] - x["l"] if i == 0 else max(x["h"] - x["l"], abs(x["h"] - c[i - 1]), abs(x["l"] - c[i - 1]))
                a = tr if a is None else (a * (n - 1) + tr) / n; out[i] = a if i >= n - 1 else None
        elif f in ("max", "min", "vol_rel"):
            for i in range(n, len(c)):
                w = self.b[i - n:i]
                if f == "max": out[i] = max(x["h"] for x in w)
                elif f == "min": out[i] = min(x["l"] for x in w)
                else:
                    mv = sum(x["v"] for x in w) / n; out[i] = self.b[i]["v"] / mv if mv else None
        self.cache[nombre] = out
        return out

    def val(self, s, i):
        if isinstance(s, (int, float)): return float(s)
        if s.startswith("prev:"): s, i = s[5:], i - 1
        if i < 0: return None
        x = self.b[i]
        if s in ("cierre", "apertura", "maximo", "minimo", "volumen"): return x[{"cierre": "c", "apertura": "o", "maximo": "h", "minimo": "l", "volumen": "v"}[s]]
        if s in ("vwap", "alto_dia", "bajo_dia"): return x[s]
        if s == "cuerpo": return abs(x["c"] - x["o"]) / (x["h"] - x["l"]) if x["h"] > x["l"] else 0.0
        D = self.dia[x["d"]]
        if s in ("pm_alto", "pm_bajo", "ayer_alto", "ayer_bajo", "ayer_cierre", "apertura_dia"): return D[s]
        if s.startswith("or"):
            n, lado = s[2:].split("_"); r = D["or" + n]
            return None if not r or x["m"] < r[2] else (r[0] if lado == "alto" else r[1])  # solo cuando ya se formó
        if s == "gap_pct": return (D["apertura_dia"] / D["ayer_cierre"] - 1) * 100 if D["ayer_cierre"] else None
        if s == "cambio_dia_pct": return (x["c"] / D["apertura_dia"] - 1) * 100
        return self._lista(s)[i]


def _cumple(V, conds, i):
    for c in conds:
        a, b = V.val(c["a"], i), V.val(c["b"], i)
        if a is None or b is None: return False
        op = c["op"]
        if op in ("cruza_arriba", "cruza_abajo"):
            a0, b0 = V.val(c["a"], i - 1), V.val(c["b"], i - 1)
            if a0 is None or b0 is None or V.b[i - 1]["d"] != V.b[i]["d"]: return False
            if not ((a0 <= b0 and a > b) if op == "cruza_arriba" else (a0 >= b0 and a < b)): return False
        elif not {">": a > b, "<": a < b, ">=": a >= b, "<=": a <= b}[op]:
            return False
    return True


def _stop(V, rec, i, up):
    s = rec["stop"]; x = V.b[i]; c = x["c"]
    if s["tipo"] == "atr":
        a = V.val("atr:14", i); return None if a is None else (c - s["k"] * a if up else c + s["k"] * a)
    if s["tipo"] == "vela": return x["l"] if up else x["h"]
    if s["tipo"] == "pct": return c * (1 - s["valor"] / 100) if up else c * (1 + s["valor"] / 100)
    if s["tipo"] == "rango":
        i0 = V.dia[x["d"]]["i"][0]; w = V.b[i0:i + 1]
        return min(y["l"] for y in w) if up else max(y["h"] for y in w)
    st_ = V.val(s["call" if up else "put"], i)
    return st_ if st_ is not None and ((st_ < c) if up else (st_ > c)) else None


_VELAS = {}


def limpiar_cache():
    """El servicio corre días seguidos: antes de cada prueba se vuelven a leer las velas."""
    _VELAS.clear()


def ops_generica(rec, tk):
    """Operaciones de una receta genérica en un ticker (cada una con su resultado al azar para comparar)."""
    clave = (tk, rec["velas"])
    if clave not in _VELAS: _VELAS[clave] = Velas(tk, rec["velas"])
    V = _VELAS[clave]; paso = rec["velas"]; w0, w1 = _hm(rec["ventana"][0]), _hm(rec["ventana"][1]); fin = _hm(rec["salida"])
    k = rec["objetivo"]; lados = [l for l in ("call", "put") if rec["direccion"] in (l, "ambas")]; ops = []
    for d, D in V.dia.items():
        hechas, libre = 0, 0
        for i in range(*D["i"]):
            m = V.b[i]["m"]
            if m < w0 or m < libre: continue
            if m > w1 or hechas >= rec.get("max_dia", 1): break
            si = [l for l in lados if _cumple(V, rec["condiciones_" + l], i)]
            if len(si) != 1: continue
            up = si[0] == "call"; ent = V.b[i]["c"]; stop = _stop(V, rec, i, up)
            if stop is None: continue
            res = simular(D["M"], m + paso, paso, up, ent, stop, k, fin, con_salida=True)
            if res is None: continue
            r, m_sal = res
            rnd = random.Random(semilla(tk, d, m)).random() < 0.5
            ra = simular(D["M"], m + paso, paso, rnd, ent, stop if rnd == up else ent + (ent - stop), k, fin)
            ops.append({"tk": tk, "dia": str(d), "r": r - COSTO_R, "azar": (ra - COSTO_R) if ra is not None else None, "lado": si[0]})
            hechas += 1; libre = m_sal + SEPARACION_MIN
    return ops


TIPOS = {"ruptura_premercado": senales_ruptura_premercado, "orb5": senales_orb5}

RECETAS = {
    "premercado_rango": {"tipo": "ruptura_premercado", "stop": "rango", "objetivo": 1, "fin": 630,
                         "descripcion": "Ruptura del máx./mín. del premercado con vela de 5 min (9:30–9:45); stop al otro lado del rango desde 9:30"},
    "premercado_nivel": {"tipo": "ruptura_premercado", "stop": "nivel", "objetivo": 1, "fin": 630,
                         "descripcion": "Igual, con stop en el nivel del premercado"},
    "premercado_motor": {"tipo": "ruptura_premercado", "objetivo": 1, "fin": 630, "tks": ["SPY", "IWM", "MSFT", "AMD", "GOOGL", "QQQ", "PLTR"],
                         "stops": {"SPY": "rango", "IWM": "rango", "MSFT": "rango", "AMD": "rango", "GOOGL": "rango", "QQQ": "nivel", "PLTR": "nivel"},
                         "descripcion": "La regla del motor (pm-gatillo v1): 7 tickers, cada uno con su stop. OJO: los tickers se eligieron con estos mismos datos"},
    "orb5": {"tipo": "orb5", "objetivo": 1, "fin": 630,
             "descripcion": "Dirección de la vela 9:30–9:35; entra 9:35; stop al otro lado de esa vela (Zarattini y otros)"},
}


# ---------------------------------------------------------------- examen
def probar(nombre, rec=None, tks=None, desde=None, solo_ops=False):
    """desde='YYYY-MM-DD': solo días posteriores (observación en papel). solo_ops=True devuelve las operaciones sin examen."""
    rec = rec or RECETAS[nombre]; tks = tks or rec.get("tks") or TKS
    if rec["tipo"] == "generica":
        ops = [o for tk in tks for o in ops_generica(rec, tk) if not desde or o["dia"] > desde]
        return ops if solo_ops else examen(nombre, rec, ops)
    f = TIPOS[rec["tipo"]]; ops = []
    for tk in tks:
        for dia, M in dias(tk, 5).items():
            if desde and str(dia) <= desde: continue
            for m0, up, ent, stop in f(M, rec, tk):
                r = simular(M, m0, 5, up, ent, stop, rec.get("objetivo", 1), rec.get("fin", 630))
                if r is None: continue
                rnd = random.Random(semilla(tk, dia)).random() < 0.5
                ra = simular(M, m0, 5, rnd, ent, ent + (ent - stop) * (1 if rnd != up else -1) if rnd != up else stop, rec.get("objetivo", 1), rec.get("fin", 630))
                ops.append({"tk": tk, "dia": str(dia), "r": r - COSTO_R, "azar": (ra - COSTO_R) if ra is not None else None})
    return ops if solo_ops else examen(nombre, rec, ops)


def r_sin_mejores_dias(ops, k=N_MEJORES_DIAS):
    """R medio al quitar los k días con más R total; None si no quedan operaciones."""
    por_dia = defaultdict(float)
    for o in ops: por_dia[o["dia"]] += o["r"]
    mejores = set(sorted(por_dia, key=por_dia.get, reverse=True)[:k])
    resto = [o["r"] for o in ops if o["dia"] not in mejores]
    return round(st.mean(resto), 3) if resto else None


def examen(nombre, rec, ops):
    out = {"nombre": nombre, "descripcion": rec.get("descripcion", ""), "n": len(ops), "costo_R": COSTO_R}
    if len(ops) < N_MIN:
        out.update(veredicto="POCOS DATOS", motivo=f"{len(ops)} casos (mínimo {N_MIN})"); return out
    dias_ = sorted({o["dia"] for o in ops}); mitad = dias_[len(dias_) // 2]; corte = dias_[int(len(dias_) * 0.7)]
    med = lambda L: round(st.mean(o["r"] for o in L), 3) if L else None
    a, b = [o for o in ops if o["dia"] < mitad], [o for o in ops if o["dia"] >= mitad]
    nuevos = [o for o in ops if o["dia"] >= corte]; az = [o["azar"] for o in ops if o["azar"] is not None]
    out.update(dias=len(dias_), r_medio=med(ops), gana=round(sum(o["r"] > 0 for o in ops) / len(ops), 3), mitad1=med(a), mitad2=med(b),
               nuevos=med(nuevos), sin_mejores=r_sin_mejores_dias(ops), azar=round(st.mean(az), 3) if az else None,
               por_ticker={tk: {"n": len(L), "r": med(L)} for tk in TKS if (L := [o for o in ops if o["tk"] == tk])})
    pasa = out["r_medio"] > 0 and out["mitad1"] > 0 and out["mitad2"] > 0 and (out["nuevos"] or 0) > 0 and (out["azar"] is None or out["r_medio"] > out["azar"]) \
        and (out["sin_mejores"] or 0) > 0
    out["veredicto"] = "PASA" if pasa else "NO PASA"
    out["motivo"] = "positiva en las dos mitades, en días nuevos, sin sus 3 mejores días y mejor que el azar, con costo" if pasa else \
        "; ".join(x for x in ["R medio ≤ 0" if out["r_medio"] <= 0 else "", "1ª mitad ≤ 0" if out["mitad1"] <= 0 else "",
                              "2ª mitad ≤ 0" if out["mitad2"] <= 0 else "", "días nuevos ≤ 0" if (out["nuevos"] or 0) <= 0 else "",
                              f"sin sus {N_MEJORES_DIAS} mejores días ≤ 0" if (out["sin_mejores"] or 0) <= 0 else "",
                              "no le gana al azar" if out["azar"] is not None and out["r_medio"] <= out["azar"] else ""] if x)
    return out


def imprimir(r):
    print(f"\n=== {r['nombre']} · {r['veredicto']} ===\n  {r['descripcion']}\n  {r['motivo']}")
    if "r_medio" in r:
        print(f"  n={r['n']} · {r['dias']} días · R medio (con costo {r['costo_R']}R) {r['r_medio']:+.3f} · gana {r['gana']:.0%} · "
              f"mitades {r['mitad1']:+.3f} / {r['mitad2']:+.3f} · días nuevos {r['nuevos']:+.3f} · azar {r['azar']:+.3f} · "
              f"sin {N_MEJORES_DIAS} mejores días {r['sin_mejores'] if r['sin_mejores'] is not None else '—'}")
        for tk, v in sorted(r["por_ticker"].items(), key=lambda x: -x[1]["r"]):
            print(f"    {tk:<6} n={v['n']:>3} R {v['r']:+.3f}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] == "--listar":
        for k, v in RECETAS.items(): print(f"{k:<20} {v['descripcion']}")
    elif a[0] == "--probar" and len(a) > 1:
        imprimir(probar(a[1]))
    elif a[0] == "--json" and len(a) > 1:
        rec = json.loads(a[1]); err = validar(rec)
        print("receta inválida:\n  " + "\n  ".join(err)) if err else imprimir(probar(rec["nombre"], rec))
    elif a[0] == "--todas":
        res = [probar(k) for k in RECETAS]
        for r in res: imprimir(r)
        if len(a) > 1: json.dump(res, open(a[1], "w"), ensure_ascii=False, indent=1)
