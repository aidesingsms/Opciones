#!/usr/bin/env python3
"""narrador-opciones v1 — servicio de solo lectura para la página Narrador Opciones.

Lee (sin escribir) las bases del motor (precios), cadena (GEX + cinta), registro (gatillos) y contexto (VIX),
guarda su propio archivo de velas de 1 min, GEX, flujo y VIX (para no depender de la retención de cada servicio)
y cada noche calibra el veredicto CALL/PUT por horizonte (5m, 15m, 1h, 4h) con regresión logística.

El modelo con GEX/flujo/VIX/gatillos solo se activa para un horizonte si, validado día por día (cada día se predice
con un modelo entrenado sin ese día), mejora al modelo base del Narrador. Si no, la página usa el base calibrado.

API (prefijo /oficina/narrador-opciones):
  GET /                     página
  GET /api/modelo           coeficientes, validación y tablas de acierto por horizonte
  GET /api/contexto?tk=SPY  GEX actual, flujo de 15 min, VIX, gatillos del ticker
  GET /api/grandes?desde=ms  opciones grandes de la cinta (prima >= 100 mil por defecto)
  GET /api/salud
No envía órdenes. No toca motor, Vigía, cadena ni registro.
"""
import json
import math
import os
import random
import sqlite3
import threading
import time
import traceback
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from zoneinfo import ZoneInfo

