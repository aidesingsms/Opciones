#!/usr/bin/env python3
"""reporte v1 — Reporte semanal de trades reales de E*TRADE (solo lectura) para Orlando.

- Lee las transacciones de la semana desde el servicio "etrade" (MCP de solo lectura).
- Las cruza con las señales que Vigía ENVIÓ (bot.db + registro.db, en solo lectura).
- Revisa su plan de riesgo (máx por trade y máx diario).
- Manda el resumen por Telegram (solo sendMessage; Vigía es el único que lee getUpdates).

Uso:
  python reporte.py                 # servicio: espera al viernes a la hora del config
  python reporte.py --ahora         # genera y envía ya (semana en curso)
  python reporte.py --ahora --semana-pasada
  python reporte.py --ahora --no-enviar   # solo imprime
  python reporte.py --anual               # regenera el dashboard anual (/reporte/)
"""
import collections
import datetime as dt
import json
import os
import sqlite3
import sys
import time
import tomllib
import urllib.request
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
DIR_CFG = os.environ.get("REPORTE_CFG", "/config/config.toml")
ESTADO = os.environ.get("REPORTE_ESTADO", "/datos/estado.json")
TOKEN_MCP = os.environ.get("ETRADE_TOKEN_FILE", "/etrade/mcp_token")
ETRADE_URL = os.environ.get("ETRADE_URL", "http://etrade:8080")
BOT_DB = os.environ.get("BOT_DB", "/bot/bot.db")


