"""¿Sirve cobrar a 0.995? Mercados KXBTC15M liquidados, velas de 1 min (una consulta por mercado, con pausa para no
saturar la API que comparte el bot): ¿cuántas veces el mejor comprador de un lado llegó a ≥ 0.995 y ese lado perdió?
Solo lectura. Uso: ssh narrador python3 -u - < cobro.py"""
import json, time, calendar, urllib.request, urllib.parse
B = "https://api.elections.kalshi.com/trade-api/v2"
def get(r, p):
    for i in range(4):
        try:
            q = urllib.request.Request(B + r + "?" + urllib.parse.urlencode(p), headers={"User-Agent": "kalshi-estudio/1"})
            return json.loads(urllib.request.urlopen(q, timeout=20).read())
        except Exception:
            time.sleep(5 * (i + 1))
    return {}
M, cur = [], None
while len(M) < 400:
    p = {"series_ticker": "KXBTC15M", "status": "settled", "limit": 200}
    if cur: p["cursor"] = cur
    d = get("/markets", p); M += d.get("markets", []); cur = d.get("cursor"); time.sleep(0.5)
    if not cur: break
M = [m for m in M if m.get("result") in ("yes", "no")][:400]
tot = toco = revers = 0; casos = []; antes = []
for m in M:
    fin = calendar.timegm(time.strptime(m["close_time"][:19], "%Y-%m-%dT%H:%M:%S"))
    C = get(f"/series/KXBTC15M/markets/{m['ticker']}/candlesticks", {"start_ts": fin - 900, "end_ts": fin, "period_interval": 1}).get("candlesticks", [])
    time.sleep(0.35)
    if not C: continue
    tot += 1
    for lado, gana, toca in (("SÍ", m["result"] == "yes", lambda c: float((c.get("yes_bid") or {}).get("high_dollars") or 0) >= 0.995),
                             ("NO", m["result"] == "no", lambda c: float((c.get("yes_ask") or {}).get("low_dollars") or 1) <= 0.005)):
        T = [c for c in C if toca(c)]
        if not T: continue
        toco += 1; antes.append((fin - T[0]["end_period_ts"]) / 60 + 1)
        if not gana: revers += 1; casos.append((m["ticker"], lado, f"tocó {round((fin - T[0]['end_period_ts']) / 60 + 1)} min antes"))
    if tot % 50 == 0: print(f"  … {tot} mercados · tocó 0.995: {toco} · reversas: {revers}", flush=True)
print(f"mercados revisados: {tot} ({M[-1]['ticker']} … {M[0]['ticker']})")
print(f"veces que el comprador de un lado llegó a ≥ 0.995: {toco}  (primera vez, mediana {sorted(antes)[len(antes)//2]:.0f} min antes del cierre)" if antes else "nunca")
print(f"  … y ese lado PERDIÓ: {revers}  ({100*revers/max(toco,1):.2f} %)")
for c in casos: print("   ", c)
c = 2 * 0.005 + 0.01
print(f"Cobrar deja ~${c:.2f} por operación; una reversa evitada salva ~$1.98. Empate si se revierte {100*c/(1.98+c):.1f} % de las veces.")
