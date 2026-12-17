"""Validación con la sombra (solo lectura): ¿las perdedoras de Kalshi se concentran cuando el bloqueo llega con mucho
tiempo por delante, cuando el objetivo de Kalshi es peor que el de Polymarket, o en DOWN? Bloqueos 15m del Narrador
(sombra.csv) desde el 12-dic, precio de Kalshi al bloquear (operaciones públicas), resultado oficial de Kalshi.
Uso: ssh narrador python3 - < patrones.py"""
import csv, json, time, urllib.request, urllib.parse, statistics as st
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
ET = ZoneInfo("America/New_York"); B = "https://api.elections.kalshi.com/trade-api/v2"
MES = ["JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"]
def get(r, p):
    for i in range(3):
        try:
            q = urllib.request.Request(B + r + "?" + urllib.parse.urlencode(p), headers={"User-Agent": "kalshi-estudio/1"})
            return json.loads(urllib.request.urlopen(q, timeout=15).read())
        except Exception as e:
            if "404" in str(e): return None
            time.sleep(1 + i)
    return None
def ticker(ini):
    c = (ini + timedelta(minutes=15)).astimezone(ET); return f"KXBTC15M-{c:%y}{MES[c.month-1]}{c:%d%H%M}-{c:%M}"
filas = [r for r in csv.DictReader(open("/opt/polymarket/datos/sombra.csv"))
         if r["ventana"] == "15m" and r["llamada"] in ("UP", "DOWN") and r["inicio_utc"] >= "2026-12-12 17:15" and r.get("seg_al_bloquear")]
out = []
for r in filas:
    ini = datetime.strptime(r["inicio_utc"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    tk = ticker(ini); lock = ini.timestamp() + float(r["seg_al_bloquear"])
    m = (get(f"/markets/{tk}", {}) or {}).get("market")
    if not m or m.get("result") not in ("yes", "no"): continue
    lado = r["llamada"]; mio = "yes" if lado == "UP" else "no"
    d = get("/markets/trades", {"ticker": tk, "min_ts": int(lock - 30), "max_ts": int(lock + 15), "limit": 500}) or {}
    px = [float(t["yes_price_dollars"] if mio == "yes" else t["no_price_dollars"]) for t in d.get("trades", []) if (t.get("taker_outcome_side") or t.get("taker_side")) == mio]
    if not px: continue
    objk, objpm = m.get("floor_strike"), (float(r["objetivo_oficial"]) if r.get("objetivo_oficial") else float(r["objetivo"]))
    dif = None if objk is None else (objpm - objk if lado == "UP" else objk - objpm)   # >0 = Kalshi más fácil para mi lado
    est = float(r["objetivo"]) if r.get("objetivo") else None
    dife = None if objk is None or est is None else (est - objk if lado == "UP" else objk - est)
    out.append({"ini": ini.astimezone(ET), "lado": lado, "gano": (m["result"] == "yes") == (lado == "UP"), "pk": st.median(px),
                "quedan": (900 - float(r["seg_al_bloquear"])) / 60, "dif": dif, "dife": dife, "h": ini.astimezone(ET).hour})
    time.sleep(0.05)
R = [x for x in out if 0.85 <= x["pk"] <= 0.93]
print(f"bloqueos con precio de Kalshi: {len(out)} · dentro de la regla 0.85–0.93: {len(R)} · del {min(x['ini'] for x in R):%d-%b %H:%M} al {max(x['ini'] for x in R):%d-%b %H:%M} ET")
def pnl(x): return (1 if x["gano"] else 0) - x["pk"] - 0.07 * x["pk"] * (1 - x["pk"])
def ver(xs, nom):
    if not xs: print(f"  {nom:<40} n=  0"); return
    print(f"  {nom:<40} n={len(xs):3d}  acierto {100*sum(x['gano'] for x in xs)/len(xs):5.1f}%  precio {st.mean(x['pk'] for x in xs):.3f}  PnL ×2 {2*sum(map(pnl, xs)):+6.2f}  por op {2*st.mean(map(pnl, xs)):+.3f}")
print("Todas (sin stop, 2 contratos, comisión incluida):"); ver(R, "todas")
print("1) Minutos por delante al bloquear:")
for a, b in ((0, 3), (3, 5), (5, 7.5), (7.5, 10), (10, 16)): ver([x for x in R if a <= x["quedan"] < b], f"{a}–{b} min")
ver([x for x in R if x["quedan"] >= 7.5], "≥ 7.5 min"); ver([x for x in R if x["quedan"] < 7.5], "< 7.5 min")
print("2) Objetivo de Kalshi vs Polymarket (para mi lado; negativo = Kalshi más difícil):")
D = [x for x in R if x["dif"] is not None]
for a, b in ((-999, -7), (-7, -2), (-2, 2), (2, 7), (7, 999)): ver([x for x in D if a <= x["dif"] < b], f"dif {a}…{b}")
print("3) Lado:"); ver([x for x in R if x["lado"] == "UP"], "UP"); ver([x for x in R if x["lado"] == "DOWN"], "DOWN")
print("2b) Objetivo ESTIMADO del Narrador vs Kalshi (negativo = Kalshi más difícil que lo que creía el Narrador):")
E = [x for x in R if x["dife"] is not None]
for a, b in ((-999, -7), (-7, -2), (-2, 2), (2, 7), (7, 999)): ver([x for x in E if a <= x["dife"] < b], f"dif est {a}…{b}")
print("1b) Corte en 5 min:"); ver([x for x in R if x["quedan"] < 5], "< 5 min"); ver([x for x in R if x["quedan"] >= 5], "≥ 5 min")
print("6) Franja 7–11 ET:"); ver([x for x in R if 7 <= x["h"] < 11], "7–11 ET"); ver([x for x in R if not 7 <= x["h"] < 11], "resto")

print("7) Por hora ET:")
for h in range(24):
    X = [x for x in R if x["h"] == h]
    if X: ver(X, f"{h:02d}:00")
print("8) Combinados:")
g = lambda x: 7 <= x["h"] < 11
ver([x for x in R if not g(x)], "sin 7–11 ET")
ver([x for x in R if not g(x) and x["quedan"] < 5], "sin 7–11 ET y < 5 min")
ver([x for x in R if not g(x) and x["quedan"] < 7.5], "sin 7–11 ET y < 7.5 min")
ver([x for x in R if not (7 <= x["h"] < 9)], "sin 7–9 ET")
print("9) 7–11 ET por día:")
for dia in sorted({x["ini"].strftime("%m-%d") for x in R}):
    X = [x for x in R if x["ini"].strftime("%m-%d") == dia and g(x)]
    if X: print(f"  {dia}: {sum(x['gano'] for x in X)}/{len(X)}  {2*sum(map(pnl, X)):+.2f}")
