"""python3 -m unittest test_spread"""
import unittest

import spread_vs_rueda as z
from test_rueda2 import datos


class Spread(unittest.TestCase):
    def test_desplome_pierde_como_mucho_lo_arriesgado(self):
        curva, info = z.spread(datos([100.0] * 63 + [30.0] * 5, .6), 21, riesgo=.10)
        self.assertGreaterEqual(min(v for _, v in curva) / z.m.CAPITAL, .90 * .999)

    def test_delta_coincide_con_la_cadena_real(self):
        self.assertAlmostEqual(z.delta_put(52.08, 45, 31 / 365, .70), .24, delta=.02)   # Webull: 0.232, E*TRADE: 0.245

    def test_quieto_gana(self):
        self.assertGreater(z.spread(datos([100.0] * 200, .6), 21)[0][-1][1], z.m.CAPITAL)

    def test_proteccion_cuesta_mas_por_strike_bajo(self):
        self.assertGreater(z.iv_k(.7, 52, 40), z.iv_k(.7, 52, 45))


if __name__ == "__main__":
    unittest.main()
