#!/usr/bin/env python3
"""simulador v1.2 — Bot simulador de CallPut Academy (PAPEL: nunca envía órdenes a ningún broker).

Toma CADA gatillo que activa el motor con 1 contrato de opciones:
  - contrato: vencimiento más próximo (0DTE si existe) y el strike más cercano al precio de entrada del motor
  - compra al ASK y vende al BID con cotizaciones reales de Tradier (cuenta de Orlando, solo lectura de mercado)
  - dos formas de salir, sobre el mismo contrato:
      MOTOR    vende cuando el motor cierra el gatillo (stop, final, tiempo…)
      PARCIAL  vende todo en cuanto el motor marca la parcial (si no llega, igual que MOTOR)
  - a las 15:57 ET vende lo que quede abierto
Si el simulador ve un gatillo tarde (se reinició), reconstruye la entrada y la parcial con las velas de 1 min de Tradier
y la marca como "aproximada" (precio de cierre del minuto, no ask/bid).

API (red interna): GET /api/simulador · GET /salud
"""
import json
import os
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
PUERTO = int(os.environ.get("PUERTO", "8750"))
APP_URL = os.environ.get("APP_URL", "http://app:3000")
TOKEN_MOTOR = os.environ.get("REGISTRO_TOKEN_MOTOR", "")
TOKEN_FILE = os.environ.get("TRADIER_TOKEN_FILE", "/run/secrets/tradier")
TRADIER = "https://api.tradier.com/v1/"
DB = os.environ.get("SIM_DB", "/datos/simulador.db")
INTERVALO = int(os.environ.get("SIM_INTERVALO", "15"))
TARDE_MIN = 2            # si se detecta más de 2 min después de la activación, se reconstruye con velas (aproximada)
CIERRE_DIA = 957         # 15:57 ET
ACTIVOS = ("ACTIVADO", "PARCIAL")