def log(*a):
    print(dt.datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S"), "[reporte]", *a, flush=True)


def cfg():
    base = {"dia": 5, "hora": "16:30", "reintentar_hasta": "23:30", "max_por_trade": 200.0,
            "max_diario": 450.0, "ventana_senal_min": 30, "enviar_telegram": True,
            "entrada_desde": "10:00", "entrada_hasta": "14:00", "cumplimiento_desde": "2026-12-23",
            "anual_hora": "16:30"}
    try:
        with open(DIR_CFG, "rb") as f:
            base.update(tomllib.load(f).get("reporte", {}))
    except FileNotFoundError:
        pass
    return base


# ───────────── E*TRADE vía MCP (servicio etrade) ─────────────
class SinSesion(Exception):
    pass


def mcp(nombre, args, intentos=6):
    token = open(TOKEN_MCP).read().strip()
    url = f"{ETRADE_URL}/etrade-mcp/{token}/mcp"
    cuerpo = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                         "params": {"name": nombre, "arguments": args}}).encode()
    ultimo = ""
    for i in range(intentos):
        req = urllib.request.Request(url, data=cuerpo, method="POST", headers={
            "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                res = json.loads(r.read().decode()).get("result") or {}
        except Exception as e:  # noqa: BLE001
            ultimo = str(e)
            time.sleep(2 + 3 * i)
            continue
        texto = "".join(c.get("text", "") for c in res.get("content", []))
        if not res.get("isError"):
            return json.loads(texto)
        if "no está activa" in texto or "expired" in texto or "token" in texto.lower() and "missing" in texto.lower():
            raise SinSesion(texto)
        ultimo = texto[:200]
        time.sleep(2 + 3 * i)  # E*TRADE a veces tarda: reintento
    raise RuntimeError(f"{nombre} falló: {ultimo}")


def cuentas():
    d = mcp("etrade_list_accounts", {})
    lst = d["AccountListResponse"]["Accounts"]["Account"]
    lst = lst if isinstance(lst, list) else [lst]
    return [a for a in lst if a.get("accountStatus") == "ACTIVE"]


def transacciones(key, desde, hasta):
    """Todas las transacciones del rango (pagina con marker; tolera el 'moreTransactions' poco fiable)."""
    vistas, salida, marker = set(), [], None
    for _ in range(40):
        args = {"accountIdKey": key, "startDate": desde.strftime("%m%d%Y"),
                "endDate": hasta.strftime("%m%d%Y"), "count": 15}
        if marker:
            args["marker"] = marker
        d = mcp("etrade_list_transactions", args).get("TransactionListResponse", {})
        lote = d.get("Transaction") or []
        lote = lote if isinstance(lote, list) else [lote]
        nuevas = [t for t in lote if t["transactionId"] not in vistas]
        for t in nuevas:
            vistas.add(t["transactionId"])
            salida.append(t)
        marker = d.get("marker")
        if not nuevas or not marker:
            break
    return salida


def balance(key):
    try:
        b = mcp("etrade_get_balance", {"accountIdKey": key})["BalanceResponse"]
        return b.get("Computed", {}).get("RealTimeValues", {}).get("totalAccountValue")
    except Exception:  # noqa: BLE001
        return None


# ───────────── Señales de Vigía ─────────────
def ro(ruta):
    return sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)


def senales_enviadas(desde, hasta):
    """[(ts_envio, ticker, direccion, gatillo_id)] de señales que Vigía mandó a Telegram."""
    out = []
    try:
        import shutil
        import tempfile
        tmp = tempfile.mkdtemp()
        for suf in ("", "-wal", "-shm"):
            if os.path.exists(BOT_DB + suf):
                shutil.copy2(BOT_DB + suf, os.path.join(tmp, "bot.db" + suf))
        b = ro(os.path.join(tmp, "bot.db"))
        b.row_factory = sqlite3.Row
        filas = b.execute("""select ts, ticker, direccion, gatillo_id from decisiones
                             where tipo='SENAL' and aprobada=1 and gatillo_id is not null""").fetchall()
    except Exception as e:  # noqa: BLE001
        log("no pude leer bot.db:", e)
        return out
    for f in filas:
        try:
            t = dt.datetime.fromisoformat(str(f["ts"]))
            t = t if t.tzinfo else t.replace(tzinfo=ET)
            t = t.astimezone(ET)
        except Exception:  # noqa: BLE001
            continue
        if desde <= t.date() <= hasta:
            out.append((t, str(f["ticker"] or "").upper(), str(f["direccion"] or "").upper(), f["gatillo_id"]))
    return out


# ───────────── Análisis ─────────────
def posiciones(txs):
    """Agrupa por contrato y día ET → posiciones (P&L con comisiones)."""
    g = collections.OrderedDict()
    for t in sorted(txs, key=lambda x: x["transactionDate"]):
        if t.get("transactionType") not in ("Bought To Open", "Sold To Close", "Sold Short", "Bought To Cover",
                                            "Option Expired", "Option Assigned", "Bought", "Sold"):
            # "Bought"/"Sold": opciones del mismo día que E*TRADE aún no asentó como To Open/To Close
            continue
        b = t.get("brokerage") or {}
        p = b.get("product") or {}
        ts = dt.datetime.fromtimestamp(t["transactionDate"] / 1000, ET)
        k = (ts.date(), p.get("symbol"), p.get("callPut"), p.get("strikePrice"),
             f'{p.get("expiryMonth")}/{p.get("expiryDay")}')
        x = g.setdefault(k, {"dia": ts.date(), "ticker": p.get("symbol"), "lado": p.get("callPut"),
                             "strike": p.get("strikePrice"), "venc": k[4], "pnl": 0.0, "fees": 0.0,
                             "q": 0, "t0": ts, "t1": ts, "costo": 0.0, "fills": 0})
        x["pnl"] += float(t.get("amount") or 0)
        x["fees"] += float(b.get("fee") or 0)
        x["q"] += int(b.get("quantity") or 0)
        x["fills"] += 1
        if float(t.get("amount") or 0) < 0:
            x["costo"] += -float(t["amount"])
        x["t0"], x["t1"] = min(x["t0"], ts), max(x["t1"], ts)
    return list(g.values())


def cruzar(pos, senales, ventana):
    """Marca cada posición con la señal de Vigía (mismo ticker y lado, dentro de 'ventana' min antes de entrar)."""
    for x in pos:
        x["senal"] = None
        cand = [s for s in senales if s[1] == (x["ticker"] or "").upper() and s[2] == (x["lado"] or "").upper()
                and dt.timedelta(minutes=-2) <= x["t0"] - s[0] <= dt.timedelta(minutes=ventana)]
        if cand:
            x["senal"] = max(cand, key=lambda s: s[0])
    usadas = {x["senal"] for x in pos if x["senal"]}
    no_tomadas = [s for s in senales if s not in usadas]
    return no_tomadas


DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def dd(d):
    return f"{DIAS[d.weekday()]} {d.day:02d}"


def nk(v):
    return f"{v:g}" if isinstance(v, (int, float)) else str(v)


def fmt(v):
    return f"{'+' if v >= 0 else '−'}${abs(v):,.2f}"


def nota_cumplimiento(ac, desde, hasta, c):
    """Sección de cumplimiento. Si falla, lo dice en el mensaje y el resto del reporte sale igual."""
    try:
        import cumplimiento
        return cumplimiento.seccion(ac, desde, hasta, c)
    except SinSesion:
        raise
    except Exception as ex:  # noqa: BLE001
        log("cumplimiento falló:", type(ex).__name__, ex)
        return ["\nCUMPLIMIENTO DE TUS REGLAS", "⚠️ No se pudo calcular esta semana."]


def armar(desde, hasta, c):
    ac = cuentas()
    txs, bal, abiertas = [], 0.0, []
    for a in ac:
        tt = transacciones(a["accountIdKey"], desde, hasta)
        txs += tt
        v = balance(a["accountIdKey"])
        bal += v or 0
    pos = posiciones(txs)
    abiertas = [x for x in pos if x["q"] != 0]
    pos_c = [x for x in pos if x["q"] == 0]
    sen = senales_enviadas(desde, hasta)
    no_tomadas = cruzar(pos_c, sen, int(c["ventana_senal_min"]))
    otros = [t for t in txs if t.get("transactionType") not in
             ("Bought To Open", "Sold To Close", "Bought", "Sold", "Transfer")]

    L = [f"📊 REPORTE SEMANAL E*TRADE · {desde:%d/%m} – {hasta:%d/%m}"]
    if not pos_c:
        L.append("\nSin trades cerrados esta semana.")
    else:
        tot = sum(x["pnl"] for x in pos_c)
        fees = sum(x["fees"] for x in pos_c)
        W = [x["pnl"] for x in pos_c if x["pnl"] > 0]
        P = [x["pnl"] for x in pos_c if x["pnl"] <= 0]
        pf = (sum(W) / -sum(P)) if P and sum(P) else float("inf")
        L += [f"\nRESULTADO: {fmt(tot)} neto (comisiones ${fees:,.2f})",
              f"Posiciones {len(pos_c)} · {len(W)} gan / {len(P)} per ({100 * len(W) / len(pos_c):.0f}%)",
              f"Prom. gan {fmt(sum(W) / len(W)) if W else '—'} · prom. per {fmt(sum(P) / len(P)) if P else '—'} · PF {pf:.2f}"]
        if bal:
            L.append(f"Valor de la cuenta hoy: ${bal:,.2f}")

        L.append("\nPOR DÍA")
        dias = collections.OrderedDict()
        for x in pos_c:
            dias.setdefault(x["dia"], []).append(x)
        for d, v in dias.items():
            s = sum(x["pnl"] for x in v)
            L.append(f"{dd(d)}  {fmt(s):>11}  n={len(v)} gan={sum(x['pnl'] > 0 for x in v)}")

        L.append("\nPOR TICKER")
        tk = collections.defaultdict(list)
        for x in pos_c:
            tk[x["ticker"]].append(x["pnl"])
        for k, v in sorted(tk.items(), key=lambda z: -sum(z[1])):
            L.append(f"{k:6} {fmt(sum(v)):>11}  {sum(p > 0 for p in v)}/{len(v)}")

        lados = collections.defaultdict(list)
        hrs = collections.defaultdict(list)
        for x in pos_c:
            lados[x["lado"]].append(x["pnl"])
            hrs[x["t0"].hour].append(x["pnl"])
        L.append("\nCALL / PUT")
        for k, v in lados.items():
            L.append(f"{k:5} {fmt(sum(v)):>11}  {sum(p > 0 for p in v)}/{len(v)}")
        L.append("\nPOR HORA DE ENTRADA")
        for h in sorted(hrs):
            v = hrs[h]
            L.append(f"{h:02d}:00 {fmt(sum(v)):>11}  {sum(p > 0 for p in v)}/{len(v)}")

        # Vigía
        con = [x for x in pos_c if x["senal"]]
        sin = [x for x in pos_c if not x["senal"]]
        L.append("\nVS. SEÑALES DE VIGÍA")
        L.append(f"Siguiendo señal: {len(con)} · {fmt(sum(x['pnl'] for x in con)) if con else '—'}")
        L.append(f"Por tu cuenta:   {len(sin)} · {fmt(sum(x['pnl'] for x in sin)) if sin else '—'}")
        L.append(f"Señales enviadas: {len(sen)} · no tomadas: {len(no_tomadas)}")

        # Plan de riesgo
        L.append("\nPLAN DE RIESGO")
        rot = [x for x in pos_c if x["pnl"] < -float(c["max_por_trade"])]
        dias_mal = [(d, sum(x["pnl"] for x in v)) for d, v in dias.items()
                    if sum(x["pnl"] for x in v) < -float(c["max_diario"])]
        if not rot and not dias_mal:
            L.append("✅ Sin trades ni días fuera del plan")
        for x in rot:
            L.append(f"⚠️ {dd(x['dia'])} {x['t0']:%H:%M} {x['ticker']} {x['lado']} {nk(x['strike'])}: {fmt(x['pnl'])} "
                     f"(> ${float(c['max_por_trade']):.0f} por trade)")
        for d, s in dias_mal:
            L.append(f"⚠️ {dd(d)}: {fmt(s)} en el día (> ${float(c['max_diario']):.0f})")

        L += nota_cumplimiento(ac, desde, hasta, c)

        s = sorted(pos_c, key=lambda x: x["pnl"])
        L.append("\nMEJORES")
        for x in s[::-1][:3]:
            L.append(f"{dd(x['dia'])} {x['t0']:%H:%M} {x['ticker']} {x['lado']} {nk(x['strike'])} {fmt(x['pnl'])}"
                     f"{' · señal ✓' if x['senal'] else ''}")
        L.append("PEORES")
        for x in s[:3]:
            L.append(f"{dd(x['dia'])} {x['t0']:%H:%M} {x['ticker']} {x['lado']} {nk(x['strike'])} {fmt(x['pnl'])}"
                     f"{' · señal ✓' if x['senal'] else ''}")

    if abiertas:
        L.append("\nABIERTAS / SIN CERRAR EN EL MISMO DÍA")
        for x in abiertas:
            L.append(f"{dd(x['dia'])} {x['ticker']} {x['lado']} {nk(x['strike'])} venc {x['venc']} · cant {x['q']:+d}")
    if otros:
        L.append(f"\nOtros movimientos no contados: {len(otros)} (transferencias, dividendos, etc.)")
    L.append("\nP&L por contrato y día (varias entradas/salidas del mismo contrato = 1 posición). Solo lectura.")
    return "\n".join(L)


# ───────────── Telegram (solo sendMessage) ─────────────
def telegram(texto):
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not tok or not chat:
        log("sin TELEGRAM_*: no se envía")
        return False
    partes, cur = [], ""
    for linea in texto.split("\n"):
        if len(cur) + len(linea) + 1 > 3800:
            partes.append(cur)
            cur = ""
        cur += linea + "\n"
    partes.append(cur)
    for p in partes:
        cuerpo = json.dumps({"chat_id": chat, "text": p, "disable_web_page_preview": True}).encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendMessage", data=cuerpo,
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=20).read()
    return True


