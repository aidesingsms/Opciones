"""¿Con qué umbral de p le conviene vender al stop de Kalshi? (0.40 actual vs 0.45 / 0.50 / 0.55). Solo lectura.
Uso: ssh narrador python3 - < stop_p.py
· Operaciones reales llenadas del bot de Kalshi.
· Camino de la p: se recalcula con el MISMO modelo del bot (kalshi/modelo.py) usando el objetivo de Kalshi y el precio
  de BTC del Narrador guardado en pm_precios.csv (cada pocos segundos); σ con velas de 1 min armadas de ese precio.
· Precio de venta al saltar el stop: vela de 1 min de Kalshi del lado (cierre del minuto = central; mínimo = pesimista).
· No vende en los últimos 15 s (stop_seg_cierre). Resultados escalados a 20 USD por operación."""
import csv, json, math, sys, time, calendar, bisect, urllib.request, urllib.parse
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, "/opt/polymarket/kalshi")
import modelo  # noqa: E402

ET = ZoneInfo("America/New_York")
B = "https://api.elections.kalshi.com/trade-api/v2"
K = "/opt/polymarket/kalshi"
SEG_CIERRE = 15


def get(r, p):
    for i in range(4):
        try:
            q = urllib.request.Request(B + r + "?" + urllib.parse.urlencode(p), headers={"User-Agent": "kalshi-estudio/1"})
            return json.loads(urllib.request.urlopen(q, timeout=20).read())
        except Exception:
            time.sleep(5 * (i + 1))
    return {}


def comision(q, px):
    return math.ceil(0.07 * q * px * (1 - px) * 100 - 1e-9) / 100


# precio de BTC del Narrador: (t, px) ordenado
T, PX = [], []
for r in csv.DictReader(open("/opt/polymarket/datos/pm_precios.csv")):
    if r["px"]:
        T.append(datetime.strptime(r["ts_utc"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()); PX.append(float(r["px"]))
orden = sorted(range(len(T)), key=T.__getitem__); T = [T[i] for i in orden]; PX = [PX[i] for i in orden]


def velas_hasta(t):
    """60+ velas de 1 min (cierre = último precio del minuto) terminadas antes de t."""
    out = []
    for k in range(62, 0, -1):
        fin = (int(t) // 60 - k + 1) * 60
        i = bisect.bisect_right(T, fin) - 1
        if i >= 0 and fin - T[i] < 60:
            out.append({"t": fin * 1000, "c": PX[i]})
    return out


S = json.load(open(f"{K}/datos/kalshi_stop.json"))
F = [r for r in csv.DictReader(open(f"{K}/datos/kalshi_operaciones.csv"))
     if r["modo"] == "real" and float(r["llenado"] or 0) > 0 and r["pnl"] != ""]
ops = []
for r in F:
    m = get(f"/markets/{r['ticker']}", {}).get("market") or {}
    fin = calendar.timegm(time.strptime(m["close_time"][:19], "%Y-%m-%dT%H:%M:%S"))
    ent = datetime.strptime(r["ts_et"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET).timestamp()
    C = get(f"/series/KXBTC15M/markets/{r['ticker']}/candlesticks", {"start_ts": fin - 900, "end_ts": fin, "period_interval": 1}).get("candlesticks", [])
    time.sleep(0.4)
    up = r["lado"] == "UP"
    vel = {}
    for c in C:
        yb, ya = c.get("yes_bid") or {}, c.get("yes_ask") or {}
        if up:
            vel[c["end_period_ts"]] = (float(yb.get("close_dollars") or 0), float(yb.get("low_dollars") or 0))
        else:
            vel[c["end_period_ts"]] = (1 - float(ya.get("close_dollars") or 1), 1 - float(ya.get("high_dollars") or 1))
    camino = []
    i = bisect.bisect_left(T, ent)
    while i < len(T) and T[i] < fin - SEG_CIERRE:
        v = velas_hasta(T[i])
        if len(v) >= 10:
            p_up = modelo.prob_up(PX[i], float(m["floor_strike"]), v, (fin - T[i]) * 1000)
            camino.append((T[i], p_up if up else 1 - p_up))
        i += 1
    q, costo, com = float(r["llenado"]), float(r["costo"]), float(r["comision"] or 0)
    gano = (m.get("result") == "yes") == up
    al_cierre = round((q if gano else 0) - costo - com, 2)
    ops.append({"ts": r["ts_et"][5:16], "lado": r["lado"], "q": q, "costo": costo, "com": com, "gano": gano, "real": float(r["pnl"]),
                "cierre": al_cierre, "camino": camino, "vel": vel, "fin": fin, "escala": 20 / costo,
                "stop_real": S.get(r["ticker"], {}).get("motivo_ts") if r.get("venta_q") else None})


def simular(o, umbral, modo):
    for t, p in o["camino"]:
        if p < umbral:
            minuto = (int(t) // 60 + 1) * 60
            cierre, bajo = o["vel"].get(minuto, (None, None))
            px = cierre if modo == "central" else bajo
            if px is None:
                continue
            px = max(0.0, min(0.99, px))
            return round(o["q"] * px - comision(o["q"], px) - o["costo"] - o["com"], 2), datetime.fromtimestamp(t, ET).strftime("%H:%M:%S"), px
    return o["cierre"], None, None


print(f"Operaciones reales: {len(ops)} · el lado ganó al cierre en {sum(o['gano'] for o in ops)} · todo escalado a 20 USD por operación")
print(f"Sin stop (aguantar al cierre): {sum(o['cierre'] * o['escala'] for o in ops):+.2f} · lo que pasó de verdad: {sum(o['real'] * o['escala'] for o in ops):+.2f}\n")
print(f"{'Stop si p <':<12}{'central':>10}{'pesimista':>11}{'vendió':>8}{'perdedoras salvadas':>21}{'ganadoras cortadas':>20}")
for u in (0.40, 0.45, 0.50, 0.55):
    res = {}
    for modo in ("central", "pesimista"):
        res[modo] = [simular(o, u, modo) for o in ops]
    tot = {k: sum(p * o["escala"] for (p, _, _), o in zip(v, ops)) for k, v in res.items()}
    vend = [(o, x) for o, x in zip(ops, res["central"]) if x[1]]
    print(f"{u:<12.2f}{tot['central']:>+10.2f}{tot['pesimista']:>+11.2f}{len(vend):>8}{sum(1 for o, _ in vend if not o['gano']):>21}{sum(1 for o, _ in vend if o['gano']):>20}")
print("\nControl (umbral 0.40 actual): hora real del stop vs simulada")
for o in ops:
    p, t, px = simular(o, 0.40, "central")
    if o["stop_real"] or t:
        print(f"  {o['ts']} {o['lado']:<4} real {o['stop_real'] or '—':>8} · simulado {t or '—':>8} a {px if px is not None else '—'} · el lado {'ganaba' if o['gano'] else 'PERDÍA'}")
print("\nPerdedoras al cierre: resultado ×20 USD con cada umbral (central)")
for o in ops:
    if not o["gano"]:
        print(f"  {o['ts']} {o['lado']:<4} sin stop {o['cierre'] * o['escala']:+7.2f} · real {o['real'] * o['escala']:+7.2f} · " +
              " · ".join(f"{u:.2f}: {simular(o, u, 'central')[0] * o['escala']:+7.2f}" for u in (0.40, 0.45, 0.50, 0.55)))