def log(*a):
    print(datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def ahora():
    return datetime.now(ET)


def minuto(d):
    return d.hour * 60 + d.minute


# ---------------------------------------------------------------- base
def db():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.executescript("""
    create table if not exists posiciones(
      id integer primary key, clave text unique not null, dia text, tk text, lado text, k text, modo text, senal_at text,
      abierta_ts text, contrato text, vence text, strike real, sub_entrada real, entrada real, aproximada integer default 0,
      plan_parcial real, plan_final real, plan_stop real, parcial_ts text, parcial_prima real, max_bid real,
      ult_bid real, ult_ask real, ult_ts text, estado text default 'ABIERTA', cierre_ts text, cierre_prima real, motivo text);
    """)
    return c


# ---------------------------------------------------------------- fuentes
def tradier(path, **q):
    with open(TOKEN_FILE) as f:
        tok = f.read().strip()
    req = urllib.request.Request(TRADIER + path + "?" + urllib.parse.urlencode(q),
                                 headers={"Authorization": "Bearer " + tok, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"{}")


def lista(x):
    return [] if x is None else (x if isinstance(x, list) else [x])


def leer_motor():
    """Gatillos activos del motor: {clave: datos}. None si no se pudo leer (así nunca cierra posiciones por un fallo)."""
    if not TOKEN_MOTOR:
        return None
    try:
        req = urllib.request.Request(APP_URL + "/interno/estado", headers={"Authorization": "Bearer " + TOKEN_MOTOR})
        with urllib.request.urlopen(req, timeout=8) as r:
            e = json.loads(r.read() or b"{}")
    except Exception as ex:  # noqa: BLE001 — se reintenta en el próximo ciclo
        log("motor:", type(ex).__name__)
        return None
    if not isinstance(e.get("trades"), dict):
        return None
    dia, out = ahora().date().isoformat(), {}
    for tk, T in e["trades"].items():
        for k, v in (T or {}).items():
            if v and v.get("state") in ACTIVOS and v.get("at") and v.get("fill") is not None:
                out[f"{dia}|{tk}|{k}|{v['at']}"] = dict(v, tk=tk, k=k, lado=v.get("side") or k.replace("_RE", ""))
    return out


_cache_exp = {}


def elegir_contrato(tk, lado, precio):
    dia = ahora().date().isoformat()
    if (tk, dia) not in _cache_exp:
        exps = [e for e in lista((tradier("markets/options/expirations", symbol=tk).get("expirations") or {}).get("date")) if e >= dia]
        _cache_exp[(tk, dia)] = min(exps) if exps else None
    vence = _cache_exp[(tk, dia)]
    if not vence:
        return None
    ks = lista((tradier("markets/options/strikes", symbol=tk, expiration=vence).get("strikes") or {}).get("strike"))
    if not ks:
        return None
    k = min(ks, key=lambda s: abs(s - precio))
    sym = f"{tk}{vence[2:4]}{vence[5:7]}{vence[8:10]}{'C' if lado == 'CALL' else 'P'}{int(round(k * 1000)):08d}"
    return sym, vence, k


def cotizar(simbolos):
    if not simbolos:
        return {}
    q = lista((tradier("markets/quotes", symbols=",".join(simbolos)).get("quotes") or {}).get("quote"))
    return {x["symbol"]: x for x in q if x and x.get("symbol")}


def velas(sym, desde):
    j = tradier("markets/timesales", symbol=sym, interval="1min", start=desde.strftime("%Y-%m-%d %H:%M"),
                end=desde.strftime("%Y-%m-%d") + " 16:00", session_filter="open")
    return lista((j.get("series") or {}).get("data"))


def act_ts(v):
    """El motor guarda la apertura de la vela de 3 min de la señal; la activación es al cierre de esa vela."""
    return datetime.fromisoformat(v["at"].replace("Z", "+00:00")).astimezone(ET) + timedelta(minutes=3)


# ---------------------------------------------------------------- lógica
def abrir(c, clave, v):
    P = v.get("plan") or {}
    sel = elegir_contrato(v["tk"], v["lado"], float(v["fill"]))
    if not sel:
        log("sin contrato para", v["tk"]); return
    sym, vence, k = sel
    t_act, aprox, entrada, parcial_ts, parcial_prima = act_ts(v), 0, None, None, None
    if (ahora() - t_act).total_seconds() > TARDE_MIN * 60:      # se vio tarde: reconstruir con velas de 1 min
        aprox = 1
        u, o = velas(v["tk"], t_act), velas(sym, t_act)
        fb = next((b for b in u if b["low"] <= v["fill"] <= b["high"]), u[0] if u else None)
        en = lambda hhmm: next((b for b in o if b["time"][11:16] >= hhmm), None)
        if fb and en(fb["time"][11:16]):
            entrada = en(fb["time"][11:16])["close"]; t_act = datetime.fromisoformat(fb["time"]).replace(tzinfo=ET)
        if v.get("state") == "PARCIAL" and P.get("partial") is not None and fb:
            up = v["lado"] == "CALL"
            pb = next((b for b in u if b["time"] >= fb["time"] and (b["high"] >= P["partial"] if up else b["low"] <= P["partial"])), None)
            if pb and en(pb["time"][11:16]):
                parcial_prima, parcial_ts = en(pb["time"][11:16])["close"], pb["time"]
    if entrada is None:
        q = cotizar([sym]).get(sym) or {}
        entrada = q.get("ask") or q.get("last")
        if not entrada:
            log("sin precio para", sym); return
    c.execute("""insert or ignore into posiciones(clave,dia,tk,lado,k,modo,senal_at,abierta_ts,contrato,vence,strike,sub_entrada,entrada,aproximada,
                 plan_parcial,plan_final,plan_stop,parcial_ts,parcial_prima,max_bid) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (clave, clave[:10], v["tk"], v["lado"], v["k"], v.get("mode"), v["at"], t_act.isoformat(timespec="seconds"), sym, vence, k,
               v["fill"], entrada, aprox, P.get("partial"), P.get("final"), P.get("stop"), parcial_ts, parcial_prima, parcial_prima))
    log(f"abre {v['tk']} {v['lado']} {sym} a {entrada:.2f}" + (" (aprox.)" if aprox else ""))


def ciclo(c):
    n = ahora()
    if n.weekday() >= 5 or not (570 <= minuto(n) < 960):
        return
    activos = leer_motor()
    abiertas = c.execute("select * from posiciones where estado='ABIERTA'").fetchall()
    if activos is not None and minuto(n) < CIERRE_DIA:
        vistas = {r["clave"] for r in c.execute("select clave from posiciones where dia=?", (n.date().isoformat(),))}
        for clave, v in activos.items():
            if clave not in vistas:
                try:
                    abrir(c, clave, v)
                except Exception as ex:  # noqa: BLE001 — un contrato raro no detiene a los demás
                    log("abrir", v["tk"], type(ex).__name__, str(ex)[:120])
        c.commit()
        abiertas = c.execute("select * from posiciones where estado='ABIERTA'").fetchall()
    if not abiertas:
        return
    Q = cotizar(sorted({r["contrato"] for r in abiertas}))
    ts = n.isoformat(timespec="seconds")
    for r in abiertas:
        q = Q.get(r["contrato"])
        if not q:
            continue
        bid, ask = q.get("bid") or 0.0, q.get("ask") or 0.0
        c.execute("update posiciones set ult_bid=?, ult_ask=?, ult_ts=?, max_bid=max(coalesce(max_bid,0),?) where id=?", (bid, ask, ts, bid, r["id"]))
        v = (activos or {}).get(r["clave"])
        if v and v.get("state") == "PARCIAL" and r["parcial_ts"] is None:
            c.execute("update posiciones set parcial_ts=?, parcial_prima=? where id=?", (ts, bid, r["id"]))
            log(f"parcial {r['tk']} {r['contrato']} bid {bid:.2f}")
        motivo = None
        if minuto(n) >= CIERRE_DIA:
            motivo = "cierre del día (15:57)"
        elif activos is not None and r["clave"] not in activos:
            motivo = "el motor cerró el gatillo"
        if motivo:
            c.execute("update posiciones set estado='CERRADA', cierre_ts=?, cierre_prima=?, motivo=? where id=?", (ts, bid, motivo, r["id"]))
            log(f"cierra {r['tk']} {r['contrato']} bid {bid:.2f} · {motivo}")
    c.commit()


def bucle():
    log(f"simulador v1 · cada {INTERVALO} s · solo papel, nunca envía órdenes")
    while True:
        c = db()
        try:
            ciclo(c)
        except Exception as ex:  # noqa: BLE001 — el servicio sigue y lo reintenta
            log("ciclo:", type(ex).__name__, str(ex)[:200])
        finally:
            c.close()
        time.sleep(INTERVALO)


# ---------------------------------------------------------------- resultados
def ganancias(r):
    """US$ por contrato (×100) con las dos salidas. Abiertas: valor si se vendiera ahora al bid."""
    salida = r["cierre_prima"] if r["estado"] == "CERRADA" else r["ult_bid"]
    m = None if salida is None else round((salida - r["entrada"]) * 100, 2)
    p = round((r["parcial_prima"] - r["entrada"]) * 100, 2) if r["parcial_prima"] is not None else m
    return m, p


def resumen(filas):
    out = {}
    for nom, i in (("motor", 0), ("parcial", 1)):
        g = [x[i] for x in filas if x[i] is not None]
        out[nom] = {"n": len(g), "usd": round(sum(g), 2), "ganadoras": sum(1 for x in g if x > 0)}
    return out


def estado_api():
    c = db()
    try:
        n = ahora(); hoy = n.date().isoformat(); lunes = (n.date() - timedelta(days=n.weekday())).isoformat()
        todas = c.execute("select * from posiciones order by abierta_ts").fetchall()
        G = [(r, *ganancias(r)) for r in todas]
        pos = []
        for r, m, p in G:
            if r["dia"] != hoy:
                continue
            d = {k: r[k] for k in ("tk", "lado", "modo", "contrato", "vence", "strike", "sub_entrada", "entrada", "aproximada", "abierta_ts",
                                   "parcial_ts", "parcial_prima", "max_bid", "ult_bid", "ult_ask", "estado", "cierre_ts", "cierre_prima", "motivo",
                                   "plan_parcial", "plan_final")}
            pos.append(dict(d, usd_motor=m, usd_parcial=p))
        dias = {}
        for r, m, p in G:
            dias.setdefault(r["dia"], []).append((m, p))
        return {"generado": n.isoformat(timespec="seconds"), "mercado": n.weekday() < 5 and 570 <= minuto(n) < 960,
                "hoy": resumen([(m, p) for r, m, p in G if r["dia"] == hoy]), "semana": resumen([(m, p) for r, m, p in G if r["dia"] >= lunes]),
                "total": resumen([(m, p) for r, m, p in G]), "desde": todas[0]["dia"] if todas else None,
                "dias": [{"dia": d, **resumen(v)} for d, v in sorted(dias.items())[-20:]], "posiciones": list(reversed(pos)),
                "apertura": apertura_api(G, pos, hoy, lunes),   # academy-radar v1
                "plan": plan_api(todas, G, hoy, lunes, n.isoformat(timespec="seconds")),   # plan-1230 v1
                "capital_hoy": capital([r for r, _, _ in G if r["dia"] == hoy], n.isoformat(timespec="seconds")) if any(r["dia"] == hoy for r, _, _ in G) else None,
                "por_ticker": sorted(({"tk": tk, **resumen([(m, p) for r, m, p in G if r["tk"] == tk])} for tk in {r["tk"] for r, _, _ in G}),
                                     key=lambda x: -x["parcial"]["usd"]),   # simulador v1.1: resumen por ticker desde el inicio
                "reglas": "1 contrato por gatillo · vencimiento más próximo · strike más cercano · compra al ask, vende al bid · papel"}
    finally:
        c.close()


def apertura_api(G, pos, hoy, lunes):
    """Solo las rupturas del premercado (9:30–9:45), que son las que siguen en CallPut Academy. academy-radar v1"""
    A = [(r, m, p) for r, m, p in G if r["modo"] == "PREMERCADO"]
    return {"hoy": resumen([(m, p) for r, m, p in A if r["dia"] == hoy]), "semana": resumen([(m, p) for r, m, p in A if r["dia"] >= lunes]),
            "total": resumen([(m, p) for r, m, p in A]), "desde": A[0][0]["dia"] if A else None,
            "posiciones": [x for x in reversed(pos) if x["modo"] == "PREMERCADO"]}


# ---------------------------------------------------------------- plan-1230 v1: cuenta "Plan 12:30" (filtro de las mismas posiciones)
PLAN = {"nombre": "Plan 12:30", "tickers": ["SPY", "QQQ", "IWM", "MSFT", "AAPL"], "hasta": "12:30",
        "reglas": "SPY, QQQ, IWM, MSFT, AAPL · entradas hasta las 12:30 ET · 0DTE · vende todo en la parcial (si no la toca, cuando cierra el motor)"}


def en_plan(r):
    return r["tk"] in PLAN["tickers"] and (r["abierta_ts"] or "")[11:16] <= PLAN["hasta"] and r["vence"] == r["dia"]


def capital(filas, ahora_iso):
    """Máximo capital comprometido a la vez y máximo de posiciones a la vez (la plata de una venta se reusa en el día)."""
    ev = []
    for r in filas:
        fin = r["parcial_ts"] or r["cierre_ts"] or ahora_iso
        ev += [(r["abierta_ts"], 1, r["entrada"] * 100), (fin, -1, r["entrada"] * 100)]
    n = c = mn = mc = 0
    for _, k, v in sorted(ev, key=lambda e: (e[0], e[1])):
        n += k; c += k * v; mn = max(mn, n); mc = max(mc, c)
    return {"max_usd": round(mc), "max_pos": mn, "primas_usd": round(sum(r["entrada"] * 100 for r in filas))}


def plan_api(todas, G, hoy, lunes, ahora_iso):
    P = [(r, m, p) for r, m, p in G if en_plan(r)]
    dias = {}
    for r, m, p in P:
        dias.setdefault(r["dia"], []).append((r, p))
    porDia = [{"dia": d, "usd": round(sum(p for _, p in v if p is not None), 2), "n": len(v), "ganadoras": sum(1 for _, p in v if p and p > 0),
               **capital([r for r, _ in v], ahora_iso)} for d, v in sorted(dias.items())]
    sel = lambda f: [p for r, m, p in P if f(r) and p is not None]
    res = lambda L: {"n": len(L), "usd": round(sum(L), 2), "ganadoras": sum(1 for x in L if x > 0)}
    hoyP = [(r, p) for r, m, p in P if r["dia"] == hoy]
    return {"nombre": PLAN["nombre"], "reglas": PLAN["reglas"], "hoy": res(sel(lambda r: r["dia"] == hoy)),
            "semana": res(sel(lambda r: r["dia"] >= lunes)), "total": res(sel(lambda r: True)),
            "capital_hoy": capital([r for r, _ in hoyP], ahora_iso) if hoyP else None,
            "capital_max": max((d["max_usd"] for d in porDia), default=0), "dias": porDia[-20:],
            "posiciones": [{"tk": r["tk"], "lado": r["lado"], "contrato": r["contrato"], "abierta_ts": r["abierta_ts"], "entrada": r["entrada"],
                            "parcial_prima": r["parcial_prima"], "parcial_ts": r["parcial_ts"], "estado": r["estado"], "usd": p} for r, p in hoyP]}


class H(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        p = self.path.split("?")[0]
        if p == "/salud":
            return self._enviar(200, {"ok": True})
        if p == "/api/simulador":
            try:
                return self._enviar(200, estado_api())
            except Exception as ex:  # noqa: BLE001
                log("api:", type(ex).__name__, str(ex)[:120]); return self._enviar(500, {"error": "error interno"})
        return self._enviar(404, {"error": "no"})

    def _enviar(self, codigo, d):
        b = json.dumps(d, ensure_ascii=False).encode()
        self.send_response(codigo); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    db().close()
    threading.Thread(target=bucle, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PUERTO), H).serve_forever()
