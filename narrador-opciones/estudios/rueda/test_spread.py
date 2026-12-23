"""python3 -m unittest test_spread"""
import unittest

import spread_vs_rueda as z
from test_rueda2 import datos


class Spread(unittest.TestCase):
    def test_desplome_pierde_como_mucho_lo_arriesgado(self):
        curva, info = z.spread(datos([100.0] * 63 + [30.0] * 5, .6), 21, riesgo=.10)
        self.assertGreaterEqual(min(v for _, v in curva) / z.m.CAPITAL, .90 * .999)

    def test_delta_coincide_con_la_cadena_real(self):
        # Los brokers calcularon el delta tras el cierre, con TQQQ en 51.00 (no 52.08). Webull: 0.232, E*TRADE: 0.245
        self.assertAlmostEqual(z.delta_put(51.0, 45, 31 / 365, .70), .24, delta=.02)

    def test_credito_coincide_con_la_cadena_real(self):
        # Al cierre del 22-dic, con TQQQ en 52.08: PUT 45 a 1.445 y PUT 40 a 0.61 (precio medio)
        cr = z.put(52.08, 45, 31 / 365, .70) - z.put(52.08, 40, 31 / 365, .70)
        self.assertAlmostEqual(cr, 1.445 - .61, delta=.06)

    def test_quieto_gana(self):
        self.assertGreater(z.spread(datos([100.0] * 200, .6), 21)[0][-1][1], z.m.CAPITAL)

    def test_proteccion_cuesta_mas_por_strike_bajo(self):
        self.assertGreater(z.iv_k(.7, 52, 40), z.iv_k(.7, 52, 45))


if __name__ == "__main__":
    unittest.main()
