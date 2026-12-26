"""Pruebas del examen del banco. Uso: cd lab && python3 -m unittest test_banco"""
import unittest

import banco


def ops_de(r_por_dia, por_dia=4):
    return [{"tk": "SPY", "dia": f"2026-11-{i + 1:02d}", "r": r, "azar": -0.5} for i, r in enumerate(r_por_dia) for _ in range(por_dia)]


class SinMejoresDias(unittest.TestCase):
    def test_ganancia_repartida_pasa(self):
        e = banco.examen("x", {}, ops_de([0.2] * 12))
        self.assertEqual((e["veredicto"], e["sin_mejores"]), ("PASA", 0.2))

    def test_ganancia_en_pocos_dias_no_pasa(self):
        # positiva en todo lo demás: solo la frena la regla nueva
        e = banco.examen("x", {}, ops_de([3, -.1, -.1, -.1, -.1, -.1, 3, -.1, -.1, -.1, 3, -.1]))
        self.assertEqual(e["veredicto"], "NO PASA")
        self.assertEqual(e["motivo"], "sin sus 3 mejores días ≤ 0")

    def test_tres_dias_o_menos_no_pasa(self):
        e = banco.examen("x", {}, ops_de([0.5] * 3, por_dia=12))
        self.assertIsNone(e["sin_mejores"])
        self.assertEqual(e["veredicto"], "NO PASA")

    def test_pocos_datos_igual_que_antes(self):
        self.assertEqual(banco.examen("x", {}, ops_de([1.0] * 5))["veredicto"], "POCOS DATOS")


if __name__ == "__main__":
    unittest.main()
