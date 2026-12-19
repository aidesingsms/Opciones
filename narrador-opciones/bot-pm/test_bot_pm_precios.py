"""v14: el precio sale del bbo (al momento); el libro (se actualiza cada ~30 s) solo cuenta si tiene ≤ 10 s."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bot"))
import bot_pm as P  # noqa: E402


class Precios(unittest.TestCase):
    def test_libro_viejo_se_ignora(self):
        # caso real 18-dic 22:12: el libro decía 0.68 y el bbo 0.90
        self.assertEqual(P.combinar_precios(0.89, 0.90, 0.67, 0.68, edad_libro=40), (0.89, 0.90))

    def test_libro_fresco_es_prudente(self):
        # libro al día: para comprar el precio más alto (evita el polvo barato), para vender el más bajo
        self.assertEqual(P.combinar_precios(0.86, 0.87, 0.85, 0.89, edad_libro=3), (0.85, 0.89))
        self.assertEqual(P.combinar_precios(0.86, 0.87, 0.88, 0.86, edad_libro=3), (0.86, 0.87))

    def test_bbo_falla_usa_el_libro(self):
        self.assertEqual(P.combinar_precios(None, None, 0.60, 0.62, edad_libro=40), (0.60, 0.62))

    def test_sin_nada(self):
        self.assertEqual(P.combinar_precios(None, None, None, None, edad_libro=None), (None, None))

    def test_libro_fresco_sin_profundidad_no_tapa_el_bbo(self):
        self.assertEqual(P.combinar_precios(0.86, 0.87, None, None, edad_libro=2), (0.86, 0.87))

    def test_edad_del_libro(self):
        self.assertAlmostEqual(P.edad_libro({"transactTime": "2026-12-19T03:21:25.319888631Z"}, ahora=1797650495.3199), 10.0, places=2)
        self.assertIsNone(P.edad_libro({}, ahora=0))


if __name__ == "__main__":
    unittest.main()
