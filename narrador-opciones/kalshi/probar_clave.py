"""kalshi v1 — prueba la clave: solo LEE el saldo y las posiciones abiertas. No envía órdenes."""
from kalshi_api import Kalshi

k = Kalshi()
print("Clave cargada · tipo", type(k.key).__name__.replace("PrivateKey", ""), "· Key ID", k.kid[:6] + "…")
st, d = k.pedir("GET", "/portfolio/balance")
if st != 200:
    raise SystemExit(f"Kalshi respondió {st}: {d}")
extra = f" · valor de posiciones ${d['portfolio_value'] / 100:,.2f}" if "portfolio_value" in d else ""
print(f"Saldo disponible: ${d.get('balance', 0) / 100:,.2f}{extra}")
st, p = k.pedir("GET", "/portfolio/positions?limit=5")
print("Posiciones abiertas:", len((p or {}).get("market_positions") or []) if st == 200 else f"(no pude leerlas: {st})")
