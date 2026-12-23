"""Pruebas del cálculo de la rueda. Uso: python3 -m unittest test_rueda2 -v"""
import datetime as dt
import math
import unittest

import rueda2 as r


def datos(precios, iv=0.3):
    f = [(dt.date(2020, 1, 1) + dt.timedelta(days=i)).isoformat() for i in range(len(precios))]
    return f, precios, [0.0] * len(precios), [iv] * len(precios)


class Rueda(unittest.TestCase):
    def test_paridad_call_put(self):
        dif = r.bs("C", 100, 95, .1, .3) - r.bs("P", 100, 95, .1, .3)
        self.assertAlmostEqual(dif, 100 - 95 * math.exp(-r.TASA * .1), places=9)

    def test_strike_tiene_el_delta_pedido(self):
        k = r.strike("P", 100, 1 / 12, .3, .25)
        delta = (r.bs("P", 100.01, k, 1 / 12, .3) - r.bs("P", 99.99, k, 1 / 12, .3)) / .02
        self.assertAlmostEqual(delta, -.25, places=3)

    def test_precio_quieto_gana_prima_sin_asignar(self):
        curva, info = r.simular(datos([100.0] * 300), **r.BASE)
        self.assertGreater(curva[-1][1], r.CAPITAL)
        self.assertEqual(info["asign"], 0)

    def test_caida_fuerte_asigna_y_pierde_casi_como_la_accion(self):
        curva, info = r.simular(datos([100.0] * 65 + [60.0] * 40), **r.BASE)
        self.assertEqual(info["asign"], 1)
        perdida = curva[-1][1] / r.CAPITAL - 1
        self.assertTrue(-.40 < perdida < -.30, perdida)

    def test_subida_fuerte_no_gana_mas_que_la_prima(self):
        curva, _ = r.simular(datos([100.0] * 65 + [160.0] * 20), **r.BASE)
        self.assertLess(curva[-1][1] / r.CAPITAL - 1, .05)


if __name__ == "__main__":
    unittest.main()
