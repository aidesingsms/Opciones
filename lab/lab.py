#!/usr/bin/env python3
"""Lab de estrategias · prueba reglas sobre los gatillos reales del Registro.

Receta = bloques de filtro (franja, ticker, modo, régimen, score...) + una forma de salir.
Cada receta pasa por el filtro:
  1. Gana en prueba        (primer 70% de los días, in-sample)
  2. Gana en datos nuevos  (último 30%, out-of-sample)
  3. Sobrevive costos      (resta spread + comisión en R por trade)
  4. Aguanta cambios       (remuestreo bootstrap y, si tiene umbral, sus vecinos)
  5. Le gana al azar       (subconjuntos al azar del mismo tamaño)

Solo LEE registro.db (y en el futuro historial.db). Nunca toca el motor, Vigía ni órdenes.
Escribe lab.json para la oficina.

Uso:
  python lab.py --diagnostico     # qué datos hay
  python lab.py --ahora           # corre el lab ya (incluye papel y decisiones)
  python lab.py --respuestas      # aplica ya las aprobaciones de la oficina
  python lab.py --telegram        # mensaje de prueba
  python lab.py                   # servicio: corre cada día hábil a las 16:20 ET
"""
import json, math, os, random, sqlite3, sys, time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from itertools import combinations
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
REG = os.environ.get("LAB_REG", "/fuentes/registro/registro.db")
SALIDAS = [p for p in os.environ.get("LAB_SALIDA", "/salida/lab.json,/app/datos/lab.json").split(",") if p]
COSTO_R = float(os.environ.get("LAB_COSTO_R", "0.10"))     # spread + comisión, en R por trade
PCT_IS = float(os.environ.get("LAB_PCT_IS", "0.70"))
MIN_IS, MIN_OOS = int(os.environ.get("LAB_MIN_IS", "8")), int(os.environ.get("LAB_MIN_OOS", "4"))
P_AZAR = float(os.environ.get("LAB_P_AZAR", "0.05"))
HORA = (16, 20)
SEMILLA = 20261120
DB = os.environ.get("LAB_DB", "/app/datos/lab.db")
PRECIOS_DB = os.environ.get("LAB_PRECIOS", "/fuentes/bot/bot.db")          # precios cada 15 s que guarda Vigía
VELA_MIN = int(os.environ.get("LAB_VELA_MIN", "3"))                         # ts = apertura de la vela; se entra al cierre
TIEMPO_MIN = float(os.environ.get("LAB_TIEMPO_MIN", "6"))                   # salida por tiempo: minutos para arrancar
TIEMPO_R = float(os.environ.get("LAB_TIEMPO_R", "0.3"))                     # ... y R mínimo a favor en ese tiempo
RESP = os.environ.get("LAB_RESP", "/salida/lab_respuestas.jsonl")
PAPEL_DIAS = int(os.environ.get("LAB_PAPEL_DIAS", "10"))     # días de mercado en papel antes de proponer
PAPEL_MIN = int(os.environ.get("LAB_PAPEL_MIN", "10"))       # trades en papel antes de proponer
MAX_NUEVAS, MAX_ACTIVAS = int(os.environ.get("LAB_MAX_NUEVAS", "3")), int(os.environ.get("LAB_MAX_ACTIVAS", "5"))
SEMANAL = os.environ.get("LAB_SEMANAL", "/app/datos/semanal.json")   # agente v1
AGENTE = (5, 10, 0)                                                     # agente v1: sábado 10:00 ET
HOY = os.environ.get("LAB_HOY")                               # solo para pruebas
HASTA = os.environ.get("LAB_HASTA")                           # solo para pruebas: ignora trades posteriores
TG_TOKEN, TG_CHAT = os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_CHAT_ID", "")


