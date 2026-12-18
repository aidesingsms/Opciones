"""Régimen de mercado (pedido de Orlando 17-dic: bloquear por mercado lateral/agitado en vez de por hora).
Validación con la sombra (solo lectura): ¿las perdedoras de Kalshi se concentran cuando el bloqueo llega con mucho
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
CAMPOS = ["eficiencia_60", "rango_60", "eficiencia_15", "t1h_ef", "t1h_vol", "t1h_estado", "t4h_estado", "a_favor_1h", "compresion15"]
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
                "quedan": (900 - float(r["seg_al_bloquear"])) / 60, "dif": dif, "dife": dife, "h": ini.astimezone(ET).hour,
                **{k: r.get(k, "") for k in CAMPOS}})
    time.sleep(0.2)
R = [x for x in out if 0.85 <= x["pk"] <= 0.93]
def pnl(x): return (1 if x["gano"] else 0) - x["pk"] - 0.07 * x["pk"] * (1 - x["pk"])
def ver(xs, nom):
    if not xs: print(f"  {nom:<44} n=  0"); return
    print(f"  {nom:<44} n={len(xs):3d}  acierto {100*sum(x['gano'] for x in xs)/len(xs):5.1f}%  PnL ×2 {2*sum(map(pnl, xs)):+6.2f}  por op {2*st.mean(map(pnl, xs)):+.3f}")
dias = sorted({x["ini"].strftime("%m-%d") for x in R})
print(f"señales con precio de Kalshi 0.85–0.93: {len(R)} · días {dias[0]}…{dias[-1]}")
ver(R, "todas")
def num(x, k):
    try: return float(x[k])
    except (TypeError, ValueError): return None
print("\nPor tercios de cada medida (bajo / medio / alto):")
for k in ["eficiencia_60", "rango_60", "eficiencia_15", "t1h_ef", "t1h_vol", "compresion15"]:
    X = sorted([x for x in R if num(x, k) is not None], key=lambda x: num(x, k))
    n = len(X); t = [X[:n // 3], X[n // 3:2 * n // 3], X[2 * n // 3:]]
    print(f" {k}  (cortes {num(X[n // 3], k):.3f} y {num(X[2 * n // 3], k):.3f})")
    for nom, g in zip(("bajo", "medio", "alto"), t): ver(g, "   " + nom)
print("\nPor estado:")
for k in ["t1h_estado", "t4h_estado", "a_favor_1h"]:
    for v in sorted({x[k] for x in R}):
        ver([x for x in R if x[k] == v], f"{k} = {v or '(vacío)'}")
print("\n¿La franja 7–11 ET se explica por el régimen? (rango_60 y eficiencia_60 promedio)")
for nom, f in (("7–11 ET", lambda x: 7 <= x["h"] < 11), ("resto", lambda x: not 7 <= x["h"] < 11)):
    X = [x for x in R if f(x)]
    print(f"  {nom:<8} n={len(X)} · rango_60 {st.mean(num(x, 'rango_60') for x in X):.3f} · eficiencia_60 {st.mean(num(x, 'eficiencia_60') for x in X):.3f} · t1h_vol {st.mean(num(x, 't1h_vol') for x in X):.2f}")
import json as _j
_j.dump([{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in x.items()} for x in R], open("/tmp/regimen_datos.json", "w"))
