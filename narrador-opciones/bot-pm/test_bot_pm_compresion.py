"""compresión v1 (19-dic): no entrar en la franja amarilla del Narrador (zona de compresión 15m)."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bot"))
import bot_pm as M  # noqa: E402

AHORA = 1797723650000
AMARILLA = {"razon": 0.487, "estado": "fuerte", "velas": 3, "ts": AHORA - 9000}   # caso real 19-dic 23:40 ET


class Compresion(unittest.TestCase):
    def C(self, modo):
        return {"compresion_modo": modo, "compresion_velas": 3, "compresion_max_edad_s": 180}

    def test_real_bloquea_la_franja_amarilla(self):
        b, txt = M.decidir_compresion(self.C("real"), AMARILLA, AHORA)
        self.assertTrue(b)
        self.assertIn("compresión 15m", txt)
        self.assertIn("49%", txt)

    def test_sombra_solo_anota(self):
        b, txt = M.decidir_compresion(self.C("sombra"), AMARILLA, AHORA)
        self.assertFalse(b)
        self.assertIn("la habría filtrado", txt)

    def test_off_no_hace_nada(self):
        self.assertEqual(M.decidir_compresion(self.C("off"), AMARILLA, AHORA), (False, ""))

    def test_aviso_leve_no_bloquea(self):
        # 1-2 velas = aviso gris "achicándose", todavía no es la franja amarilla
        self.assertEqual(M.decidir_compresion(self.C("real"), dict(AMARILLA, velas=2), AHORA), (False, ""))

    def test_normal_y_sin_dato_no_bloquean(self):
        self.assertEqual(M.decidir_compresion(self.C("real"), dict(AMARILLA, estado="normal"), AHORA), (False, ""))
        self.assertEqual(M.decidir_compresion(self.C("real"), None, AHORA), (False, ""))

    def test_dato_viejo_no_bloquea_pero_avisa(self):
        b, txt = M.decidir_compresion(self.C("real"), dict(AMARILLA, ts=AHORA - 600000), AHORA)
        self.assertFalse(b)
        self.assertIn("viejo", txt)


if __name__ == "__main__":
    unittest.main()