# ───────────── Programación ─────────────
def semana(hoy, pasada=False):
    lunes = hoy - dt.timedelta(days=hoy.weekday())
    if pasada:
        lunes -= dt.timedelta(days=7)
        return lunes, lunes + dt.timedelta(days=4)
    return lunes, hoy


def leer_estado():
    try:
        return json.load(open(ESTADO))
    except Exception:  # noqa: BLE001
        return {}


def guardar_estado(e):
    os.makedirs(os.path.dirname(ESTADO), exist_ok=True)
    json.dump(e, open(ESTADO, "w"))


def correr(enviar=True, pasada=False):
    c = cfg()
    hoy = dt.date.fromisoformat(os.environ["REPORTE_HOY"]) if os.environ.get("REPORTE_HOY") else dt.datetime.now(ET).date()
    desde, hasta = semana(hoy, pasada)
    texto = armar(desde, hasta, c)
    print(texto, flush=True)
    if enviar and c.get("enviar_telegram", True):
        telegram(texto)
        log("reporte enviado por Telegram")
    os.makedirs("/datos", exist_ok=True)
    try:
        open(f"/datos/reporte-{hasta:%Y-%m-%d}.txt", "w").write(texto)
    except OSError:
        pass
    return texto


def ultimo_cierre(ahora, hora):
    """Último día hábil (lun-vie) cuya hora de actualización ya pasó."""
    d = ahora.date()
    if ahora.strftime("%H:%M") < hora:
        d -= dt.timedelta(days=1)
    while d.isoweekday() > 5:
        d -= dt.timedelta(days=1)
    return d


