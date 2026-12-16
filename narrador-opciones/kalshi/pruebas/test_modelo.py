"""kalshi v1 — modelo: p con el objetivo de Kalshi y bloqueo (mismas reglas que el Narrador)."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import modelo  # noqa: E402

VELAS = [{"c": 42000 * (1 + 0.0005 * ((-1) ** i))} for i in range(70)]   # σ ≈ 0.001 por minuto


class Modelo(unittest.TestCase):
    def test_p_simetrica(self):
        self.assertAlmostEqual(modelo.prob_up(42000, 42000, VELAS, 300000), 0.5, places=6)
        self.assertGreater(modelo.prob_up(42050, 42000, VELAS, 300000), 0.5)
        self.assertLess(modelo.prob_up(41950, 42000, VELAS, 300000), 0.5)

    def test_minutos_efectivos(self):
        self.assertAlmostEqual(modelo.minutos_efectivos(90000), 1.5 - 2 / 3, places=6)
        self.assertAlmostEqual(modelo.minutos_efectivos(30000), 0.5 ** 3 / 3, places=6)

    def test_impulso_espera(self):
        quieto = modelo.impulso(VELAS)
        self.assertFalse(quieto[2])
        sube = VELAS[:-15] + [{"c": 42000 * (1 + 0.004 * k / 15)} for k in range(1, 16)]
        self.assertTrue(modelo.impulso(sube)[2])

    def test_bloquea_tarde(self):
        b = modelo.Bloqueo()
        ini, fin = 0, 900000
        self.assertIsNone(b.actualizar("T1", ini, fin, 0.85, False, 0.30 * 900000))
        L = b.actualizar("T1", ini, fin, 0.85, False, 0.40 * 900000)
        self.assertEqual((L["lado"], L["p"]), ("UP", 0.85))
        self.assertEqual(b.actualizar("T1", ini, fin, 0.10, False, 0.5 * 900000)["lado"], "UP")   # una vez bloqueada, no cambia
        self.assertEqual(b.actualizar("T2", ini, fin, 0.15, False, 0.40 * 900000)["lado"], "DOWN")
        self.assertIsNone(b.actualizar("T3", ini, fin, 0.95, True, 0.40 * 900000))                # con impulso espera

    def test_estado_viejo(self):
        self.assertFalse(modelo.estado_fresco({"ts": 1000}, ahora_ms=12001))
        self.assertTrue(modelo.estado_fresco({"ts": 1000}, ahora_ms=11000))


if __name__ == "__main__":
    unittest.main()
