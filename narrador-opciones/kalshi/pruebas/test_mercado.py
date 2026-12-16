"""kalshi v1 — mercado: libro sin polvo, flujo de compras/ventas y armado de órdenes V2."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import mercado as M  # noqa: E402

OB = {"orderbook_fp": {"yes_dollars": [["0.7400", "7436.09"], ["0.8500", "300"], ["0.8600", "0.5"]],
                       "no_dollars": [["0.1000", "50"], ["0.1200", "2000"], ["0.1300", "0.20"]]}}


class Mercado(unittest.TestCase):
    def test_libro_sin_polvo(self):
        L = M.libro_desde_json(OB)
        self.assertEqual((L["yes_bid"], L["no_bid"]), (0.85, 0.12))       # 0.86 y 0.13 son polvo (< 1 contrato)
        self.assertEqual((L["yes_ask"], L["no_ask"]), (0.88, 0.15))
        self.assertEqual(L["yes_bid_n"], 300.0)

    def test_libro_vacio(self):
        L = M.libro_desde_json({"orderbook_fp": {"yes_dollars": None, "no_dollars": []}})
        self.assertEqual((L["yes_bid"], L["yes_ask"], L["no_bid"], L["no_ask"]), (None, None, None, None))

    def test_flujo_taker(self):
        T = [{"taker_outcome_side": "yes", "count_fp": "10", "yes_price_dollars": "0.80", "no_price_dollars": "0.20"},
             {"taker_outcome_side": "no", "count_fp": "5", "yes_price_dollars": "0.80", "no_price_dollars": "0.20"},
             {"taker_side": "yes", "count_fp": "1", "yes_price_dollars": "0.81", "no_price_dollars": "0.19"}]
        f = M.flujo_desde_json(T)
        self.assertEqual((f["si_n"], f["no_n"], f["n"]), (11.0, 5.0, 3))
        self.assertAlmostEqual(f["si_usd"], 8.81); self.assertAlmostEqual(f["no_usd"], 1.0)

    def test_orden_si(self):
        L = M.libro_desde_json(OB)
        self.assertEqual(M.orden_compra("UP", L, 0.02), ("bid", 0.90, 0.88))

    def test_orden_no(self):
        L = {"yes_bid": 0.12, "yes_ask": 0.13, "no_bid": 0.87, "no_ask": 0.88}
        side, price, px = M.orden_compra("DOWN", L, 0.02)
        self.assertEqual((side, px), ("ask", 0.88))
        self.assertAlmostEqual(price, 0.10)

    def test_stop_si(self):
        L = {"yes_bid": 0.60, "yes_ask": 0.62, "no_bid": 0.38, "no_ask": 0.40}
        self.assertEqual(M.orden_venta("UP", L, 0.03), ("ask", 0.57, 0.60))

    def test_stop_no(self):
        L = {"yes_bid": 0.38, "yes_ask": 0.40, "no_bid": 0.60, "no_ask": 0.62}
        side, price, px = M.orden_venta("DOWN", L, 0.03)
        self.assertEqual((side, px), ("bid", 0.60))
        self.assertAlmostEqual(price, 0.43)

    def test_sin_precio(self):
        self.assertIsNone(M.orden_compra("UP", {"yes_ask": None}, 0.02))
        self.assertIsNone(M.orden_venta("DOWN", {"no_bid": None}, 0.03))

    def test_cantidad(self):
        self.assertEqual(M.cantidad(2.0, 0.86), 2)
        self.assertEqual(M.cantidad(2.0, 0.93), 2)
        self.assertEqual(M.cantidad(0.5, 0.90), 1)

    def test_mercado_desde_json(self):
        m = M.mercado_desde_json({"ticker": "KXBTC15M-26DEC161100-00", "floor_strike": 42790.32, "status": "active",
                                  "open_time": "2026-12-16T15:45:00Z", "close_time": "2026-12-16T16:00:00Z"})
        self.assertEqual((m["ticker"], m["objetivo"], m["fin_ms"] - m["inicio_ms"]), ("KXBTC15M-26DEC161100-00", 42790.32, 900000))


if __name__ == "__main__":
    unittest.main()