def anual_diario(e, ahora, c):
    """diario v1 — Regenera el dashboard una vez por cierre. Si falla (p. ej. sin sesión de E*TRADE)
    reintenta cada 30 min, también al día siguiente, hasta ponerse al día."""
    cierre = ultimo_cierre(ahora, c["anual_hora"]).isoformat()
    if e.get("anual_hecho") == cierre or ahora.timestamp() < e.get("anual_proximo", 0):
        return
    try:
        import anual
        anual.generar()
        e["anual_hecho"] = cierre
    except Exception as ex:  # noqa: BLE001
        log("dashboard pendiente, reintento en 30 min:", ex)
        e["anual_proximo"] = ahora.timestamp() + 1800
    guardar_estado(e)


PUERTO_WEB = int(os.environ.get("REPORTE_PUERTO", "8300"))


def servidor_web():
    """Sirve /reporte/ (anual.html) y /reporte/anual.json. El login lo pone Caddy (forward_auth del panel)."""
    import http.server
    import threading
    rutas = {"/reporte": ("anual.html", "text/html; charset=utf-8"),
             "/reporte/": ("anual.html", "text/html; charset=utf-8"),
             "/reporte/anual.json": ("anual.json", "application/json; charset=utf-8")}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            ruta = rutas.get(self.path.split("?")[0])
            if not ruta:
                self.send_error(404)
                return
            try:
                with open(os.path.join("/datos", ruta[0]), "rb") as f:
                    cuerpo = f.read()
            except FileNotFoundError:
                self.send_error(404, "Todavía no hay dashboard")
                return
            self.send_response(200)
            self.send_header("Content-Type", ruta[1])
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("0.0.0.0", PUERTO_WEB), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log(f"web del dashboard en :{PUERTO_WEB}/reporte/")


