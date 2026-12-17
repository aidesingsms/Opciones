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
                "quedan": (900 - float(r["seg_al_bloquear"])) / 60, "dif": dif, "dife": dife, "ppm": float(r["precio_lado"]) if r.get("precio_lado") else None, "h": ini.astimezone(ET).hour})
    time.sleep(0.05)
R = [x for x in out if 0.85 <= x["pk"] <= 0.93]
print(f"bloqueos con precio de Kalshi: {len(out)} · dentro de la regla 0.85–0.93: {len(R)} · del {min(x['ini'] for x in R):%d-%b %H:%M} al {max(x['ini'] for x in R):%d-%b %H:%M} ET")
def pnl(x): return (1 if x["gano"] else 0) - x["pk"] - 0.07 * x["pk"] * (1 - x["pk"])
def ver(xs, nom):
    if not xs: print(f"  {nom:<40} n=  0"); return
    print(f"  {nom:<40} n={len(xs):3d}  acierto {100*sum(x['gano'] for x in xs)/len(xs):5.1f}%  precio {st.mean(x['pk'] for x in xs):.3f}  PnL ×2 {2*sum(map(pnl, xs)):+6.2f}  por op {2*st.mean(map(pnl, xs)):+.3f}")
print("Todas:"); ver(R, "todas")
g = lambda x: 7 <= x["h"] < 11
print("Precio de Polymarket de mi lado al bloquear (¿Polymarket confirma?):")
for nom, f in (("sin precio en Polymarket", lambda x: x["ppm"] is None), ("PM < 0.70", lambda x: x["ppm"] is not None and x["ppm"] < 0.70),
               ("PM 0.70–0.85", lambda x: x["ppm"] is not None and 0.70 <= x["ppm"] < 0.85), ("PM ≥ 0.85", lambda x: x["ppm"] is not None and x["ppm"] >= 0.85),
               ("PM > 0.93", lambda x: x["ppm"] is not None and x["ppm"] > 0.93)):
    ver([x for x in R if f(x)], nom); ver([x for x in R if f(x) and not g(x)], "   … fuera de 7–11 ET")
print("Reglas (fuera de 7–11 ET):")
F = [x for x in R if not g(x)]
ver(F, "sin franja, sin confirmación")
ver([x for x in F if x["ppm"] is not None and x["ppm"] >= 0.85], "sin franja + PM ≥ 0.85")
ver([x for x in F if x["ppm"] is None or x["ppm"] >= 0.85], "sin franja + (PM ≥ 0.85 o sin precio PM)")
ver([x for x in F if x["ppm"] is None or x["ppm"] >= 0.70], "sin franja + (PM ≥ 0.70 o sin precio PM)")
