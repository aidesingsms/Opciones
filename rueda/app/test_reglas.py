"""python3 -m unittest discover -s rueda/app"""
import unittest

import reglas as r

B = dict(clave="SOFI 8 días", tk="SOFI", capital=2500.0, efectivo=2500.0, acciones=0, costo=0.0, primas=0.0)
P = dict(simbolo="X", strike=12.0, bid=0.30, ask=0.32, delta=-0.26)


class Reglas(unittest.TestCase):
    def test_vencimiento(self):
        self.assertEqual(r.vencimiento_meta({"a": 7, "b": 24, "c": 31, "d": 59}, 30, 21, 45), "c")
        self.assertIsNone(r.vencimiento_meta({"a": 7}, 30, 21, 45))

    def test_limite_earnings(self):
        viejo = dict(expected_publish_date="2026-10-27", eps_actual="0.18")
        nuevo = dict(expected_publish_date="2027-01-28", eps_actual=None)
        self.assertEqual(r.limite_earnings([viejo], "2026-12-23"), ("2027-01-19", False))
        self.assertEqual(r.limite_earnings([viejo, nuevo], "2026-12-23"), ("2027-01-28", True))
        self.assertIsNone(r.limite_earnings([], "2026-12-23"))

    def test_elige_delta_liquida_y_strike_minimo(self):
        lejos = {**P, "strike": 11.0, "delta": -0.12}
        iliquida = {**P, "strike": 12.5, "delta": -0.25, "bid": 0.10, "ask": 0.60}
        self.assertEqual(r.elegir([lejos, iliquida, P]), P)
        self.assertIsNone(r.elegir([P], strike_min=13))
        self.assertIsNone(r.elegir([iliquida, {**P, "strike": 13.0, "delta": -0.50}]))

    def test_no_alcanza(self):
        self.assertEqual(r.contratos_put(4000, 45), 0)
        self.assertEqual(r.contratos_put(2500, 12), 2)

    def test_cierre_al_50(self):
        b, op = r.vender(B, "PUT", P, "2027-01-22", 2)
        self.assertAlmostEqual(b["efectivo"], 2559.90)
        self.assertFalse(r.toca_cierre(op, 0.16)); self.assertTrue(r.toca_cierre(op, 0.15))
        self.assertFalse(r.toca_cierre(op, None)); self.assertFalse(r.toca_cierre(op, 0))
        b2, g = r.recomprar(b, op, 0.15)
        self.assertAlmostEqual(g, 29.80); self.assertAlmostEqual(b2["efectivo"], 2529.80)

    def test_asignacion_no_esconde_la_perdida(self):
        b, op = r.vender(B, "PUT", P, "v", 2)
        b, motivo, g = r.vencer(b, op, 9.0)
        self.assertEqual((motivo, b["acciones"]), ("ASIGNADO", 200))
        self.assertAlmostEqual(g, 59.90 - 600)
        self.assertAlmostEqual(r.valor(b, 9.0, None, None), 2500 + g)
        self.assertAlmostEqual(b["costo"], 12 - 59.90 / 200)

    def test_vuelta_completa(self):
        b, op = r.vender(B, "PUT", P, "v", 2)
        b, _, _ = r.vencer(b, op, 11.9)
        b, op = r.vender(b, "CALL", {**P, "strike": 12.5, "delta": .25}, "v", 2)
        b, motivo, _ = r.vencer(b, op, 13.0)
        self.assertEqual((motivo, b["acciones"]), ("ACCIONES ENTREGADAS", 0))
        self.assertAlmostEqual(b["efectivo"], 2500 + 59.90 * 2 + 100)

    def test_vence_en_el_strike_no_asigna(self):
        b, op = r.vender(B, "PUT", P, "v", 1)
        self.assertEqual(r.vencer(b, op, 12.0)[1], "VENCIÓ SIN VALOR")

    def test_proyeccion(self):
        p = r.proyeccion([100, 100, 100, 50], 12, 12, 0.30, 1)
        self.assertAlmostEqual(p["normal"], 29.95); self.assertAlmostEqual(p["peor"], -570.05)
        self.assertAlmostEqual(p["asignado"], 1 / 3)


if __name__ == "__main__":
    unittest.main()