def log(*a):
    print(datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S ET"), *a, flush=True)


def ts_et(v):
    """Texto ISO, 'YYYY-MM-DD HH:MM:SS' o epoch (s/ms) → datetime ET."""
    if v is None:
        return None
    try:
        if isinstance(v, (int, float)) or str(v).isdigit():
            x = float(v)
            return datetime.fromtimestamp(x / 1000 if x > 1e12 else x, timezone.utc).astimezone(ET)
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d.replace(tzinfo=ET) if d.tzinfo is None else d.astimezone(ET)
    except Exception:
        return None


def con_ro(db):
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def columnas(c, tabla):
    return {r[1] for r in c.execute(f"pragma table_info({tabla})")}


# ---------------------------------------------------------------- datos
def cargar():
    c = con_ro(REG)
    cols = columnas(c, "gatillos")
    filas = [dict(r) for r in c.execute("select * from gatillos where estado='CERRADO' and r_final is not null order by ts")]
    trades = []
    for f in filas:
        t = ts_et(f.get("ts"))
        if not t:
            continue
        f["_t"] = t
        f["_dia"] = t.date().isoformat()
        if HASTA and f["_dia"] > HASTA:
            continue
        score = f.get("score")
        if score is None and f.get("snapshot"):
            try:
                score = ((json.loads(f["snapshot"]) or {}).get("scoreObj") or {}).get("score")
            except Exception:
                score = None
        f["_score"] = float(score) if score not in (None, "") else None
        trades.append(f)
    # precios del subyacente (para simular otras salidas)
    precios = defaultdict(list)
    if "precios" in {r[0] for r in c.execute("select name from sqlite_master where type='table'")}:
        dias = {t["_dia"] for t in trades}
        for r in c.execute("select ticker, ts, precio from precios"):
            d = ts_et(r["ts"])
            if d and d.date().isoformat() in dias and r["precio"]:
                precios[(r["ticker"], d.date().isoformat())].append((d, float(r["precio"])))
    c.close()
    # precios de Vigía (bot.db, ts en ms): solo lectura, solo los días con trades
    if trades and os.path.exists(PRECIOS_DB):
        try:
            cb = con_ro(PRECIOS_DB)
            dias = {t["_dia"] for t in trades}
            desde = int((min(t["_t"] for t in trades) - timedelta(days=1)).timestamp() * 1000)
            vistos = {(k, d) for k, v in precios.items() for d, _ in v}
            for r in cb.execute("select ticker, ts, precio from precios where ts >= ?", (desde,)):
                d = ts_et(r["ts"])
                if d and r["precio"] and d.date().isoformat() in dias and (r["ticker"], d) not in vistos:
                    precios[(r["ticker"], d.date().isoformat())].append((d, float(r["precio"])))
            cb.close()
        except Exception as e:
            log("precios de Vigía:", repr(e)[:200])
    for k in precios:
        precios[k].sort()
    return trades, precios, cols


# ---------------------------------------------------------------- bloques (LEGO)
def franja(t):
    m = t.hour * 60 + t.minute
    for a, b, n in ((0, 600, "09:30–10:00"), (600, 660, "10:00–11:00"), (660, 720, "11:00–12:00"),
                    (720, 810, "12:00–13:30"), (810, 900, "13:30–15:00"), (900, 2000, "15:00–16:00")):
        if a <= m < b:
            return n


def bloques(trades, cols):
    """Lista de (familia, etiqueta, función) — cada uno es una pieza de LEGO."""
    B = []
    def cat(campo, nombre):
        if campo not in cols:
            return
        vals = sorted({str(t.get(campo)) for t in trades if t.get(campo) not in (None, "")})
        if len(vals) < 2:
            return                      # un bloque que no separa nada no sirve
        for v in vals:
            B.append((nombre, f"{nombre}={v}", lambda t, v=v, c=campo: str(t.get(c)) == v))
    for v in sorted({franja(t["_t"]) for t in trades}):
        B.append(("franja", f"franja {v}", lambda t, v=v: franja(t["_t"]) == v))
    B.append(("franja", "mañana (antes 12:00)", lambda t: t["_t"].hour < 12))
    B.append(("franja", "tarde (desde 12:00)", lambda t: t["_t"].hour >= 12))
    cat("ticker", "ticker"); cat("direccion", "lado"); cat("modo", "modo"); cat("ruta", "ruta")
    cat("conviccion", "convicción"); cat("regimen", "régimen"); cat("squeeze", "squeeze")
    cat("gex_viejo", "gex_viejo"); cat("version_reglas", "reglas")
    if any(t["_score"] is not None for t in trades):
        for u in (50, 60, 70, 80):
            B.append(("score", f"score ≥ {u}", lambda t, u=u: t["_score"] is not None and t["_score"] >= u))
    if "volx" in cols:
        for u in (1.0, 1.5, 2.0):
            B.append(("volx", f"volumen ≥ {u}x", lambda t, u=u: t.get("volx") is not None and float(t["volx"]) >= u))
    return B


# ---------------------------------------------------------------- salidas
def camino(t, precios):
    pts = precios.get((t.get("ticker"), t["_dia"]), [])
    ini = t["_t"] + timedelta(minutes=VELA_MIN)          # se entra al cierre de la vela, no en su apertura
    fin = t["_t"].replace(hour=15, minute=58, second=0)
    return [(d, p) for d, p in pts if ini <= d <= fin]


def r_de(t, p):
    e, s = float(t["entrada"]), float(t["stop"])
    riesgo = abs(e - s)
    if riesgo <= 0:
        return None
    return (1 if t["direccion"] == "CALL" else -1) * (p - e) / riesgo


def vela_idx(d):
    """Número de vela de 3 min desde las 9:30 ET."""
    return int(((d.hour * 60 + d.minute) - 570) * 60 + d.second) // (VELA_MIN * 60)


def simular(t, precios, salida):
    """R del trade con otra forma de salir. None si no hay datos para simularlo."""
    if salida == "motor":
        return float(t["r_final"])
    if not t.get("entrada") or not t.get("stop"):
        return None
    cam = camino(t, precios)
    if len(cam) < 20:
        return None
    path = [p for _, p in cam]
    rp = r_de(t, float(t["parcial"])) if t.get("parcial") else None
    rf = r_de(t, float(t["final"])) if t.get("final") else None
    R = [r_de(t, p) for p in path]
    if None in R:
        return None
    if salida == "final":                       # sin parcial: stop o final
        for r in R:
            if r <= -1: return -1.0
            if rf and r >= rf: return rf
        return R[-1]
    if salida == "parcial_be":                  # 50% en parcial, resto con stop en entrada
        if not rp: return None
        tocada = False
        for r in R:
            if not tocada:
                if r <= -1: return -1.0
                if r >= rp: tocada = True
            else:
                if r <= 0: return 0.5 * rp
                if rf and r >= rf: return 0.5 * rp + 0.5 * rf
        return 0.5 * rp + 0.5 * R[-1] if tocada else R[-1]
    if salida == "trailing":                    # stop -1R; desde +1R persigue a 1R del máximo
        mx = 0.0
        for r in R:
            mx = max(mx, r)
            tope = -1.0 if mx < 1 else mx - 1
            if r <= tope: return tope
        return R[-1]
    if salida == "tiempo":                      # si en TIEMPO_MIN no llega a +TIEMPO_R, sale; si arranca, 50% parcial + stop a entrada
        t0, mx, tocada = cam[0][0], -9.0, False
        for (d, _), r in zip(cam, R):
            mx = max(mx, r)
            if not tocada:
                if r <= -1: return -1.0
                if rp and r >= rp: tocada = True; continue
                if mx < TIEMPO_R and (d - t0).total_seconds() >= TIEMPO_MIN * 60: return r
            else:
                if r <= 0: return 0.5 * rp
                if rf and r >= rf: return 0.5 * rp + 0.5 * rf
        return 0.5 * rp + 0.5 * R[-1] if tocada else R[-1]
    if salida in ("fallida1", "fallida2"):     # FALLIDA por cierres de 3 min + 50% parcial y stop a entrada
        nec = 1 if salida == "fallida1" else int(os.environ.get("LAB_FALLIDA_N", "2"))
        e, lado = float(t["entrada"]), (1 if t["direccion"] == "CALL" else -1)
        k0, kact, ult, malos, tocada = vela_idx(t["_t"]), None, None, 0, False
        for (d, p), r in zip(cam, R):
            k = vela_idx(d)
            if kact is not None and k != kact and not tocada and kact > k0:   # cerró la vela kact
                malos = malos + 1 if lado * (ult - e) < 0 else 0
                if malos >= nec:
                    return r_de(t, ult)
            kact, ult = k, p
            if not tocada:
                if r <= -1: return -1.0
                if rp and r >= rp: tocada = True
            else:
                if r <= 0: return 0.5 * rp
                if rf and r >= rf: return 0.5 * rp + 0.5 * rf
        return 0.5 * rp + 0.5 * R[-1] if tocada else R[-1]
    if salida == "corredor":                    # 50% parcial, 25% final, 25% con trailing a 1R
        if not rp or not rf or rf <= rp: return None
        fase, mx = 0, 0.0
        for r in R:
            if fase == 0:
                if r <= -1: return -1.0
                if r >= rp: fase = 1
            if fase == 1:
                if r <= 0: return 0.5 * rp
                if r >= rf: fase, mx = 2, r
            if fase == 2:
                mx = max(mx, r); tope = max(0.0, mx - 1)
                if r <= tope: return 0.5 * rp + 0.25 * rf + 0.25 * tope
        return {0: R[-1], 1: 0.5 * rp + 0.5 * R[-1], 2: 0.5 * rp + 0.25 * rf + 0.25 * R[-1]}[fase]
    if salida == "30min":                       # sale a los 30 min (≈120 lecturas de 15 s)
        for i, r in enumerate(R):
            if r <= -1: return -1.0
            if rf and r >= rf: return rf
            if i >= 120: return r
        return R[-1]
    return None


SALIDA_TXT = {"motor": "salida del motor", "final": "sin parcial (stop o final)", "parcial_be": "50% en parcial + stop a entrada",
              "trailing": "trailing a 1R", "30min": "cierre a los 30 min",
              "fallida1": "FALLIDA del motor (1 cierre) · control",
              "fallida2": f"FALLIDA tolerante ({os.environ.get('LAB_FALLIDA_N', '2')} cierres)",
              "corredor": "corredor (50% parcial, 25% final, 25% trailing)",
              "tiempo": f"por tiempo ({TIEMPO_MIN:g} min sin +{TIEMPO_R:g}R) + parcial"}


# ---------------------------------------------------------------- estadística
def media(x):
    return sum(x) / len(x) if x else 0.0


def bootstrap_ok(rs, costo, n=400, rnd=None):
    if len(rs) < 3:
        return 0.0
    ok = 0
    for _ in range(n):
        m = media([rs[rnd.randrange(len(rs))] for _ in rs])
        ok += m - costo > 0
    return ok / n


def tstat(x):
    n = len(x)
    if n < 2:
        return 0.0
    m = sum(x) / n
    sd = math.sqrt(sum((v - m) ** 2 for v in x) / (n - 1)) or 1e-9
    return (m - COSTO_R) / (sd / math.sqrt(n))


def azar_familia(cands, universos, n=400, rnd=None):
    """Prueba contra el azar que corrige por haber probado muchas recetas (máximo de la familia).
    Baraja los R entre todos los trades y mira la MEJOR receta en cada barajada: una receta solo pasa
    si le gana al 95% de esas mejores recetas de suerte."""
    if not cands:
        return
    maxs = []
    for _ in range(n):
        bar = {s: rnd.sample(u, len(u)) for s, u in universos.items()}
        maxs.append(max(tstat([bar[c["salida"]][i] for i in c["_idx"]]) for c in cands))
    for c in cands:
        if c["pasa"][3]:
            c["p_azar"] = round((sum(m >= c["_t"] for m in maxs) + 1) / (n + 1), 4)


def curva(filas):
    acc, out = 0.0, []
    for f in filas:
        acc += f[1] - COSTO_R
        out.append(round(acc, 3))
    return out


# ---------------------------------------------------------------- lab
def correr():
    rnd = random.Random(SEMILLA)
    trades, precios, cols = cargar()
    dias = sorted({t["_dia"] for t in trades})
    res = {"generado": datetime.now(ET).isoformat(timespec="seconds"), "costo_r": COSTO_R, "pct_is": PCT_IS,
           "min_is": MIN_IS, "min_oos": MIN_OOS, "p_azar": P_AZAR, "avisos": []}
    res["datos"] = {"trades": len(trades), "dias": len(dias), "desde": dias[0] if dias else None,
                    "hasta": dias[-1] if dias else None}
    if len(dias) < 3 or len(trades) < 15:
        res["avisos"].append(f"Muestra chica: {len(trades)} trades cerrados en {len(dias)} días. El lab necesita al menos 15 trades en 3 días.")
        res["embudo"], res["recetas"], res["base"] = [], [], None
        res["_ctx"] = None
        return res
    corte = dias[max(1, min(len(dias) - 1, round(len(dias) * PCT_IS))) - 1]
    res["corte_is"] = corte
    es_is = lambda t: t["_dia"] <= corte

    # R de cada trade con cada salida (se calcula una vez)
    SAL = list(SALIDA_TXT)
    R = {s: {} for s in SAL}
    for t in trades:
        for s in SAL:
            r = simular(t, precios, s)
            if r is not None:
                R[s][t["id"]] = max(-1.5, min(10.0, r))
    cobertura = len(R["final"]) / len(trades)
    res["datos"]["con_precios"] = len(R["final"])
    if cobertura < 0.5:
        res["avisos"].append(f"Solo {len(R['final'])} de {len(trades)} trades tienen precios cada 15 s: las salidas alternativas se prueban con menos datos.")
    activas = [s for s in SAL if len(R[s]) >= MIN_IS + MIN_OOS]

    B = bloques(trades, cols)
    recetas = [((), "todo")]
    recetas += [((b,), b[1]) for b in B]
    for b1, b2 in combinations(B, 2):
        if b1[0] != b2[0]:
            recetas.append(((b1, b2), f"{b1[1]} + {b2[1]}"))

    pos = {s: {} for s in activas}
    universo = {s: [] for s in activas}
    for s in activas:
        for t in trades:
            if t["id"] in R[s]:
                pos[s][t["id"]] = len(universo[s]); universo[s].append(R[s][t["id"]])
    probadas, filas_out, vistas, cands = 0, [], set(), []
    embudo = [0, 0, 0, 0, 0, 0]
    for piezas, nombre in recetas:
        sel = [t for t in trades if all(p[2](t) for p in piezas)]
        for s in activas:
            filas = [(t, R[s][t["id"]]) for t in sel if t["id"] in R[s]]
            firma = (s, frozenset(t["id"] for t, _ in filas))
            if firma in vistas:
                continue                # mismos trades que otra receta: no la cuento dos veces
            vistas.add(firma)
            fi = [r for t, r in filas if es_is(t)]
            fo = [r for t, r in filas if not es_is(t)]
            if len(fi) < MIN_IS or len(fo) < MIN_OOS:
                continue
            probadas += 1
            embudo[0] += 1
            m_is, m_oos, todos = media(fi), media(fo), [r for _, r in filas]
            p1 = m_is > 0
            p2 = p1 and m_oos > 0
            p3 = p2 and m_is - COSTO_R > 0 and m_oos - COSTO_R > 0
            boot = bootstrap_ok(todos, COSTO_R, rnd=rnd) if p3 else None
            vec_ok = True
            if p3:
                for p in piezas:
                    if p[0] == "score":
                        u = int(p[1].split("≥")[1])
                        for v in (u - 10, u + 10):
                            vs = [R[s][t["id"]] for t in trades if t["id"] in R[s] and t["_score"] is not None and t["_score"] >= v
                                  and all(q[2](t) for q in piezas if q is not p)]
                            if len(vs) >= MIN_IS and media(vs) - COSTO_R <= 0:
                                vec_ok = False
            p4 = p3 and boot >= 0.8 and vec_ok
            for i, ok in enumerate((p1, p2, p3, p4)):
                if ok:
                    embudo[i + 1] += 1
            pz, p5 = None, False
            gan = sum(r > 0 for r in todos)
            filas_out.append({
                "nombre": nombre, "salida": s, "salida_txt": SALIDA_TXT[s], "piezas": len(piezas), "bloques": [p[1] for p in piezas],
                "n": len(todos), "n_is": len(fi), "n_oos": len(fo), "r_is": round(m_is, 3), "r_oos": round(m_oos, 3),
                "r_neto": round(media(todos) - COSTO_R, 3), "acierto": round(gan / len(todos), 3),
                "r_total": round(sum(todos) - COSTO_R * len(todos), 2),
                "bootstrap": None if boot is None else round(boot, 2), "p_azar": None if pz is None else round(pz, 4),
                "pasa": [p1, p2, p3, p4, p5], "nivel": sum((p1, p2, p3, p4, p5)),
                "_filas": sorted(filas, key=lambda x: x[0]["_t"]),
            })
            if piezas:                  # TODAS las recetas probadas forman la familia
                c = filas_out[-1]; c["_idx"] = [pos[s][t["id"]] for t, _ in filas]; c["_t"] = tstat(todos); cands.append(c)
    azar_familia(cands, universo, n=300, rnd=rnd)
    for c in cands:
        if c["nivel"] == 4 and c["p_azar"] is not None and c["p_azar"] < P_AZAR:
            c["pasa"][4] = True; c["nivel"] = 5; embudo[5] += 1
    res["recetas_probadas"] = probadas
    res["embudo"] = [{"paso": n, "n": v} for n, v in zip(
        ["probadas", "gana en prueba", "gana en datos nuevos", "sobrevive costos", "aguanta cambios", "le gana al azar"], embudo)]
    nivel5 = [{**{k: v for k, v in f.items() if not k.startswith("_")}, "_ids": {t["id"] for t, _ in f["_filas"]}}
              for f in filas_out if f["nivel"] == 5 and f["piezas"]]
    base = next((f for f in filas_out if f["nombre"] == "todo" and f["salida"] == "motor"), None)
    filas_out.sort(key=lambda f: (-f["nivel"], -f["r_oos"], -f["n"]))
    top = filas_out[:25]
    if base and base not in top:
        top.append(base)
    for f in top:
        fl = f.pop("_filas")
        f["curva"] = curva([(t, r) for t, r in fl])
        f["corte_idx"] = sum(1 for t, _ in fl if es_is(t))
    for f in filas_out:
        for k in ("_filas", "_idx", "_t"):
            f.pop(k, None)
    res["base"] = {k: v for k, v in base.items()} if base else None
    res["recetas"] = top
    # resumen por salida (todas las recetas "todo")
    res["salidas"] = [{"salida": s, "txt": SALIDA_TXT[s], "n": len(R[s]), "r_medio": round(media(list(R[s].values())), 3) if R[s] else None}
                      for s in SAL]
    if embudo[5] == 0:
        res["avisos"].append("Ninguna receta pasó las 5 pruebas todavía. Es lo normal con pocas semanas de datos: no cambies reglas por esto.")
    res["_ctx"] = (trades, precios, B, nivel5)
    return res


# ---------------------------------------------------------------- papel y decisiones
def hoy():
    return HOY or datetime.now(ET).date().isoformat()


def ldb():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.executescript("""
    create table if not exists candidatas(
      id integer primary key, clave text unique not null, receta text, bloques text, salida text,
      desde text, estado text not null default 'PAPEL', motivo text, ts_estado text,
      n_lab integer, r_lab_oos real, r_lab_neto real, n_papel integer default 0, r_papel real, dias_papel integer default 0);
    create table if not exists papel(candidata_id integer, gatillo_id integer, dia text, r real, primary key(candidata_id, gatillo_id));
    create table if not exists decisiones(
      id integer primary key, ts text, candidata_id integer, texto text, estado text default 'PENDIENTE',
      ts_respuesta text, nota text);
    create table if not exists kv(k text primary key, v text);
    """)
    return c


def tg(txt):
    if not (TG_TOKEN and TG_CHAT):
        return
    try:
        import urllib.parse, urllib.request
        data = urllib.parse.urlencode({"chat_id": TG_CHAT, "text": txt, "parse_mode": "HTML",
                                       "disable_web_page_preview": "true"}).encode()
        urllib.request.urlopen(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage", data, timeout=15).read()
    except Exception as e:
        log("telegram:", repr(e)[:200])


def esc_h(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def ahora_txt():
    return datetime.now(ET).isoformat(timespec="seconds")


def papel_actualizar(res):
    ctx = res.pop("_ctx", None)
    con = ldb()
    if ctx:
        trades, precios, B, nivel5 = ctx
        bmap = {b[1]: b[2] for b in B}
        h = hoy()
        ids_de = lambda bl: {t["id"] for t in trades if all(bmap[b](t) for b in bl)} if all(b in bmap for b in bl) else set()
        activas = [ids_de(json.loads(c["bloques"])) for c in con.execute("select bloques from candidatas where estado in ('PAPEL','LISTA')")]
        nuevas = 0
        # 1) recetas que pasaron las 5 pruebas entran a papel desde mañana (sin duplicar y con tope)
        for f in sorted(nivel5, key=lambda x: (-x["r_oos"], -x["n"])):
            if nuevas >= MAX_NUEVAS or len(activas) >= MAX_ACTIVAS:
                break
            if any(len(f["_ids"] & a) / max(1, min(len(f["_ids"]), len(a))) >= 0.6 for a in activas):
                continue                                  # casi los mismos trades que una que ya está en papel
            clave = f["salida"] + "|" + " + ".join(sorted(f["bloques"]))
            cur = con.execute("insert or ignore into candidatas(clave,receta,bloques,salida,desde,estado,ts_estado,n_lab,r_lab_oos,r_lab_neto) "
                              "values(?,?,?,?,?,'PAPEL',?,?,?,?)", (clave, f["nombre"], json.dumps(f["bloques"], ensure_ascii=False), f["salida"],
                                                                     h, ahora_txt(), f["n"], f["r_oos"], f["r_neto"]))
            if cur.rowcount:
                nuevas += 1; activas.append(f["_ids"])
                tg(f"🧪 <b>Lab · nueva receta en papel</b>\n{esc_h(f['nombre'])}\nSalida: {esc_h(f['salida_txt'])}\n"
                   f"Lab: {f['n']} trades · datos nuevos {f['r_oos']:+.2f}R · neto {f['r_neto']:+.2f}R\n"
                   f"Desde mañana la sigo en papel con los gatillos reales. No cambia nada en el motor.")
        # 2) seguir en papel con los trades POSTERIORES al día en que entró
        for c in con.execute("select * from candidatas where estado in ('PAPEL','LISTA')").fetchall():
            fns = [bmap.get(b) for b in json.loads(c["bloques"])]
            if None in fns:
                continue
            for t in trades:
                if t["_dia"] > c["desde"] and all(fn(t) for fn in fns):
                    r = simular(t, precios, c["salida"])
                    if r is not None:
                        con.execute("insert or ignore into papel values(?,?,?,?)", (c["id"], t["id"], t["_dia"], max(-1.5, min(10.0, r))))
            rs = [r[0] for r in con.execute("select r from papel where candidata_id=?", (c["id"],))]
            dias = len({t["_dia"] for t in trades if t["_dia"] > c["desde"]})
            neto = media(rs) - COSTO_R if rs else None
            con.execute("update candidatas set n_papel=?, r_papel=?, dias_papel=? where id=?", (len(rs), neto, dias, c["id"]))
            if c["estado"] != "PAPEL":
                continue
            if dias >= PAPEL_DIAS and len(rs) >= PAPEL_MIN and neto > 0:
                con.execute("update candidatas set estado='LISTA', ts_estado=? where id=?", (ahora_txt(), c["id"]))
                texto = (f"Pasar al motor: {c['receta']} · salida {SALIDA_TXT.get(c['salida'], c['salida'])}. "
                         f"En papel {len(rs)} trades en {dias} días · {neto:+.2f}R neto por trade. "
                         f"En el lab: {c['n_lab']} trades · datos nuevos {c['r_lab_oos']:+.2f}R.")
                con.execute("insert into decisiones(ts,candidata_id,texto) values(?,?,?)", (ahora_txt(), c["id"], texto))
                tg(f"🗳️ <b>Lab · decisión pendiente</b>\n{esc_h(texto)}\n\nApruébala o recházala en la oficina → Lab (con tu PIN).")
            elif len(rs) >= PAPEL_MIN and neto <= 0:
                con.execute("update candidatas set estado='RETIRADA', motivo=?, ts_estado=? where id=?",
                            (f"No aguantó en papel: {neto:+.2f}R neto en {len(rs)} trades", ahora_txt(), c["id"]))
                tg(f"🗑️ <b>Lab · receta retirada</b>\n{esc_h(c['receta'])}\nEn papel dio {neto:+.2f}R neto en {len(rs)} trades. No se propone.")
            elif dias >= 3 * PAPEL_DIAS and len(rs) < PAPEL_MIN:
                con.execute("update candidatas set estado='RETIRADA', motivo=?, ts_estado=? where id=?",
                            (f"Muy pocos trades en papel ({len(rs)} en {dias} días)", ahora_txt(), c["id"]))
        con.commit()
    aplicar_respuestas(con, guardar_json=False)
    res.update(exportar_estado(con))
    con.close()


def aplicar_respuestas(con=None, guardar_json=True):
    """Lee las aprobaciones/rechazos que la oficina dejó en lab_respuestas.jsonl."""
    propia = con is None
    con = con or ldb()
    cambios = 0
    try:
        off = int((con.execute("select v from kv where k='resp_off'").fetchone() or ["0"])[0])
        if os.path.exists(RESP):
            with open(RESP, "rb") as f:
                if os.path.getsize(RESP) < off:
                    off = 0                                   # el archivo se recreó
                f.seek(off)
                for linea in f:
                    off += len(linea)
                    try:
                        r = json.loads(linea)
                        d = con.execute("select * from decisiones where id=?", (int(r["id"]),)).fetchone()
                    except Exception:
                        continue
                    if not d or d["estado"] != "PENDIENTE" or r.get("accion") not in ("APROBAR", "RECHAZAR"):
                        continue
                    est = "APROBADA" if r["accion"] == "APROBAR" else "RECHAZADA"
                    con.execute("update decisiones set estado=?, ts_respuesta=?, nota=? where id=?",
                                (est, r.get("ts") or ahora_txt(), str(r.get("nota") or "")[:200], d["id"]))
                    con.execute("update candidatas set estado=?, ts_estado=? where id=?", (est, ahora_txt(), d["candidata_id"]))
                    cambios += 1
                    tg(("✅ <b>Aprobaste</b> " if est == "APROBADA" else "❌ <b>Rechazaste</b> ") + esc_h(d["texto"])
                       + ("\n\nQueda en la lista para aplicar al motor. El motor NO cambia solo: se aplica con un parche revisado."
                          if est == "APROBADA" else "\n\nNo se vuelve a proponer."))
            con.execute("insert or replace into kv values('resp_off',?)", (str(off),))
            con.commit()
        if cambios and guardar_json:
            for p in SALIDAS:
                try:
                    with open(p) as f:
                        res = json.load(f)
                    res.update(exportar_estado(con))
                    guardar(res, solo=p)
                except Exception as e:
                    log("no pude actualizar", p, repr(e)[:120])
    finally:
        if propia:
            con.close()
    return cambios


def exportar_estado(con):
    cand = []
    for c in con.execute("select * from candidatas order by case estado when 'LISTA' then 0 when 'PAPEL' then 1 when 'APROBADA' then 2 else 3 end, id desc limit 40"):
        d = dict(c)
        d["salida_txt"] = SALIDA_TXT.get(d["salida"], d["salida"])
        acc, curva_p = 0.0, []
        for (r,) in con.execute("select r from papel where candidata_id=? order by dia, gatillo_id", (c["id"],)):
            acc += r - COSTO_R; curva_p.append(round(acc, 3))
        d["curva_papel"] = curva_p
        cand.append(d)
    dec = [dict(r) | {"receta": r["receta"]} for r in con.execute(
        "select d.*, c.receta, c.salida from decisiones d left join candidatas c on c.id=d.candidata_id order by d.id desc limit 40")]
    return {"papel": cand, "decisiones_lab": dec, "papel_reglas": {"dias": PAPEL_DIAS, "min": PAPEL_MIN},
            "pendientes": sum(1 for d in dec if d["estado"] == "PENDIENTE"), "semanal": leer_semanal()}


def leer_semanal():
    """agente v1: revisión semanal de estrategias (la escribe agente.py) para la oficina."""
    try:
        with open(SEMANAL) as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        log("semanal.json:", repr(e)[:120]); return None


def ejecutar():
    res = correr()
    papel_actualizar(res)
    guardar(res)
    return res


def guardar(res, solo=None):
    txt = json.dumps({k: v for k, v in res.items() if not k.startswith("_")}, ensure_ascii=False, default=str)
    for p in ([solo] if solo else SALIDAS):
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = p + ".tmp"
            with open(tmp, "w") as f:
                f.write(txt)
            os.replace(tmp, p)
        except Exception as e:
            log("no pude escribir", p, repr(e))


def resumen(res):
    d = res["datos"]
    print(f"Trades cerrados: {d['trades']} en {d['dias']} días ({d['desde']} → {d['hasta']}) · con precios: {d.get('con_precios', '—')}")
    for a in res["avisos"]:
        print("⚠️ ", a)
    if res.get("embudo"):
        print("Embudo:", " → ".join(f"{e['paso']} {e['n']}" for e in res["embudo"]))
        b = res.get("base")
        if b:
            print(f"Tu sistema hoy (todo, salida del motor): {b['n']} trades · R neto {b['r_neto']:+.2f} · prueba {b['r_is']:+.2f} · datos nuevos {b['r_oos']:+.2f}")
        print("Mejores recetas:")
        for f in res["recetas"][:8]:
            print(f"  {'✔' * f['nivel']:<5} {f['nombre']} · {f['salida_txt']} · n={f['n']} · prueba {f['r_is']:+.2f} · nuevos {f['r_oos']:+.2f} · neto {f['r_neto']:+.2f}")


def diagnostico():
    c = con_ro(REG)
    cols = columnas(c, "gatillos")
    print("Columnas de gatillos:", ", ".join(sorted(cols)))
    for q, n in (("select count(*) from gatillos", "gatillos"), ("select count(*) from gatillos where estado='CERRADO' and r_final is not null", "cerrados con R"),
                 ("select min(ts)||' → '||max(ts) from gatillos", "rango"), ("select count(*) from precios", "precios (15 s)")):
        try:
            print(f"{n}: {c.execute(q).fetchone()[0]}")
        except Exception as e:
            print(f"{n}: error {e}")
    c.close()
    trades, precios, _ = cargar()
    print(f"precios de Vigía ({PRECIOS_DB}): {sum(len(v) for v in precios.values())} en días con trades")
    con = sum(1 for t in trades if len(camino(t, precios)) >= 20)
    print(f"Trades con camino de precios para simular salidas: {con} de {len(trades)}")


def refrescar_papel():
    """agente v1: cada día, sin IA y sin resumen, actualiza el papel del banco y la sección semanal de la oficina."""
    try:
        import agente
        agente.semanal(con_ia=False, avisar=False)
        for p in SALIDAS:
            with open(p) as f:
                res = json.load(f)
            res["semanal"] = leer_semanal(); guardar(res, solo=p)
    except Exception as e:  # noqa: BLE001 — el lab diario no debe caerse por esto
        log("papel del banco:", repr(e)[:300])


def correr_agente(n):
    """agente v1: una vez por semana (el sábado); la marca la guarda agente.py al terminar."""
    y, w, _ = n.date().isocalendar()
    con = ldb()
    try:
        hecha = (con.execute("select v from kv where k='agente_semana'").fetchone() or [None])[0] == f"{y}-S{w:02d}"
        intentos = int((con.execute("select v from kv where k='agente_intento'").fetchone() or ["0|"])[0].split("|")[0] or 0)
        ultimo = (con.execute("select v from kv where k='agente_intento'").fetchone() or ["0|"])[0].split("|")[-1]
        if hecha or (ultimo == n.date().isoformat() and intentos >= 2):
            return
        con.execute("insert or replace into kv values('agente_intento',?)",
                    (f"{(intentos if ultimo == n.date().isoformat() else 0) + 1}|{n.date().isoformat()}",)); con.commit()
    finally:
        con.close()
    try:
        import agente
        t0 = time.time(); o = agente.semanal()
        log(f"agente semanal listo en {time.time() - t0:.0f} s · IA US${o.get('gasto_semana', 0):.2f} esta semana")
        for p in SALIDAS:            # refresca lab.json con la sección semanal
            try:
                with open(p) as f:
                    res = json.load(f)
                res["semanal"] = leer_semanal(); guardar(res, solo=p)
            except (OSError, ValueError) as e:
                log("no pude actualizar", p, repr(e)[:120])
    except Exception as e:  # noqa: BLE001 — el servicio diario no debe caerse por el agente
        log("agente semanal:", repr(e)[:300])


def servicio():
    log(f"Lab iniciado · corre lun–vie {HORA[0]}:{HORA[1]:02d} ET · costo {COSTO_R}R por trade")
    ultimo = None
    while True:
        n = datetime.now(ET)
        if n.weekday() < 5 and (n.hour, n.minute) >= HORA and ultimo != n.date():
            ultimo = n.date()
            try:
                t0 = time.time(); res = ejecutar()
                refrescar_papel()                       # agente v1: papel diario del banco
                log(f"lab listo en {time.time() - t0:.1f} s · {res.get('recetas_probadas', 0)} recetas · "
                    f"{sum(1 for c in res.get('papel', []) if c['estado'] == 'PAPEL')} en papel · {res.get('pendientes', 0)} pendientes")
            except Exception as e:
                log("error:", repr(e)[:300])
        if (n.weekday(), n.hour) >= AGENTE[:2] and n.weekday() == AGENTE[0]:  # agente v1: revisión semanal
            correr_agente(n)
        try:
            n = aplicar_respuestas()
            if n:
                log(f"{n} respuesta(s) de la oficina aplicadas")
        except Exception as e:
            log("respuestas:", repr(e)[:200])
        time.sleep(30)


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        servicio()
    elif a[0] == "--diagnostico":
        diagnostico()
    elif a[0] == "--ahora":
        t0 = time.time(); res = ejecutar(); resumen(res); print(f"({time.time() - t0:.1f} s)")
        print(f"En papel: {sum(1 for c in res['papel'] if c['estado'] == 'PAPEL')} · listas: {sum(1 for c in res['papel'] if c['estado'] == 'LISTA')} · "
              f"decisiones pendientes: {res['pendientes']}")
    elif a[0] == "--respuestas":
        print(aplicar_respuestas(), "respuesta(s) aplicadas")
    elif a[0] == "--telegram":
        tg("🧪 Lab conectado a Telegram. Te aviso cuando una receta entre a papel o necesite tu aprobación."); print("enviado" if TG_TOKEN and TG_CHAT else "sin TELEGRAM_BOT_TOKEN/CHAT_ID")
    else:
        print(__doc__)
