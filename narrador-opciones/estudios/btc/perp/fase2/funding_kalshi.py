"""26-dic: cuánto paga el funding de los perpetuos de Kalshi (API pública, solo lectura). Anualiza con el tiempo real entre pagos.
Correr en el narrador: ssh narrador python3 - < funding_kalshi.py"""
import collections, json, time, urllib.request
from datetime import datetime
B = "https://api.elections.kalshi.com/trade-api/v2/margin"
def g(p):
    time.sleep(.4)
    with urllib.request.urlopen(urllib.request.Request(B + p, headers={"User-Agent": "estudio/1"}), timeout=20) as r: return json.load(r)
def fund(t):
    out, cur = {}, None
    while True:
        d = g(f"/funding_rates/historical?ticker={t}&limit=1000" + (f"&cursor={cur}" if cur else "")); L = d.get("funding_rates") or []; cur = d.get("cursor")
        out.update({datetime.fromisoformat(x["funding_time"].replace("Z", "+00:00")): float(x["funding_rate"]) for x in L})
        if not cur or not L: return sorted(out.items())
for t in ("KXBTCPERP", "KXETHPERP", "KXSOLPERP", "KXXRPPERP", "KXGOLDPERP", "KXSILVERPERP", "KXPLATINUMPERP", "KXPALLADIUMPERP", "KXUS500PERP", "KXTSLAPERP"):
    F = fund(t); fin = F[-1][0]
    def an(dias):
        L = [(a, v) for a, v in F if (fin - a).days < dias]; d = (L[-1][0] - L[0][0]).total_seconds() / 86400
        return sum(v for _, v in L[1:]) / d * 365 * 100
    h = sorted((b[0] - a[0]).total_seconds() / 3600 for a, b in zip(F, F[1:]))[len(F) // 2]
    print(f"{t:<16} pago cada {h:.0f} h · desde {F[0][0]:%d-%b} · total {an(9999):+5.1f} %/año · 90 días {an(90):+5.1f} · 30 días {an(30):+5.1f} · 7 días {an(7):+5.1f}")
F = fund("KXBTCPERP"); acum = sum(v for _, v in F) * 100; d = (F[-1][0] - F[0][0]).days
print(f"\nBTC: SHORT en el perpetuo + el mismo monto de BTC al contado, {d} días: funding cobrado {acum:+.2f} % del monto")
for n, ent_sal in (("entrar y salir tomando precio (12+12 pb) + contado barato (10 pb)", .34), ("entrar y salir con límite (2+2 pb) + contado barato (10 pb)", .14), ("tomando precio + contado en app cara (120 pb)", 1.44)):
    neto = acum - ent_sal; print(f"  {n}: neto {neto:+.2f} % del monto = {neto/1.4*365/d:+.1f} %/año sobre el dinero total (contado + 40 % de garantía)")
u = sum(v for a, v in F if (F[-1][0] - a).days < 30) * 100; print(f"  últimos 30 días: {u:+.2f} % del monto = {u/1.4*365/30:+.1f} %/año sobre el dinero total, antes de comisiones")
