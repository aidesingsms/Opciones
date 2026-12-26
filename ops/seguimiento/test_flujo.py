"""flujo v1: aviso si pm-flujo deja de guardar datos. Uso: python3 test_flujo.py"""
import unittest

import seguimiento_btc as S


def grabador(flujo: dict) -> dict:
    d = {"bot": {"error": "x"}, "sombra_seg": 1, "flujo": flujo}
    return {k: v for k, v in S.problemas(d).items() if k.startswith("grabador")}


class Flujo(unittest.TestCase):
    def test_limite(self) -> None:
        self.assertEqual(grabador({"trades": 15, "gex": 5}), {})
        self.assertEqual(list(grabador({"trades": 16, "gex": 5})), ["grabador_trades"])
        self.assertEqual(sorted(grabador({"trades": None, "gex": 40})), ["grabador_gex", "grabador_trades"])
        self.assertEqual(list(grabador({"error": "FileNotFoundError"})), ["grabador_error"])

    def test_avisa_una_vez_y_avisa_al_volver(self) -> None:
        E = {"alertas": ["bot_error"], "liquidadas": []}
        malo = {"bot": {"error": "x"}, "sombra_seg": 1, "flujo": {"trades": 20, "gex": 1}}
        m1, E = S.alertas(malo, E)
        m2, E = S.alertas(malo, E)
        m3, E = S.alertas({**malo, "flujo": {"trades": 1, "gex": 1}}, E)
        self.assertEqual((len(m1), m2, len(m3)), (1, [], 1))
        self.assertTrue(m1[0].startswith("🔴 BTC datos") and m3[0].startswith("✅ BTC datos"))


if __name__ == "__main__":
    unittest.main()
