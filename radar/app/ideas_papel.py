"""Ideas en papel (ideas-papel v1, pedido de Orlando 28-dic-2026). Solo registra y NO envía órdenes ni avisos; no toca las señales del radar.
Lo corre un cron cada minuto: docker exec radar python /app/ideas_papel.py. Escribe /datos/ideas.db y /datos/ideas.json (lo muestra la página).
Reglas y criterio fijados ANTES de empezar: no cambiarlos con la prueba en curso. Estudio: narrador-opciones/estudios/ideas_nuevas/.
 HUECO    abre con hueco >= 0.5 % y a las 10:00 va más allá de la apertura -> CALL/PUT ATM del vencimiento más próximo; stop = apertura; sale 15:55
 REBOTE_A RSI(2) < 10 sobre la media de 200 -> CALL; sale con cierre > media de 5 o a los 10 días
 REBOTE_B 3 cierres bajando sobre la media de 200 -> CALL; sale al primer cierre al alza o a los 5 días
Rebote: decide 3 min antes del cierre con el precio de ese momento; CALL ~5 % dentro del dinero y ~45 días."""
import json
import os
import sqlite3
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
DATOS_URL = os.environ.get("DATOS_URL", "http://datos:8000/tool")
DB, SALIDA = os.environ.get("IDEAS_DB", "/datos/ideas.db"), os.environ.get("IDEAS_JSON", "/datos/ideas.json")
INDICES = ("SPY", "QQQ", "IWM")
IDEAS = {"HUECO": "Hueco que sigue", "REBOTE_A": "Rebote A (RSI 2 días < 10)", "REBOTE_B": "Rebote B (3 días bajando)"}
HUECO_MIN, META, SIN_MEJORES, COMISION, COSTO_PCT = 0.005, 30, 3, 1.30, 0.02
MIN_ENTRADA, MIN_SALIDA, ESPERA = 600, 955, 5        # 10:00, 15:55; minutos que se reintenta
MAX_DIAS = {"REBOTE_A": 10, "REBOTE_B": 5}
DENTRO, DIAS_CALL, MARGEN_DIAS, DIAS_VENCE = 0.05, 45, 10, 8
FRESCO_SEG, MIN_DIARIAS = 180, 200
MEDIO_DIA = {"2027-11-26"}                           # cierre 13:00: el estudio no usa esos días para HUECO
COLS = ("id", "idea", "tk", "lado", "dia", "t_ent", "px_ent", "stop", "contrato", "ask_ent", "t_sal", "px_sal", "bid_sal", "motivo")