def servicio():
    log("servicio iniciado")
    servidor_web()
    while True:
        try:
            c = cfg()
            ahora = dt.datetime.now(ET)
            hm = ahora.strftime("%H:%M")
            e = leer_estado()
            clave = ahora.strftime("%Y-%m-%d")
            if ahora.isoweekday() == int(c["dia"]) and c["hora"] <= hm <= c["reintentar_hasta"] \
                    and e.get("enviado") != clave and time.time() >= e.get("proximo", 0):
                try:
                    correr()
                    e["enviado"] = clave
                except SinSesion:
                    log("sin sesión de E*TRADE; reintento en 30 min")
                    if e.get("aviso") != clave:
                        telegram("📊 Reporte semanal: la sesión de E*TRADE no está activa. Escribe /etrade en Vigía; "
                                 f"lo reintento cada 30 min hasta las {c['reintentar_hasta']}.")
                        e["aviso"] = clave
                    e["proximo"] = time.time() + 1800
                except Exception as ex:  # noqa: BLE001
                    log("error:", ex)
                    e["proximo"] = time.time() + 1800
                guardar_estado(e)
            anual_diario(e, ahora, c)
        except Exception as ex:  # noqa: BLE001
            log("error en el ciclo:", ex)
        time.sleep(60)


if __name__ == "__main__":
    a = sys.argv[1:]
    if "--anual" in a:
        import anual
        try:
            anual.generar()
        except SinSesion:
            print("La sesión de E*TRADE no está activa: escribe /etrade en Vigía y vuelve a intentarlo.")
            sys.exit(2)
    elif "--ahora" in a:
        try:
            correr(enviar="--no-enviar" not in a, pasada="--semana-pasada" in a)
        except SinSesion:
            print("La sesión de E*TRADE no está activa: escribe /etrade en Vigía y vuelve a intentarlo.")
            sys.exit(2)
    else:
        servicio()
