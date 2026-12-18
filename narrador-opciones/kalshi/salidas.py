"""¿Qué salida extra le conviene al bot de Kalshi? Operaciones reales llenadas, velas de 1 min del lado comprado
(una consulta por mercado, con pausa). Solo lectura. Uso: ssh narrador python3 - < salidas.py
Reglas probadas, cada una sumada a lo que el bot hizo de verdad (si la regla salta antes que el stop real, manda ella):
  · cobro a X: vende si el mejor comprador del lado llega a X (supone llenar a X)
  · stop que sigue al precio D: vende si el lado cae D desde su máximo (supone llenar en máximo − D)
Aproximación: velas de 1 min (máximo y mínimo del minuto, sin el orden exacto); se ignora el minuto de la entrada.
Resultados escalados a 20 USD por operación para comparar."""
import csv, json, math, time, calendar, urllib.request, urllib.parse
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
B = "https://api.elections.kalshi.com/trade-api/v2"
K = "/opt/polymarket/kalshi"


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
    velas = []   # (fin del minuto, máximo, mínimo) del precio al que se puede vender el lado
    for c in C:
        if c["end_period_ts"] - 60 < ent:      # minuto de la entrada o antes: se ignora
            continue
        yb, ya = c.get("yes_bid") or {}, c.get("yes_ask") or {}
        if up:
            hi, lo = float(yb.get("high_dollars") or 0), float(yb.get("low_dollars") or 0)
        else:
            hi, lo = 1 - float(ya.get("low_dollars") or 1), 1 - float(ya.get("high_dollars") or 1)
        velas.append((c["end_period_ts"], hi, lo))
    st = S.get(r["ticker"], {})
    t_stop = None
    if r.get("venta_q") and st.get("motivo_ts"):
        d = datetime.strptime(r["ts_et"][:10] + " " + st["motivo_ts"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET)
        t_stop = d.timestamp() + (86400 if d.timestamp() < ent else 0)
    q, costo, com = float(r["llenado"]), float(r["costo"]), float(r["comision"] or 0)
    gano = (m.get("result") == "yes") == up
    ops.append({"ts": r["ts_et"][5:16], "lado": r["lado"], "q": q, "costo": costo, "com": com, "real": float(r["pnl"]),
                "gano": gano, "velas": velas, "t_stop": t_stop, "escala": 20 / costo})


def con_regla(o, dispara):
    """PnL si la regla dispara antes que el stop real; si no, lo que pasó de verdad."""
    mx = float(o["costo"] / o["q"])
    for t, hi, lo in o["velas"]:
        if o["t_stop"] is not None and t - 60 >= o["t_stop"]:
            break
        px = dispara(mx, hi, lo)
        if px is not None:
            return round(o["q"] * px - comision(o["q"], px) - o["costo"] - o["com"], 2), True
        mx = max(mx, hi)
    return o["real"], False


def cobro(x):
    return lambda mx, hi, lo: x if hi >= x else None


def sigue(dd):
    def f(mx, hi, lo):
        m = max(mx, hi)
        return round(m - dd, 3) if lo <= m - dd and m - dd > 0 else None
    return f


print(f"Operaciones reales: {len(ops)} ({ops[0]['ts']} … {ops[-1]['ts']}) · ganadas al cierre {sum(o['gano'] for o in ops)} · resultados escalados a 20 USD por operación\n")
base = sum(o["real"] * o["escala"] for o in ops)
print(f"{'Regla':<28}{'PnL ×20 USD':>12}{'vs real':>10}{'actuó':>7}{'salvó pérdidas':>16}{'cortó ganadas':>15}")
print(f"{'Como está (real)':<28}{base:>+12.2f}{0:>+10.2f}")
for nom, fn in [("cobro a 0.93", cobro(0.93)), ("cobro a 0.94", cobro(0.94)), ("cobro a 0.95", cobro(0.95)),
                ("sigue al precio −0.08", sigue(0.08)), ("sigue al precio −0.10", sigue(0.10)), ("sigue al precio −0.15", sigue(0.15)),
                ("cobro 0.94 + sigue −0.10", None)]:
    tot = salvo = corto = act = 0
    for o in ops:
        if fn is None:
            p1, a1 = con_regla(o, cobro(0.94)); p2, a2 = con_regla(o, sigue(0.10))
            # la primera que dispare: aproximación, se toma la de mejor resultado si ambas actúan en distinto minuto no se sabe
            p, a = (p1, a1) if a1 else (p2, a2)
        else:
            p, a = con_regla(o, fn)
        tot += p * o["escala"]; act += a
        if a and p > o["real"]: salvo += 1
        if a and p < o["real"]: corto += 1
    print(f"{nom:<28}{tot:>+12.2f}{tot - base:>+10.2f}{act:>7}{salvo:>16}{corto:>15}")
print("\nDetalle de las perdidas reales y qué habría hecho cada regla (×20 USD):")
for o in ops:
    if o["real"] < 0:
        fila = [f"{o['ts']} {o['lado']:<4} real {o['real'] * o['escala']:+7.2f}"]
        for nom, fn in (("c.94", cobro(0.94)), ("s.10", sigue(0.10))):
            p, a = con_regla(o, fn)
            fila.append(f"{nom} {p * o['escala']:+7.2f}{'*' if a else ' '}")
        print("  ", " · ".join(fila), "· el lado", "ganaba" if o["gano"] else "PERDÍA")
