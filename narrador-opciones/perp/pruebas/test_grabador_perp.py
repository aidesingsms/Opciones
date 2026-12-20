"""perp v1 — funciones puras del grabador (sin red)."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import grabador_perp as G  # noqa: E402


class Perp(unittest.TestCase):
    OB = {"asks": [["4.6801", "28432"], ["4.6797", "391"], ["4.6794", "100"]], "bids": [["4.6782", "262"], ["4.6788", "150"], ["4.6785", "1200"]]}

    def test_libro_ordenado(self):
        a, b = G.libro(self.OB)
        self.assertEqual((a[0][0], b[0][0]), (4.6794, 4.6788))
        self.assertEqual(G.precio_para(a, 200), 4.6797)
        self.assertEqual(G.precio_para(b, 2000), None)

    def test_fila(self):
        mk = {"price": "4.68", "reference_price": {"price": "4.6790", "ts_ms": 123}, "settlement_mark_price": {"price": "4.6791"}}
        f = G.fila(1000, mk, self.OB, {"bid": "46790.1", "ask": "46790.2", "time": "2026-12-20T19:03:20.544285423Z"}, 30, 40)
        self.assertEqual((f["k_bid"], f["k_ask"], f["k_ref"], f["k_ref_ts_ms"], f["cb_ask"]), (4.6788, 4.6794, 4.679, 123, 46790.2))
        self.assertEqual(f["cb_ts_ms"], 1797793400544)
        self.assertEqual(f["k_bid_n1"], 4.6785)


if __name__ == "__main__":
    unittest.main()