def pedir(tool, args):
    req = urllib.request.Request(DATOS_URL, json.dumps({"tool": tool, "args": args}).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        d = json.loads(r.read())
    if not d.get("ok"):
        raise RuntimeError(f"datos: {d.get('code')} {str(d.get('message'))[:120]}")
    return d["data"].get("result") if isinstance(d.get("data"), dict) else d.get("data")


# ---------------- reglas (sin red) ----------------
def rsi2(cierres):
    sube = baja = 0.0
    for a, b in zip(cierres, cierres[1:]):
        sube, baja = (sube + max(b - a, 0)) / 2, (baja + max(a - b, 0)) / 2
    return 100 * sube / (sube + baja) if sube + baja else 50.0


def media(v, n):
    return sum(v[-n:]) / n


def lado_hueco(apertura, previo, precio):
    g = apertura / previo - 1
    if abs(g) < HUECO_MIN or (precio - apertura) * g <= 0:
        return None
    return "CALL" if g > 0 else "PUT"


def entra_rebote(idea, c):
    if c[-1] <= media(c, 200):
        return False
    return rsi2(c) < 10 if idea == "REBOTE_A" else c[-1] < c[-2] < c[-3] < c[-4]


def sale_rebote(idea, c, sesiones):
    if c[-1] > media(c, 5) if idea == "REBOTE_A" else c[-1] > c[-2]:
        return "REBOTÓ"
    return "TIEMPO" if sesiones >= MAX_DIAS[idea] else None


# ---------------- datos ----------------
def precios(ped, ahora):
    """Precio actual de cada índice; ignora los que no se operaron hace poco (feriado o servicio atrasado)."""
    out = {}
    for x in ped("get_stock_snapshot", {"symbols": ",".join(INDICES), "category": "US_STOCK"}) or []:
        if ahora - float(x.get("last_trade_time") or 0) / 1000 <= FRESCO_SEG:
            out[x["symbol"]] = {k: float(x[k]) for k in ("price", "open", "pre_close")}
    return out


def contrato(ped, tk, lado, strike, desde, hasta, ideal):
    """Contrato con el vencimiento más cercano a `ideal` y el strike más cercano al pedido."""
    L = [x for x in ped("get_option_contracts", {"category": "US_OPTION", "underlying_symbols": tk, "option_type": lado, "start_date": desde.isoformat(),
                                                 "end_date": hasta.isoformat(), "page_size": 1000}) or [] if x.get("root_symbol", tk) == tk and x["option_type"] == lado]
    if not L:
        return None
    dist = lambda x: (abs((date.fromisoformat(x["expiration_date"]) - ideal).days), abs(float(x["strike_price"]) - strike))  # noqa: E731
    return min(L, key=dist)["symbol"]


def cotizar(ped, simbolo):
    q = (ped("get_option_snapshot", {"symbols": simbolo, "category": "US_OPTION"}) or [{}])[0]
    bid, ask = float(q.get("bid") or 0), float(q.get("ask") or 0)
    return (bid, ask) if ask > 0 and ask >= bid else None


def toco_stop(ped, op, precio):
    """True si el índice tocó la apertura desde la entrada (velas de 1 min completas después de entrar, o precio actual)."""
    s = 1 if op["lado"] == "CALL" else -1
    if (precio - op["stop"]) * s <= 0:
        return True
    r = ped("get_stock_bars", {"symbols": [op["tk"]], "category": "US_STOCK", "timespan": "M1", "count": 10}) or []
    for b in (r[0].get("result") or []) if r else []:
        t = datetime.fromisoformat(b["time"].replace("+0000", "+00:00")).timestamp()
        if t >= op["t_ent"] and (float(b["low" if s > 0 else "high"]) - op["stop"]) * s <= 0:
            return True
    return False


# ---------------- registro ----------------
def abrir_db(ruta):
    c = sqlite3.connect(ruta, timeout=10); c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS op(id TEXT PRIMARY KEY, idea TEXT, tk TEXT, lado TEXT, dia TEXT, t_ent INTEGER, px_ent REAL, stop REAL,
        contrato TEXT, ask_ent REAL, t_sal INTEGER, px_sal REAL, bid_sal REAL, motivo TEXT)""")
    c.execute("CREATE TABLE IF NOT EXISTS revision(clave TEXT PRIMARY KEY, dia TEXT, t INTEGER, texto TEXT)")
    return c


def abiertas(c, filtro):
    return [dict(r) for r in c.execute(f"SELECT * FROM op WHERE t_sal IS NULL AND idea {filtro} 'HUECO'")]


def entrar(c, ped, idea, tk, lado, dia, ahora, px, stop=None):
    d = date.fromisoformat(dia); sim = ask = None
    try:                                              # sin cotización la fila queda sin dólares, pero el % del índice se guarda igual
        if idea == "HUECO":
            sim = contrato(ped, tk, lado, px, d, d + timedelta(days=DIAS_VENCE), d)
        else:
            i = d + timedelta(days=DIAS_CALL)
            sim = contrato(ped, tk, lado, px * (1 - DENTRO), i - timedelta(days=MARGEN_DIAS), i + timedelta(days=MARGEN_DIAS), i)
        q = cotizar(ped, sim) if sim else None
        ask = q[1] if q else None
    except Exception as e:  # noqa: BLE001
        print("opción de entrada:", idea, tk, str(e)[:150], file=sys.stderr)
    v = (f"{idea}|{tk}|{dia}", idea, tk, lado, dia, int(ahora), px, stop, sim, ask, None, None, None, None)
    c.execute(f"INSERT OR IGNORE INTO op VALUES ({','.join('?' * len(COLS))})", v)


def cerrar(c, ped, op, ahora, px, motivo):
    bid = None
    try:
        q = cotizar(ped, op["contrato"]) if op["ask_ent"] else None
        bid = q[0] if q else None
    except Exception as e:  # noqa: BLE001
        print("opción de salida:", op["id"], str(e)[:150], file=sys.stderr)
    c.execute("UPDATE op SET t_sal=?, px_sal=?, bid_sal=?, motivo=? WHERE id=?", (int(ahora), px, bid, motivo, op["id"]))


def anotar(c, clave, dia, ahora, texto):
    c.execute("INSERT OR REPLACE INTO revision VALUES (?,?,?,?)", (clave, dia, int(ahora), texto))


def hecha(c, clave, dia):
    return c.execute("SELECT 1 FROM revision WHERE clave=? AND dia=?", (clave, dia)).fetchone() is not None


def paso_hueco(c, ped, P, dia, minuto, ahora):
    for op in abiertas(c, "="):
        x = P.get(op["tk"])
        if not x:
            continue
        if op["dia"] != dia:                          # no se pudo cerrar ese día: se marca y no cuenta en dólares
            c.execute("UPDATE op SET t_sal=?, px_sal=px_ent, motivo='SIN DATOS' WHERE id=?", (int(ahora), op["id"]))
        elif toco_stop(ped, op, x["price"]):
            s = 1 if op["lado"] == "CALL" else -1
            cerrar(c, ped, op, ahora, s * min(s * op["stop"], s * x["price"]) if (x["price"] - op["stop"]) * s < 0 else op["stop"], "STOP")
        elif minuto >= MIN_SALIDA:
            cerrar(c, ped, op, ahora, x["price"], "15:55")
    if dia in MEDIO_DIA or not MIN_ENTRADA <= minuto < MIN_ENTRADA + ESPERA:
        return
    for tk in INDICES:
        if tk in P and not hecha(c, "HUECO|" + tk, dia):
            x = P[tk]; lado = lado_hueco(x["open"], x["pre_close"], x["price"])
            if lado:
                entrar(c, ped, "HUECO", tk, lado, dia, ahora, x["price"], x["open"])
            anotar(c, "HUECO|" + tk, dia, ahora, f"hueco {(x['open'] / x['pre_close'] - 1) * 100:+.2f} % · " + (lado or "sin entrada"))


def paso_rebote(c, ped, P, dia, ahora):
    faltan = [tk for tk in INDICES if tk in P and not hecha(c, "REBOTE|" + tk, dia)]
    if not faltan:
        return
    D = {x["symbol"]: sorted((b["time"][:10], float(b["close"])) for b in x.get("result") or [])
         for x in ped("get_stock_bars", {"symbols": faltan, "category": "US_STOCK", "timespan": "D", "count": 260}) or []}
    for tk in faltan:
        prev = [x for x in D.get(tk, []) if x[0] < dia]
        if len(prev) < MIN_DIARIAS:
            print("rebote: faltan velas diarias de", tk, len(prev), file=sys.stderr)
            continue
        px = P[tk]["price"]; cierres = [x[1] for x in prev] + [px]; txt = []
        for idea in ("REBOTE_A", "REBOTE_B"):
            op = next((o for o in abiertas(c, "!=") if o["idea"] == idea and o["tk"] == tk), None)
            if op:
                motivo = sale_rebote(idea, cierres, sum(f > op["dia"] for f, _ in prev) + 1)
                if motivo:
                    cerrar(c, ped, op, ahora, px, motivo); op = None; txt.append(idea[-1] + " sale")
            if not op and entra_rebote(idea, cierres):
                entrar(c, ped, idea, tk, "CALL", dia, ahora, px); txt.append(idea[-1] + " entra")
        sobre = "sobre" if px > media(cierres, 200) else "bajo"
        anotar(c, "REBOTE|" + tk, dia, ahora, f"RSI 2 días {rsi2(cierres):.0f} · {sobre} la media de 200 · " + (", ".join(txt) or "sin cambios"))


# ---------------- resumen para la página ----------------
def pct(o):
    return (o["px_sal"] / o["px_ent"] - 1) * (100 if o["lado"] == "CALL" else -100) - COSTO_PCT


def usd(o):
    return (o["bid_sal"] - o["ask_ent"]) * 100 - COMISION if o["bid_sal"] is not None and o["ask_ent"] else None


def veredicto(v):
    """Criterio fijo: primeras 30 con prima real; total, las dos mitades y total sin las 3 mejores, todos > 0."""
    v = v[:META]
    if len(v) < META:
        return "EN CURSO"
    h = META // 2
    return "APROBADA" if min(sum(v), sum(v[:h]), sum(v[h:]), sum(sorted(v)[:-SIN_MEJORES])) > 0 else "NO APROBADA"


def resumen(c, ahora):
    F = [dict(r) for r in c.execute("SELECT * FROM op ORDER BY t_ent, id")]
    for f in F:
        ok = f["t_sal"] and f["motivo"] != "SIN DATOS"
        f["pct"], f["usd"] = (pct(f), usd(f)) if ok else (None, None)
    G = []
    for k, n in IDEAS.items():
        p = [f["pct"] for f in F if f["idea"] == k and f["pct"] is not None]; u = [f["usd"] for f in F if f["idea"] == k and f["usd"] is not None]
        G.append({"idea": k, "nombre": n, "n": len(p), "ganan": sum(x > 0 for x in p), "pct": sum(p) / len(p) if p else None, "n_usd": len(u),
                  "usd": sum(u) / len(u) if u else None, "usd_total": sum(u) if u else None, "abiertas": sum(f["idea"] == k and not f["t_sal"] for f in F), "estado": veredicto(u)})
    return {"t": int(ahora), "meta": META, "grupos": G, "filas": F[-40:], "revision": [dict(r) for r in c.execute("SELECT * FROM revision ORDER BY clave")]}


def correr(ahora, ped, db, salida):
    z = datetime.fromtimestamp(ahora, ET); dia, minuto = z.date().isoformat(), z.hour * 60 + z.minute
    cierre = 780 if dia in MEDIO_DIA else 960
    if z.weekday() >= 5 or not 570 <= minuto < cierre:
        return False
    c = abrir_db(db)
    try:
        rebote = minuto >= cierre - 3
        if abiertas(c, "=") or MIN_ENTRADA <= minuto < MIN_ENTRADA + ESPERA or rebote:
            P = precios(ped, ahora)
            paso_hueco(c, ped, P, dia, minuto, ahora); c.commit()
            if rebote:
                paso_rebote(c, ped, P, dia, ahora); c.commit()
        publicar(c, ahora, salida)
    finally:
        c.close()
    return True


def publicar(c, ahora, salida):
    with open(salida + ".tmp", "w") as f:
        json.dump(resumen(c, ahora), f, ensure_ascii=False)
    os.replace(salida + ".tmp", salida)


if __name__ == "__main__":
    if "--publicar" in sys.argv:                      # solo rehace el JSON
        con = abrir_db(DB); publicar(con, time.time(), SALIDA); con.close()
    else:
        correr(time.time(), pedir, DB, SALIDA)
