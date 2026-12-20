"""perp v1 — revisa si tu cuenta de Kalshi tiene perpetuos y qué comisiones te cobran. SOLO LEE: no envía órdenes ni mueve dinero.
Uso (pide la passphrase):  /opt/polymarket/kalshi/correr.sh /opt/polymarket/perp/revisar_perps.py"""
import json, sys
sys.path.insert(0, "/opt/polymarket/kalshi")
from kalshi_api import Kalshi  # noqa: E402

k = Kalshi()
for nombre, ruta in (("¿Perpetuos habilitados?", "/margin/enabled"), ("Comisiones por nivel", "/margin/fee_tier_rates"),
                     ("Saldo de perpetuos", "/margin/balance?compute_available_balance=true"), ("Posiciones", "/margin/positions")):
    st, d = k.pedir("GET", ruta)
    print(f"\n== {nombre} ({ruta}): {st}")
    print(json.dumps(d, indent=1, ensure_ascii=False)[:1500])
