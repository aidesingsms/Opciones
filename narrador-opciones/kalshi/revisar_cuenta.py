"""kalshi v1 — revisa la cuenta: saldo, posiciones, órdenes y llenados de hoy, liquidaciones. SOLO LEE, no envía órdenes."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from kalshi_api import Kalshi

ET = ZoneInfo("America/New_York")
k = Kalshi()
hoy0 = int(datetime.now(ET).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
st, b = k.pedir("GET", "/portfolio/balance")
print(f"Saldo: ${b.get('balance', 0) / 100:,.2f} · valor de posiciones ${b.get('portfolio_value', 0) / 100:,.2f}" if st == 200 else f"saldo: error {st} {b}")
st, p = k.pedir("GET", "/portfolio/positions?limit=50&count_filter=position")
print("\nPosiciones abiertas:")
for x in (p.get("market_positions") or []) if st == 200 else []:
    print(" ", x.get("ticker"), "posición", x.get("position_fp", x.get("position")), "expuesto $", x.get("market_exposure_dollars", x.get("market_exposure")))
st, f = k.pedir("GET", f"/portfolio/fills?min_ts={hoy0}&limit=200")
print("\nLlenados de hoy (hora ET · mercado · lado · contratos · precio · comisión · quién):")
for x in reversed((f.get("fills") or []) if st == 200 else []):
    t = datetime.fromisoformat(x["created_time"].replace("Z", "+00:00")).astimezone(ET).strftime("%H:%M:%S")
    print(" ", t, x.get("ticker"), x.get("outcome_side") or x.get("side"), x.get("action", ""), x.get("count_fp", x.get("count")),
          x.get("yes_price_dollars") or x.get("price"), "com", x.get("fee_cost_dollars", x.get("fee_cost", "")), "taker" if x.get("is_taker") else "maker",
          "orden", str(x.get("order_id", ""))[:8], "cliente", str(x.get("client_order_id", ""))[:12])
st, s = k.pedir("GET", f"/portfolio/settlements?min_ts={hoy0}&limit=100")
print("\nLiquidaciones de hoy:")
for x in (s.get("settlements") or []) if st == 200 else []:
    print(" ", x.get("ticker"), "resultado", x.get("market_result"), "pagado $", x.get("revenue_dollars", x.get("revenue")), "SÍ", x.get("yes_count_fp", x.get("yes_count")), "NO", x.get("no_count_fp", x.get("no_count")))
