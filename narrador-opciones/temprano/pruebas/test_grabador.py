"""temprano v1 — funciones puras del grabador (sin red)."""
import os, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("KALSHI_DIR", str(Path(__file__).resolve().parents[2] / "kalshi"))
import grabador_temprano as G  # noqa: E402


class Grabador(unittest.TestCase):
    def test_precio_para(self):
        self.assertEqual(G.precio_para([(0.60, 10), (0.61, 20)], 22), 0.61)
        self.assertIsNone(G.precio_para([(0.60, 10)], 22))

    def test_edad_iso(self):
        t = 1797782889.306  # 2026-12-20T16:08:09.306Z
        self.assertAlmostEqual(G.edad_iso("2026-12-20T16:08:09.306287712Z", t + 12), 12.0, places=0)
        self.assertIsNone(G.edad_iso("", t))

    def test_pm_fila(self):
        V = {"slug": "s", "inicio": 1797782400000, "fin": 1797783300000, "objetivo": 100.0, "p_up": 0.7, "lock": {"lado": "UP"}}
        bbo = {"bestBid": {"value": "0.60"}, "bestAsk": {"value": "0.61"}}
        libro = {"bids": [{"px": {"value": "0.60"}, "qty": "50"}], "offers": [{"px": {"value": "0.61"}, "qty": "5"}, {"px": {"value": "0.63"}, "qty": "30"}]}
        f = G.pm_fila("t", 1797782400 + 200, V, {"px": 101, "ts": 1797782600000}, bbo, libro, 10)
        self.assertEqual((f["seg"], f["bid"], f["ask"], f["ask_q"], f["ask_n"], f["lock"], f["libro_ask"]), (200, 0.6, 0.61, 5.0, 0.63, "UP", 0.61))

    def test_k_fila(self):
        m = {"ticker": "K", "inicio_ms": 1797782400000, "fin_ms": 1797783300000, "objetivo": None}
        ob = {"orderbook_fp": {"yes_dollars": [["0.55", "100"], ["0.56", "0.5"]], "no_dollars": [["0.40", "30"], ["0.43", "10"]]}}
        f = G.k_fila("t", 1797782400 + 300, m, {"px": 1, "ts": 0}, ob, 5)
        # bid SÍ 0.55 (0.56 es polvo); ask SÍ = 1 − 0.43 = 0.57 (10), para 22: 1 − 0.40 = 0.60
        self.assertEqual((f["bid"], f["ask"], f["ask_q"], f["ask_n"], f["p_up"]), (0.55, 0.57, 10.0, 0.6, ""))


if __name__ == "__main__":
    unittest.main()