VERSION = "narrador-opciones v1"
ET = ZoneInfo("America/New_York")
PUERTO = int(os.environ.get("PUERTO", "8650"))
BOT_DB = os.environ.get("BOT_DB", "/fuentes/bot/bot.db")
CADENA_DB = os.environ.get("CADENA_DB", "/fuentes/cadena/cadena.db")
REGISTRO_DB = os.environ.get("REGISTRO_DB", "/fuentes/registro/registro.db")
CONTEXTO_DB = os.environ.get("CONTEXTO_DB", "/fuentes/contexto/contexto.db")
NOTICIAS_DB = os.environ.get("NOTICIAS_DB", "/fuentes/noticias/noticias.db")
CADENA_URL = os.environ.get("CADENA_URL", "http://cadena:8300")
DB = os.environ.get("NO_DB", "/datos/narrador_opciones.db")
HTML = os.environ.get("NO_HTML", os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html"))
PREFIJO = "/oficina/narrador-opciones"

HORIZONTES = (5, 15, 60, 240)
PASO = {5: 1, 15: 1, 60: 2, 240: 6}            # cada cuántos minutos se toma una muestra dentro de la ventana
FEATURES = ["L", "Lf", "gexreg", "Lreg", "cw", "pw", "dev", "flow", "vixL", "gat"]
L2 = 5.0                                         # regularización: empuja hacia el modelo base (L=1, resto 0)
MAX_MUESTRAS = 9000                              # por horizonte, para la validación (Python puro)
MIN_DIAS_MODELO = 8                              # días mínimos para considerar el modelo con contexto
MEJORA_MIN = 0.005                               # 0.5 % menos log-loss que el base, fuera de muestra
SIG_MIN = 0.00025
NYSE_CERRADO = {"2026-11-26", "2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
                "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24"}
NYSE_CORTO = {"2026-11-27", "2026-12-24", "2027-11-26"}

LOCK = threading.Lock()
ESTADO = {"inicio": time.time(), "modelo": None, "entrenando": False, "ultimo_archivo": None, "errores": []}


def log(*a):
    print(datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def error(msg):
    log("ERROR", msg)
    with LOCK:
        ESTADO["errores"] = (ESTADO["errores"] + [f"{datetime.now(ET):%H:%M} {msg}"])[-10:]


# ---------------------------------------------------------------- bases
def ro(path):
    """Abre una base ajena en solo lectura."""
    if not os.path.exists(path):
        return None
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    c.execute("PRAGMA busy_timeout=10000")
    return c


def propia():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB, timeout=30)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
      CREATE TABLE IF NOT EXISTS barras(tk TEXT, t INTEGER, o REAL, h REAL, l REAL, c REAL, PRIMARY KEY(tk, t));
      CREATE TABLE IF NOT EXISTS gex(ts INTEGER, tk TEXT, spot REAL, gex_oi REAL, call_wall REAL, put_wall REAL,
                                     max_gamma REAL, zero_gamma REAL, PRIMARY KEY(ts, tk));
      CREATE TABLE IF NOT EXISTS flujo(tk TEXT, m INTEGER, neto REAL, PRIMARY KEY(tk, m));
      CREATE TABLE IF NOT EXISTS vix(ts INTEGER PRIMARY KEY, vix REAL);
      CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
      CREATE TABLE IF NOT EXISTS barras_v(tk TEXT, t INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, PRIMARY KEY(tk, t));
    """)
    return c


def kv_get(db, k, d=None):
    r = db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return json.loads(r[0]) if r else d


def kv_set(db, k, v):
    db.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (k, json.dumps(v)))


# ---------------------------------------------------------------- sesión
def info_dia(d):
    """d: 'YYYY-MM-DD' -> minutos de cierre (desde medianoche ET) o None si no hay sesión."""
    dt = datetime.strptime(d, "%Y-%m-%d")
    if dt.weekday() >= 5 or d in NYSE_CERRADO:
        return None
    return 780 if d in NYSE_CORTO else 960


def et_de_ms(ms):
    return datetime.fromtimestamp(ms / 1000, ET)


# ---------------------------------------------------------------- archivo propio
def archivar():
    """Copia lo nuevo de las bases ajenas a la propia: velas 1m (RTH), GEX (vencimiento más cercano), flujo por minuto, VIX."""
    db = propia()
    try:
        # velas de 1 min desde los precios del motor (muestras cada ~20 s)
        b = ro(BOT_DB)
        if b:
            desde = kv_get(db, "precios_ts", 0)
            desde = max(0, desde - 180000)                    # re-armar los últimos minutos
            filas = b.execute("SELECT ticker, ts, precio FROM precios WHERE ts>=? ORDER BY ts", (desde,)).fetchall()
            b.close()
            velas, ult = {}, desde
            for tk, ts, p in filas:
                if not p or p <= 0:
                    continue
                ult = max(ult, ts)
                e = et_de_ms(ts)
                d = e.strftime("%Y-%m-%d")
                cierre = info_dia(d)
                mn = e.hour * 60 + e.minute
                if cierre is None or mn < 570 or mn >= cierre:
                    continue
                k = (tk, ts // 60000 * 60000)
                v = velas.get(k)
                if v is None:
                    velas[k] = [p, p, p, p]
                else:
                    v[1] = max(v[1], p); v[2] = min(v[2], p); v[3] = p
            if velas:
                # si la vela ya existía (otro lote), se combina
                for (tk, t), v in velas.items():
                    r = db.execute("SELECT o,h,l,c FROM barras WHERE tk=? AND t=?", (tk, t)).fetchone()
                    if r and desde > 0:
                        v = [r[0], max(r[1], v[1]), min(r[2], v[2]), v[3]]
                    db.execute("INSERT OR REPLACE INTO barras VALUES(?,?,?,?,?,?)", (tk, t, *v))
            kv_set(db, "precios_ts", ult)
        # GEX: por snapshot, el vencimiento más cercano
        c = ro(CADENA_DB)
        if c:
            dg = kv_get(db, "gex_ts", 0)
            rows = c.execute("""SELECT ts, ticker, vencimiento, spot, gex_oi, call_wall, put_wall, max_gamma, zero_gamma
                                FROM gex_historia WHERE ts>? ORDER BY ts, ticker, vencimiento""", (dg,)).fetchall()
            vistos = set()
            for ts, tk, ven, spot, goi, cw, pw, mg, zg in rows:
                if (ts, tk) in vistos:
                    continue
                vistos.add((ts, tk))
                db.execute("INSERT OR REPLACE INTO gex VALUES(?,?,?,?,?,?,?,?)", (ts, tk, spot, goi, cw, pw, mg, zg))
                dg = max(dg, ts)
            kv_set(db, "gex_ts", dg)
            # flujo neto alcista por minuto (CALL_B - CALL_S + PUT_S - PUT_B), últimos minutos se rehacen
            dm = max(0, kv_get(db, "flujo_m", 0) - 120000)
            q = c.execute("""SELECT ticker, (ts/60000)*60000 m,
                               SUM(CASE WHEN tipo='CALL' AND lado='B' THEN prima WHEN tipo='CALL' AND lado='S' THEN -prima
                                        WHEN tipo='PUT' AND lado='S' THEN prima WHEN tipo='PUT' AND lado='B' THEN -prima ELSE 0 END)
                             FROM cinta WHERE ts>=? GROUP BY 1,2""", (dm,)).fetchall()
            for tk, m, n in q:
                db.execute("INSERT OR REPLACE INTO flujo VALUES(?,?,?)", (tk, m, n or 0))
                dm = max(dm, m)
            kv_set(db, "flujo_m", dm)
            c.close()
        x = ro(CONTEXTO_DB)
        if x:
            dv = kv_get(db, "vix_ts", 0)
            for ts, v in x.execute("SELECT ts, vix FROM vix WHERE ts>? AND vix IS NOT NULL ORDER BY ts", (dv,)).fetchall():
                db.execute("INSERT OR REPLACE INTO vix VALUES(?,?)", (ts, v)); dv = max(dv, ts)
            kv_set(db, "vix_ts", dv)
            x.close()
        db.commit()
        with LOCK:
            ESTADO["ultimo_archivo"] = time.time()
    finally:
        db.close()


# guia-retesteo v1: velas de 1 min CON volumen (Webull vía servicio datos), una vez al día tras el cierre, para los estudios
DATOS_URL = os.environ.get("DATOS_URL", "http://datos:8000/tool")
TKS_VOL = ["SPY", "QQQ", "IWM", "TSLA", "NVDA", "SPCX", "AAPL", "AMZN", "GOOGL", "MSFT", "META", "AMD", "MRVL", "MSTR", "PLTR", "MU"]


def archivar_volumen():
    db = propia()
    try:
        hoy = datetime.now(ET).strftime("%Y-%m-%d")
        if kv_get(db, "vol_dia") == hoy + "+pre":
            return
        n = 0
        for tk in TKS_VOL:
            cuerpo = json.dumps({"tool": "get_stock_bars", "args": {"symbols": [tk], "category": "US_STOCK", "timespan": "M1",
                                                                   "count": 1000, "trading_sessions": "PRE,RTH"}}).encode()  # bodega v1: también premercado
            req = urllib.request.Request(DATOS_URL, data=cuerpo, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.loads(r.read())
            res = ((d.get("data") or {}).get("result") or []) if isinstance(d.get("data"), dict) else (d.get("data") or [])
            for x in res:
                if x.get("symbol") != tk:
                    continue
                for b in x.get("result") or []:
                    t = int(datetime.fromisoformat(b["time"].replace("+0000", "+00:00")).timestamp() * 1000)
                    db.execute("INSERT OR REPLACE INTO barras_v VALUES(?,?,?,?,?,?,?)",
                               (tk, t, float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"]), float(b["volume"])))
                    n += 1
            time.sleep(1)
        kv_set(db, "vol_dia", hoy + "+pre")
        db.commit()
        log(f"volumen archivado: {n} velas")
    finally:
        db.close()


# ---------------------------------------------------------------- matemáticas
def Phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def logit(p):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def sigm(z):
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    e = math.exp(z)
    return e / (1 + e)


def resolver(A, b):
    n = len(b)
    M = [A[i][:] + [b[i]] for i in range(n)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i]))
        M[i], M[p] = M[p], M[i]
        piv = M[i][i] or 1e-12
        for r in range(n):
            if r != i and M[r][i]:
                f = M[r][i] / piv
                Mr, Mi = M[r], M[i]
                for c in range(i, n + 1):
                    Mr[c] -= f * Mi[c]
    return [M[i][n] / (M[i][i] or 1e-12) for i in range(n)]


def ajustar(X, y, iters=7):
    """Regresión logística (Newton) con prior en el modelo base: w = [b0, L=1, resto 0]."""
    k = len(X[0]) + 1
    prior = [0.0, 1.0] + [0.0] * (k - 2)
    w = prior[:]
    for _ in range(iters):
        g = [L2 * (w[j] - prior[j]) if j else 0.0 for j in range(k)]
        H = [[0.0] * k for _ in range(k)]
        for j in range(1, k):
            H[j][j] = L2
        for xi, yi in zip(X, y):
            v = (1.0,) + tuple(xi)
            z = sum(a * b for a, b in zip(w, v))
            p = sigm(z)
            r = p - yi
            W = p * (1 - p)
            for a in range(k):
                va = v[a]
                if va == 0:
                    continue
                g[a] += r * va
                Wa = W * va
                Ha = H[a]
                for c in range(a, k):
                    Ha[c] += Wa * v[c]
        for a in range(k):
            for c in range(a):
                H[a][c] = H[c][a]
        d = resolver(H, g)
        w = [a - b for a, b in zip(w, d)]
    return w


def predecir(w, x):
    return sigm(w[0] + sum(a * b for a, b in zip(w[1:], x)))


def ll(ps, ys):
    s = 0.0
    for p, y in zip(ps, ys):
        p = min(max(p, 1e-6), 1 - 1e-6)
        s -= math.log(p) if y else math.log(1 - p)
    return s / max(1, len(ys))


# ---------------------------------------------------------------- features (iguales en la página)
def features(L, f, px, gx, dev, flow, vix, gat):
    """gx: dict con call_wall, put_wall, zero_gamma o None. Mismo cálculo que fx() en index.html."""
    gexreg = cw = pw = 0.0
    if gx and gx.get("zero_gamma"):
        gexreg = 1.0 if px > gx["zero_gamma"] else -1.0
    if gx and gx.get("call_wall"):
        d = (gx["call_wall"] - px) / px * 100
        cw = math.exp(-abs(d) / 0.3) * (1 if d > 0 else -1 if d < 0 else 0)
    if gx and gx.get("put_wall"):
        d = (px - gx["put_wall"]) / px * 100
        pw = math.exp(-abs(d) / 0.3) * (1 if d > 0 else -1 if d < 0 else 0)
    vixL = ((vix - 20) / 5 * L) if vix else 0.0
    return [L, L * f, gexreg, L * gexreg, cw, pw, max(-4, min(4, dev)), max(-4, min(4, flow)), vixL, gat]


# ---------------------------------------------------------------- muestras históricas
def cargar_historia(db):
    barras = {}
    for tk, t, o, h, l, c in db.execute("SELECT tk,t,o,h,l,c FROM barras ORDER BY tk,t"):
        barras.setdefault(tk, []).append((t, o, h, l, c))
    gex = {}
    for ts, tk, cw, pw, zg in db.execute("SELECT ts,tk,call_wall,put_wall,zero_gamma FROM gex ORDER BY ts"):
        gex.setdefault(tk, []).append((ts * 1000, {"call_wall": cw, "put_wall": pw, "zero_gamma": zg}))
    flujo = {}
    for tk, m, n in db.execute("SELECT tk,m,neto FROM flujo ORDER BY tk,m"):
        flujo.setdefault(tk, {})[m] = n
    vix = [(ts * 1000, v) for ts, v in db.execute("SELECT ts,vix FROM vix ORDER BY ts")]
    gat = {}
    r = ro(REGISTRO_DB)
    if r:
        for ts, tk, d in r.execute("SELECT ts, ticker, direccion FROM gatillos"):
            try:
                ms = int(datetime.fromisoformat(ts).timestamp() * 1000)
            except Exception:
                continue
            gat.setdefault(tk, []).append((ms, 1 if d == "CALL" else -1))
        r.close()
    for v in gat.values():
        v.sort()
    return barras, gex, flujo, vix, gat


class AsOf:
    """Último valor con ts <= t (y no más viejo que tol)."""
    def __init__(self, serie, tol):
        self.s, self.tol, self.i = serie, tol, 0

    def en(self, t):
        s = self.s
        while self.i + 1 < len(s) and s[self.i + 1][0] <= t:
            self.i += 1
        if s and s[self.i][0] <= t and t - s[self.i][0] <= self.tol:
            return s[self.i][1]
        return None


def escala_flujo(fl):
    """Mediana del |flujo neto de 15 min| de un ticker (para normalizar)."""
    if not fl:
        return None
    ms = sorted(fl)
    vals, ventana, suma, j = [], [], 0.0, 0
    for m in ms:
        suma += fl[m]
        while ms[j] <= m - 15 * 60000:
            suma -= fl[ms[j]]; j += 1
        if suma:
            vals.append(abs(suma))
    if len(vals) < 60:
        return None
    vals.sort()
    return vals[len(vals) // 2]


def flujo15(fl, t, esc):
    if not fl or not esc:
        return 0.0
    s = 0.0
    m = t // 60000 * 60000
    for k in range(15):
        s += fl.get(m - k * 60000, 0.0)
    return max(-4.0, min(4.0, s / esc))


def muestras(barras, gex, flujo, vix, gat, escalas):
    """Por horizonte: lista de (dia, tk, x, y, p0, f). Igual que la página: ventanas alineadas a las 9:30."""
    out = {H: [] for H in HORIZONTES}
    for tk, B in barras.items():
        porDia = {}
        for t, o, h, l, c in B:
            porDia.setdefault(et_de_ms(t).strftime("%Y-%m-%d"), []).append((t, o, h, l, c))
        gA = AsOf(gex.get(tk, []), 20 * 60000)
        vA = AsOf(vix, 6 * 3600 * 1000)
        gt = gat.get(tk, [])
        fl, esc = flujo.get(tk), escalas.get(tk)
        for d, bs in sorted(porDia.items()):
            cierre = info_dia(d)
            if cierre is None or len(bs) < 60:
                continue
            ini = int(datetime.strptime(d, "%Y-%m-%d").replace(hour=9, minute=30, tzinfo=ET).timestamp() * 1000)
            nmin = cierre - 570
            O, C = [None] * nmin, [None] * nmin
            for t, o, h, l, c in bs:
                k = (t - ini) // 60000
                if 0 <= k < nmin:
                    O[k], C[k] = o, c
            ult = None                                      # rellenar huecos con el último cierre
            for k in range(nmin):
                if C[k] is None:
                    if ult is None:
                        continue
                    O[k] = C[k] = ult
                ult = C[k]
            if sum(1 for c in C if c is not None) < nmin * 0.7:
                continue
            sig, suma, n = [None] * nmin, 0.0, 0
            lr = [0.0] * nmin
            for k in range(1, nmin):
                if C[k] and C[k - 1]:
                    lr[k] = math.log(C[k] / C[k - 1])
            for k in range(nmin):
                if C[k] is None:
                    continue
                w = [lr[j] for j in range(max(1, k - 29), k + 1) if C[j] and C[j - 1]]
                if len(w) >= 10:
                    m = sum(w) / len(w)
                    sig[k] = max(SIG_MIN, math.sqrt(sum((x - m) ** 2 for x in w) / (len(w) - 1)))
                n += 1; suma += C[k]
            prom = []
            s2, n2 = 0.0, 0
            for k in range(nmin):
                if C[k] is not None:
                    s2 += C[k]; n2 += 1
                prom.append(s2 / n2 if n2 else None)
            gi = 0
            for H in HORIZONTES:
                for s in range(0, nmin, H):
                    Lw = min(H, nmin - s)
                    if Lw < min(H, 5):
                        continue
                    o0, cfin = O[s], C[s + Lw - 1]
                    if o0 is None or cfin is None or cfin == o0:
                        continue
                    y = 1 if cfin > o0 else 0
                    for k in range(1, Lw, PASO[H]):
                        j = s + k - 1                       # última vela cerrada dentro de la ventana
                        c = C[j]
                        if c is None or sig[j] is None:
                            continue
                        left = Lw - k
                        p0 = Phi(math.log(c / o0) / (sig[j] * math.sqrt(left)))
                        t = ini + (j + 1) * 60000
                        g = gA.en(t)
                        vx = vA.en(t)
                        gg = 0
                        while gi + 1 < len(gt) and gt[gi + 1][0] <= t:
                            gi += 1
                        if gt and gt[gi][0] <= t and t - gt[gi][0] <= 30 * 60000:
                            gg = gt[gi][1]
                        dev = (c - prom[j]) / (c * sig[j] * math.sqrt(60)) if prom[j] else 0.0
                        L = max(-7.0, min(7.0, logit(p0)))
                        x = features(L, k / Lw, c, g, dev, flujo15(fl, t, esc), vx, gg)
                        out[H].append((d, tk, x, y, p0, k / Lw))
                gi = 0
    return out


# ---------------------------------------------------------------- entrenamiento
BUCKETS = [(0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.001)]
FASES = [("temprana", 0, 0.35), ("media", 0.35, 0.7), ("final", 0.7, 1.01)]


def tabla(S):
    T = {}
    for fname, f0, f1 in FASES:
        fila = []
        for lo, hi in BUCKETS:
            sel = [(p, y) for (_, _, _, y, p, f) in S if f0 <= f < f1 and lo <= max(p, 1 - p) < hi]
            n = len(sel)
            ac = sum(1 for p, y in sel if (p >= 0.5) == (y == 1))
            fila.append({"desde": lo, "hasta": min(hi, 1), "n": n, "acierto": round(ac / n, 4) if n else None})
        T[fname] = fila
    return T


def entrenar():
    with LOCK:
        if ESTADO["entrenando"]:
            return
        ESTADO["entrenando"] = True
    t0 = time.time()
    try:
        try:
            os.nice(10)
        except Exception:
            pass
        db = propia()
        barras, gex, flujo, vix, gat = cargar_historia(db)
        escalas = {tk: escala_flujo(fl) for tk, fl in flujo.items()}
        S = muestras(barras, gex, flujo, vix, gat, escalas)
        dias = sorted({s[0] for H in S for s in S[H]})
        rnd = random.Random(7)
        res = {"version": VERSION, "entrenado": datetime.now(ET).strftime("%Y-%m-%d %H:%M"), "dias": len(dias),
               "desde": dias[0] if dias else None, "hasta": dias[-1] if dias else None, "features": FEATURES,
               "escala_flujo": escalas, "horizontes": {}}
        for H in HORIZONTES:
            A = S[H]
            info = {"muestras": len(A), "usa_modelo": False, "motivo": "", "coef": None, "tabla": tabla(A)}
            info["bloqueo"], info["bloqueo_ticker"] = bloqueos_ventanas(A, H)
            if len(A) < 500:
                info["motivo"] = "pocos datos"
                res["horizontes"][str(H)] = info
                continue
            ds = sorted({a[0] for a in A})
            B = A if len(A) <= MAX_MUESTRAS else rnd.sample(A, MAX_MUESTRAS)
            ps_b, ps_m, ys, temp = [], [], [], []
            folds = ds[-10:]
            for dd in folds:
                tr = [a for a in B if a[0] != dd]
                te = [a for a in B if a[0] == dd]
                if not te or len(tr) < 300:
                    continue
                w = ajustar([a[2] for a in tr], [a[3] for a in tr])
                for a in te:
                    ps_b.append(a[4]); ps_m.append(predecir(w, a[2])); ys.append(a[3]); temp.append(a[5] < 0.5)
            w = ajustar([a[2] for a in B], [a[3] for a in B])
            llb, llm = ll(ps_b, ys), ll(ps_m, ys)
            et = [i for i, t in enumerate(temp) if t]
            llbe = ll([ps_b[i] for i in et], [ys[i] for i in et])
            llme = ll([ps_m[i] for i in et], [ys[i] for i in et])
            info.update({"coef": [round(v, 5) for v in w], "ll_base": round(llb, 5), "ll_modelo": round(llm, 5),
                         "ll_base_temprana": round(llbe, 5), "ll_modelo_temprana": round(llme, 5),
                         "dias_validados": len(folds)})
            if len(ds) < MIN_DIAS_MODELO:
                info["motivo"] = f"solo {len(ds)} días; se necesitan {MIN_DIAS_MODELO} para validar el contexto"
            elif llm < llb * (1 - MEJORA_MIN) and llme <= llbe:
                info["usa_modelo"] = True
                info["motivo"] = f"el contexto mejora {100 * (1 - llm / llb):.1f}% fuera de muestra"
            else:
                info["motivo"] = "el contexto (GEX, flujo, VIX, gatillos) no mejoró al modelo base fuera de muestra"
            res["horizontes"][str(H)] = info
        res["segundos"] = round(time.time() - t0, 1)
        kv_set(db, "modelo", res); db.commit(); db.close()
        with LOCK:
            ESTADO["modelo"] = res
        log(f"Entrenado en {res['segundos']} s · {len(dias)} días · " +
            " · ".join(f"{H}m {'contexto' if res['horizontes'][str(H)]['usa_modelo'] else 'base'}" for H in HORIZONTES))
    except Exception as e:
        error(f"entrenar: {e}")
        traceback.print_exc()
    finally:
        with LOCK:
            ESTADO["entrenando"] = False


def bloqueos_ventanas(A, H):
    """Efectividad del primer bloqueo (≥80 % tras el 35 %) por ventana, con el modelo base."""
    tot, por, vistas = [0, 0], {}, set()
    # las muestras de una ventana van seguidas: (día, tk) y f creciente; una ventana nueva empieza cuando f baja
    prev = None
    win = 0
    for d, tk, x, y, p, f in A:
        if prev is None or prev[0] != d or prev[1] != tk or f <= prev[2]:
            win += 1
        prev = (d, tk, f)
        if win in vistas or f < 0.35 or max(p, 1 - p) < 0.8:
            continue
        vistas.add(win)
        g = (p >= 0.5) == (y == 1)
        tot[0] += 1; tot[1] += g
        q = por.setdefault(tk, [0, 0]); q[0] += 1; q[1] += g
    return ({"n": tot[0], "acierto": round(tot[1] / tot[0], 4) if tot[0] else None},
            {tk: {"n": a, "acierto": round(b / a, 4)} for tk, (a, b) in sorted(por.items()) if a})


# ---------------------------------------------------------------- contexto en vivo
def contexto(tk):
    out = {"tk": tk, "ts": int(time.time() * 1000), "gex": None, "gex2": None, "flujo": None, "vix": None,
           "gatillos": [], "estado_gatillos": [], "stats_gatillos": None}
    c = ro(CADENA_DB)
    if c:
        try:
            r = c.execute("SELECT MAX(ts) FROM gex_historia WHERE ticker=?", (tk,)).fetchone()
            if r and r[0]:
                hoy = datetime.now(ET).strftime("%Y-%m-%d")
                rows = c.execute("""SELECT ts, vencimiento, spot, gex_oi, dex, call_wall, put_wall, max_gamma, zero_gamma
                                    FROM gex_historia WHERE ticker=? AND ts=? ORDER BY vencimiento""", (tk, r[0])).fetchall()
                rows = [x for x in rows if x[1] >= hoy] or rows
                ks = ["ts", "vencimiento", "spot", "gex_oi", "dex", "call_wall", "put_wall", "max_gamma", "zero_gamma"]
                out["gex"] = dict(zip(ks, rows[0]))
                out["gex"]["ts"] *= 1000
                if len(rows) > 1:
                    out["gex2"] = dict(zip(ks, rows[1])); out["gex2"]["ts"] *= 1000
            desde = int(time.time() * 1000) - 15 * 60000
            q = c.execute("""SELECT SUM(CASE WHEN tipo='CALL' AND lado='B' THEN prima WHEN tipo='CALL' AND lado='S' THEN -prima
                                        WHEN tipo='PUT' AND lado='S' THEN prima WHEN tipo='PUT' AND lado='B' THEN -prima ELSE 0 END),
                                    COUNT(*) FROM cinta WHERE ticker=? AND ts>=?""", (tk, desde)).fetchone()
            if q and q[1]:
                with LOCK:
                    esc = ((ESTADO["modelo"] or {}).get("escala_flujo") or {}).get(tk)
                out["flujo"] = {"neto15": round(q[0] or 0), "ops": q[1], "z": round(max(-4, min(4, (q[0] or 0) / esc)), 3) if esc else None}
        finally:
            c.close()
    x = ro(CONTEXTO_DB)
    if x:
        try:
            r = x.execute("SELECT ts, vix, vix9d, vix3m, vvix FROM vix WHERE vix IS NOT NULL ORDER BY ts DESC LIMIT 1").fetchone()
            if r:
                out["vix"] = {"ts": r[0] * 1000, "vix": r[1], "vix9d": r[2], "vix3m": r[3], "vvix": r[4]}
        finally:
            x.close()
    g = ro(REGISTRO_DB)
    if g:
        try:
            lim = (datetime.now(ET) - timedelta(days=20)).isoformat()
            rows = g.execute("""SELECT id, ts, direccion, modo, conviccion, entrada, stop, parcial, final, estado, resultado, r_final, mfe_r
                                FROM gatillos WHERE ticker=? AND ts>=? ORDER BY ts""", (tk, lim)).fetchall()
            ks = ["id", "ts", "direccion", "modo", "conviccion", "entrada", "stop", "parcial", "final", "estado", "resultado", "r_final", "mfe_r"]
            L = []
            for r in rows:
                d = dict(zip(ks, r))
                try:
                    d["t"] = int(datetime.fromisoformat(d["ts"]).timestamp() * 1000)
                except Exception:
                    continue
                L.append(d)
            out["gatillos"] = L[-40:]
            cer = [d for d in L if d["r_final"] is not None]
            st = {}
            for lado in ("CALL", "PUT"):
                q = [d for d in cer if d["direccion"] == lado]
                if q:
                    st[lado] = {"n": len(q), "ganadas": sum(1 for d in q if d["r_final"] > 0), "r_total": round(sum(d["r_final"] for d in q), 2)}
            out["stats_gatillos"] = st
            out["estado_gatillos"] = [{"direccion": a, "estado": b, "ts": c2} for a, b, c2 in
                                      g.execute("SELECT direccion, estado, ts FROM estado_actual WHERE ticker=?", (tk,)).fetchall()]
        finally:
            g.close()
    out["noticias"] = noticias(tk)
    out["noticias_mercado"] = noticias("MERCADO")
    out["eventos"] = eventos_hoy()
    cc = cadena_ctx() or {}
    out["sentimiento"] = cc.get("sentimiento")
    out["cierres"] = {k: v.get("cierre") for k, v in (cc.get("tickers") or {}).items() if isinstance(v, dict)}
    return out


def grandes(desde, minimo):
    """Operaciones de opciones grandes (prima >= minimo) desde 'desde' (ms), de la cinta de la cadena."""
    c = ro(CADENA_DB)
    if not c:
        return []
    try:
        rows = c.execute("""SELECT ts, ticker, symbol, tipo, strike, lado, precio, vol, prima FROM cinta
                            WHERE ts>? AND prima>=? AND lado IN ('B','S') ORDER BY ts DESC LIMIT 30""", (desde, minimo)).fetchall()
    finally:
        c.close()
    ks = ["ts", "ticker", "symbol", "tipo", "strike", "lado", "precio", "vol", "prima"]
    return [dict(zip(ks, r)) for r in rows]


_cad = {"t": 0, "d": None}


def cadena_ctx():
    """Miedo y Codicia y cierres previos desde el servicio cadena (cache 60 s)."""
    if time.time() - _cad["t"] < 60:
        return _cad["d"]
    d = None
    try:
        with urllib.request.urlopen(CADENA_URL + "/api/contexto", timeout=3) as r:
            d = json.load(r)
    except Exception:
        pass
    _cad.update(t=time.time(), d=d)
    return d


def noticias(tk, n=3):
    """Titulares de las últimas 24 h: del ticker (o generales si tk == 'MERCADO'), los de más impacto primero."""
    db = ro(NOTICIAS_DB)
    if not db:
        return []
    try:
        cols = {r[1] for r in db.execute("PRAGMA table_info(noticias)")}
        desde = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        filtro, args = "", [desde]
        if tk != "MERCADO":
            filtro = " AND (relacionados LIKE ? OR afecta LIKE ? OR titulo LIKE ?)"
            args += [f"%{tk}%", f"%{tk}%", f"%{tk}%"]
        q = f"""SELECT ts_pub, COALESCE(NULLIF(titulo_es,''), titulo), sesgo, impacto, {'razon' if 'razon' in cols else "''"}, fuente
                FROM noticias WHERE COALESCE(ts_pub, ts_visto) >= ?{filtro}
                ORDER BY CAST(impacto AS REAL) DESC, ts_pub DESC LIMIT ?"""
        rows = db.execute(q, args + [n]).fetchall()
        return [{"ts": a, "titulo": t, "sesgo": sg, "impacto": im, "razon": rz, "fuente": fu} for a, t, sg, im, rz, fu in rows if t]
    except Exception as e:
        error(f"noticias: {e}")
        return []
    finally:
        db.close()


def eventos_rango(desde_ts, hasta_ts):
    """Eventos de la agenda económica entre dos instantes (segundos UTC), en orden. quantiva-e1 v1"""
    x = ro(CONTEXTO_DB)
    if not x:
        return []
    try:
        rows = x.execute("""SELECT ts_utc, nombre, impacto, previo, pronostico, real FROM eventos
                            WHERE ts_utc>=? AND ts_utc<? ORDER BY ts_utc""", (int(desde_ts), int(hasta_ts))).fetchall()
        return [{"t": t * 1000, "nombre": n, "impacto": i, "previo": p, "pronostico": pr, "real": r} for t, n, i, p, pr, r in rows]
    except Exception as e:
        error(f"eventos: {e}")
        return []
    finally:
        x.close()


def eventos_hoy():
    hoy0 = datetime.now(ET).replace(hour=0, minute=0, second=0, microsecond=0)
    return eventos_rango(hoy0.timestamp(), (hoy0 + timedelta(days=1)).timestamp())


def dias_agenda(valor, defecto=5):
    """Días de agenda pedidos, entre 1 y 7. quantiva-e1 v1"""
    try:
        return max(1, min(7, int(valor)))
    except (TypeError, ValueError):
        return defecto


def ruta_agenda(q):
    hoy0 = datetime.now(ET).replace(hour=0, minute=0, second=0, microsecond=0)
    dias = dias_agenda((q.get("dias") or [None])[0])
    return 200, {"ts": int(time.time() * 1000), "dias": dias,
                 "eventos": eventos_rango(hoy0.timestamp(), (hoy0 + timedelta(days=dias)).timestamp())}


def ruta_noticias(q):
    tk = ((q.get("tk") or ["MERCADO"])[0] or "MERCADO").upper()
    if not tk.isalnum() or len(tk) > 8:
        return 400, {"error": "ticker"}
    try:
        n = max(1, min(30, int((q.get("n") or ["15"])[0])))
    except ValueError:
        n = 15
    return 200, {"tk": tk, "noticias": noticias(tk, n)}


# ---------------------------------------------------------------- tareas
def ciclo():
    ultimo_ent = None
    primera = True
    while True:
        try:
            archivar()
        except Exception as e:
            error(f"archivar: {e}")
        ahora = datetime.now(ET)
        hoy = ahora.strftime("%Y-%m-%d")
        if ahora.hour * 60 + ahora.minute >= 16 * 60 + 10 and info_dia(hoy) is not None:  # guia-retesteo v1
            try:
                archivar_volumen()
            except Exception as e:
                error(f"volumen: {e}")
        tocaria = ahora.hour * 60 + ahora.minute >= 16 * 60 + 20 and ultimo_ent != hoy
        if primera or tocaria:
            primera = False
            ultimo_ent = hoy if tocaria or ahora.hour * 60 + ahora.minute >= 16 * 60 + 20 else ultimo_ent
            threading.Thread(target=entrenar, daemon=True).start()
        time.sleep(60)


# ---------------------------------------------------------------- http
class H(BaseHTTPRequestHandler):
    def _enviar(self, codigo, cuerpo, tipo):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, d, codigo=200):
        self._enviar(codigo, json.dumps(d, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self):  # noqa: N802
        u = urlparse(self.path)
        p = u.path
        if p.startswith(PREFIJO):
            p = p[len(PREFIJO):] or "/"
        try:
            if p in ("/salud", "/api/salud"):
                with LOCK:
                    m = ESTADO["modelo"]
                    return self._json({"ok": True, "version": VERSION, "entrenando": ESTADO["entrenando"],
                                       "modelo": m["entrenado"] if m else None, "dias": m["dias"] if m else 0,
                                       "ultimo_archivo": ESTADO["ultimo_archivo"], "errores": ESTADO["errores"]})
            if p in ("/", "/index.html"):
                with open(HTML, "rb") as f:
                    return self._enviar(200, f.read(), "text/html; charset=utf-8")
            if p == "/api/modelo":
                with LOCK:
                    m = ESTADO["modelo"]
                return self._json(m or {"vacio": True, "entrenando": ESTADO["entrenando"]})
            if p == "/api/grandes":
                q = parse_qs(u.query)
                desde = int((q.get("desde") or ["0"])[0] or 0)
                desde = max(desde, int(time.time() * 1000) - 10 * 60000)
                minimo = float((q.get("min") or ["100000"])[0] or 100000)
                return self._json(grandes(desde, minimo))
            if p == "/api/simulador":  # simulador-panel v1: el simulador (1 contrato en papel por gatillo) también en el panel
                try:
                    with urllib.request.urlopen(os.environ.get("SIM_URL", "http://simulador:8750") + "/api/simulador", timeout=8) as r:
                        return self._enviar(200, r.read(), "application/json; charset=utf-8")
                except Exception:  # noqa: BLE001 — el resto del Narrador sigue funcionando
                    return self._json({"error": "simulador no disponible"}, 503)
            if p == "/api/kronos":  # kronos-json v1: trayectoria diaria de Kronos (SPY, QQQ)
                tk = (parse_qs(u.query).get("tk") or ["SPY"])[0].upper()
                if not tk.isalnum() or len(tk) > 8:
                    return self._json({"error": "ticker"}, 400)
                try:
                    with urllib.request.urlopen(os.environ.get("KRONOS_URL", "http://kronos:8400") + "/oficina/kronos/api/diario?tk=" + tk, timeout=8) as r:
                        return self._enviar(200, r.read(), "application/json; charset=utf-8")
                except Exception:  # noqa: BLE001
                    return self._json({"error": "sin trayectoria"}, 404)
            if p in ("/api/agenda", "/api/noticias"):  # quantiva-e1 v1
                codigo, d = (ruta_agenda if p == "/api/agenda" else ruta_noticias)(parse_qs(u.query))
                return self._json(d, codigo)
            if p == "/api/contexto":
                tk = (parse_qs(u.query).get("tk") or ["SPY"])[0].upper()
                if not tk.isalnum() or len(tk) > 8:
                    return self._json({"error": "ticker"}, 400)
                return self._json(contexto(tk))
            return self._enviar(404, b"no", "text/plain")
        except Exception as e:  # noqa: BLE001
            error(f"http {p}: {e}")
            return self._json({"error": str(e)}, 500)

    def log_message(self, *a):
        pass


def main():
    db = propia()
    m = kv_get(db, "modelo")
    db.close()
    if m:
        ESTADO["modelo"] = m
    threading.Thread(target=ciclo, daemon=True).start()
    log(f"{VERSION} en :{PUERTO}")
    ThreadingHTTPServer(("0.0.0.0", PUERTO), H).serve_forever()


if __name__ == "__main__":
    main()
