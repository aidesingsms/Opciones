"""subida v1 (19-dic): filtro en sombra, el lado viene de subir fuerte antes de entrar."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["KALSHI_BASE"] = tempfile.mkdtemp()
import bot_kalshi as M  # noqa: E402


class Subida(unittest.TestCase):
    # ---------- subida v1 ----------
    def test_subida_registra_cada_5s_y_recorta(self):
        h = []
        for t in range(0, 400):
            M.registrar_lado(h, float(t), {"bid": 0.5, "ask": 0.52})
        self.assertTrue(all(b[0] - a[0] >= 5 for a, b in zip(h, h[1:])))
        self.assertLessEqual(h[-1][0] - h[0][0], 300)
        M.registrar_lado(h, 1000.0, {"bid": None, "ask": 0.99})   # sin bid: no se registra
        self.assertNotEqual(h[-1][0], 1000.0)

    def test_subida_caso_real(self):
        # 18-dic 22:42 Kalshi DOWN: el lado pasó de ~0.48 a ~0.85 en 2 min y perdió
        h = [(0.0, 0.52), (60.0, 0.47), (120.0, 0.15)]   # mid UP; lado DOWN = 1 - mid
        self.assertAlmostEqual(M.subida_lado(h, 120.0, "DOWN", 120), 0.37)
        self.assertAlmostEqual(M.subida_lado(h, 120.0, "UP", 120), -0.37)
        self.assertIsNone(M.subida_lado(h, 120.0, "UP", 180))      # no hay muestra de hace 180 s
        self.assertIsNone(M.subida_lado([(50.0, 0.5), (120.0, 0.6)], 120.0, "UP", 120))   # la más vieja es posterior

    def test_subida_decidir(self):
        C = {"subida_modo": "sombra", "subida_min": 0.20, "subida_seg": 120}
        b, txt = M.decidir_subida(C, 0.25)
        self.assertFalse(b); self.assertIn("la habría filtrado", txt)
        self.assertEqual(M.decidir_subida(C, 0.19), (False, ""))
        self.assertEqual(M.decidir_subida(C, None), (False, ""))
        self.assertTrue(M.decidir_subida(dict(C, subida_modo="real"), 0.25)[0])
        self.assertEqual(M.decidir_subida(dict(C, subida_modo="off"), 0.9), (False, ""))


if __name__ == "__main__":
    unittest.main()
