"""Estrategia del video (pedido de Orlando 18-dic): entrar TEMPRANO en la ventana del lado al que se inclina el modelo
y vender al llegar a un precio objetivo (TP, p. ej. 0.80) en vez de esperar el cierre. Solo lectura.
Uso: ssh narrador python3 - < temprano_tp.py
· Ventanas KXBTC15M liquidadas con precio de BTC guardado (pm_precios.csv, desde el 12-dic).
· p del lado: mismo modelo del bot (kalshi/modelo.py) con el objetivo oficial de Kalshi.
· Entrada al final del minuto 1, 2 o 3, al precio de compra del lado en Kalshi (cierre de la vela de 1 min).
· Salida: si en un minuto posterior el mejor comprador del lado llega al TP, se vende al TP; si no, al cierre (1 o 0).
· Comisión de Kalshi al entrar y al salir (0.07 × P × (1 − P) por contrato). Resultado escalado a 20 USD por entrada.
Aproximaciones: velas de 1 min (sin el segundo exacto) y llenado supuesto al precio de la vela."""
import bisect, calendar, csv, json, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone

sys.path.insert(0, "/opt/polymarket/kalshi")
import modelo  # noqa: E402

B = "https://api.elections.kalshi.com/trade-api/v2"


def get(r, p):
    for i in range(4):
        try:
            q = urllib.request.Request(B + r + "?" + urllib.parse.urlencode(p), headers={"User-Agent": "kalshi-estudio/1"})
            return json.loads(urllib.request.urlopen(q, timeout=20).read())
        except Exception:
            time.sleep(5 * (i + 1))
    return {}


T, PX = [], []
for r in csv.DictReader(open("/opt/polymarket/datos/pm_precios.csv")):
    if r["px"]:
        T.append(datetime.strptime(r["ts_utc"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()); PX.append(float(r["px"]))
o = sorted(range(len(T)), key=T.__getitem__); T = [T[i] for i in o]; PX = [PX[i] for i in o]
desde = T[0] + 3600


def velas_hasta(t):
    out = []
    for k in range(62, 0, -1):
        fin = (int(t) // 60 - k + 1) * 60
        i = bisect.bisect_right(T, fin) - 1
        if i >= 0 and fin - T[i] < 60:
            out.append({"t": fin * 1000, "c": PX[i]})
    return out


def px_en(t):
    i = bisect.bisect_right(T, t) - 1
    return PX[i] if i >= 0 and t - T[i] < 30 else None


# mercados liquidados
M, cur = [], None
while True:
    p = {"series_ticker": "KXBTC15M", "status": "settled", "limit": 200}
    if cur:
        p["cursor"] = cur
    d = get("/markets", p); M += d.get("markets", []); cur = d.get("cursor"); time.sleep(0.5)
    fins = [calendar.timegm(time.strptime(m["close_time"][:19], "%Y-%m-%dT%H:%M:%S")) for m in d.get("markets", [])]
    if not cur or (fins and min(fins) < desde):
        break
V = []
for m in M:
    if m.get("result") not in ("yes", "no") or m.get("floor_strike") is None:
        continue
    fin = calendar.timegm(time.strptime(m["close_time"][:19], "%Y-%m-%dT%H:%M:%S")); ini = fin - 900
    if ini < desde or fin > T[-1]:
        continue
    C = get(f"/series/KXBTC15M/markets/{m['ticker']}/candlesticks", {"start_ts": ini, "end_ts": fin, "period_interval": 1}).get("candlesticks", [])
    time.sleep(0.35)
    vel = {c["end_period_ts"]: c for c in C}
    V.append({"tk": m["ticker"], "ini": ini, "fin": fin, "strike": float(m["floor_strike"]), "up_gana": m["result"] == "yes", "vel": vel})
print(f"ventanas con datos: {len(V)}")


def f(x, k1, k2, defecto=None):
    try:
        return float((x.get(k1) or {}).get(k2))
    except (TypeError, ValueError):
        return defecto


def com(px):
    return 0.07 * px * (1 - px)


def simular(w, minuto, umbral, tp, precio_max):
    t = w["ini"] + 60 * minuto
    px = px_en(t)
    v = velas_hasta(t)
    c = w["vel"].get(t)
    if px is None or len(v) < 10 or not c:
        return None
    p_up = modelo.prob_up(px, w["strike"], v, (w["fin"] - t) * 1000)
    up = p_up >= 0.5
    p_lado = p_up if up else 1 - p_up
    if p_lado < umbral:
        return None
    entrada = f(c, "yes_ask", "close_dollars") if up else (1 - f(c, "yes_bid", "close_dollars", 1))
    if entrada is None or not 0.05 < entrada <= precio_max:
        return None
    gana = w["up_gana"] == up
    salida, toco = (1.0 if gana else 0.0), False
    if tp:
        for k in range(minuto + 1, 16):
            ck = w["vel"].get(w["ini"] + 60 * k)
            if not ck:
                continue
            alto = f(ck, "yes_bid", "high_dollars", 0) if up else 1 - f(ck, "yes_ask", "low_dollars", 1)
            if alto >= tp:
                salida, toco = tp, True
                break
    pnl = salida - entrada - com(entrada) - (com(salida) if toco else 0)
    return {"pnl": pnl, "gana": gana, "toco": toco, "entrada": entrada, "escala": 20 / entrada, "dia": datetime.utcfromtimestamp(w["ini"]).strftime("%m-%d")}


def resumen(R, nom):
    if not R:
        print(f"  {nom:<46} n=  0"); return
    n = len(R)
    print(f"  {nom:<46} n={n:3d}  cierre a favor {100 * sum(x['gana'] for x in R) / n:5.1f}%  tocó TP {100 * sum(x['toco'] for x in R) / n:5.1f}%"
          f"  entrada media {sum(x['entrada'] for x in R) / n:.2f}  PnL/contrato {sum(x['pnl'] for x in R) / n:+.3f}  ×20 USD {sum(x['pnl'] * x['escala'] for x in R):+8.2f}")


print("\nEntrada al final del minuto N, del lado al que se inclina el modelo (p ≥ umbral), precio de entrada ≤ 0.75")
for minuto in (1, 2, 3):
    for umbral in (0.55, 0.65):
        print(f" minuto {minuto} · p ≥ {umbral}:")
        for tp in (None, 0.75, 0.80, 0.85):
            R = [x for x in (simular(w, minuto, umbral, tp, 0.75) for w in V) if x]
            resumen(R, "sin TP (al cierre)" if tp is None else f"TP {tp:.2f}")
print("\nEstabilidad (minuto 2, p ≥ 0.55, TP 0.80) por mitades de días:")
dias = sorted({datetime.utcfromtimestamp(w["ini"]).strftime("%m-%d") for w in V})
for D in (dias[:len(dias) // 2], dias[len(dias) // 2:]):
    R = [x for x in (simular(w, 2, 0.55, 0.80, 0.75) for w in V) if x and x["dia"] in D]
    resumen(R, f"días {D[0]}…{D[-1]}")
print("\nComparación: nuestra estrategia actual (sombra 12–17 dic, Kalshi 0.85–0.93, sin stop) ganaba ~+0.063 por contrato ×2 = +0.13 por señal de 2 contratos")
