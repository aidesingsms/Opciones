import sys
import unittest
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import reglas as R  # noqa: E402

ET = ZoneInfo("America/New_York")
CFG = {"hora_cierre": "15:50", "stop_prima_pct": 50.0}


def et(h, m, d=11):
    return datetime(2026, 12, d, h, m, tzinfo=ET)


class Vencimiento(unittest.TestCase):
    def test_antes_de_las_14_vence_hoy(self):
        self.assertEqual(R.vencimiento_objetivo(et(13, 59), "14:00"), date(2026, 12, 11))

    def test_despues_de_las_14_siguiente_habil_salta_fin_de_semana(self):
        # 11 dic 2026 es viernes -> lunes 14
        self.assertEqual(R.vencimiento_objetivo(et(14, 0), "14:00"), date(2026, 12, 14))

    def test_simbolo_occ(self):
        self.assertEqual(R.simbolo_occ("AMD", date(2026, 12, 11), "PUT", 415), "AMD261211P00415000")
        self.assertEqual(R.simbolo_occ("SPY", date(2026, 12, 11), "CALL", 697.5), "SPY261211C00697500")


class Contrato(unittest.TestCase):
    def test_strikes_itm_por_lado(self):
        cs = [{"strike_price": s} for s in ("400", "405", "410", "415", "420")]
        self.assertEqual(R.strikes_itm(cs, 412, "CALL"), [410.0, 405.0, 400.0])
        self.assertEqual(R.strikes_itm(cs, 412, "PUT"), [415.0, 420.0])

    def test_elige_delta_mas_cercano_al_ideal(self):
        snaps = [
            {"symbol": "A", "delta": "-0.56", "bid": "10", "ask": "11"},
            {"symbol": "B", "delta": "-0.64", "bid": "13", "ask": "14"},
            {"symbol": "C", "delta": "-0.69", "bid": "15", "ask": "16"},
        ]
        self.assertEqual(R.elegir_contrato(snaps, 0.6, 0.7, 0.65)["symbol"], "B")

    def test_descarta_sin_bid_o_fuera_de_rango(self):
        snaps = [{"symbol": "A", "delta": "0.65", "bid": "0", "ask": "1"},
                 {"symbol": "B", "delta": "0.80", "bid": "1", "ask": "2"},
                 {"symbol": "C", "delta": "x", "bid": "1", "ask": "2"}]
        self.assertIsNone(R.elegir_contrato(snaps, 0.6, 0.7, 0.65))


class Tamano(unittest.TestCase):
    def test_riesgo_incluye_spread_y_tope_prima(self):
        # 0.65 * 3.83 + 1.0 spread = 3.4895 -> 348.95 $
        self.assertAlmostEqual(R.riesgo_un_contrato(-0.65, 3.83, 13.25, 14.25), 348.95, places=2)
        self.assertEqual(R.riesgo_un_contrato(0.65, 100, 1.0, 1.2), 120.0)

    def test_contratos(self):
        self.assertEqual(R.contratos_a_operar(60, 200, 300), 3)
        self.assertEqual(R.contratos_a_operar(250, 200, 300), 1)
        self.assertEqual(R.contratos_a_operar(349, 200, 300), 0)
        self.assertEqual(R.contratos_a_operar(0, 200, 300), 0)
        self.assertEqual(R.contratos_a_operar(349, 200, 400), 1)  # tope 400: la señal de AMD del 10-dic entra

    def test_pnl(self):
        self.assertEqual(R.pnl(14.25, 13.0, 2), -250.0)


class Salidas(unittest.TestCase):
    pos = {"direccion": "PUT", "stop_und": 417.5, "entrada_paper": 13.75}

    def test_cierre_forzado(self):
        self.assertEqual(R.motivo_salida(self.pos, et(15, 50), None, 410, 14, CFG), "cierre 15:50")

    def test_corredor_fin(self):
        c = {"estado": "FIN", "motivo": "salida por trailing", "stop": 417.5}
        self.assertEqual(R.motivo_salida(self.pos, et(11, 0), c, 410, 14, CFG), "Vigía: salida por trailing")

    def test_stop_propio_en_espera_y_trailing(self):
        c = {"estado": "ESPERA", "stop": 417.5, "trail": None}
        self.assertEqual(R.motivo_salida(self.pos, et(11, 0), c, 417.6, 10, CFG), "stop del plan (propio)")
        self.assertIsNone(R.motivo_salida(self.pos, et(11, 0), c, 417.4, 10, CFG))
        c = {"estado": "TRAIL", "stop": 417.5, "trail": 411.0}
        self.assertEqual(R.motivo_salida(self.pos, et(11, 0), c, 411.0, 16, CFG), "trailing (propio)")

    def test_sin_corredor_usa_stop_guardado(self):
        self.assertEqual(R.motivo_salida(self.pos, et(11, 0), None, 418, 10, CFG), "stop del plan (propio)")

    def test_stop_de_prima(self):
        self.assertEqual(R.motivo_salida(self.pos, et(11, 0), None, 415, 6.8, CFG), "stop de prima −50%")
        self.assertIsNone(R.motivo_salida(self.pos, et(11, 0), None, 415, 7.0, CFG))

    def test_call_cruza_hacia_abajo(self):
        self.assertTrue(R.cruzo_nivel("CALL", 99.9, 100))
        self.assertFalse(R.cruzo_nivel("CALL", 100.1, 100))


class Limites(unittest.TestCase):
    def test_dos_perdidas_seguidas(self):
        self.assertEqual(R.dia_parado([50, -10, -20], 2, 450), "2 pérdidas seguidas")
        self.assertIsNone(R.dia_parado([-10, 50, -20], 2, 450))

    def test_tope_diario(self):
        self.assertIn("pérdida del día", R.dia_parado([-200, 100, -400], 2, 450))

    def test_ventana_entrada(self):
        self.assertFalse(R.en_ventana_entrada(et(9, 29), "15:30"))
        self.assertTrue(R.en_ventana_entrada(et(9, 30), "15:30"))
        self.assertFalse(R.en_ventana_entrada(et(15, 30), "15:30"))
        self.assertFalse(R.en_ventana_entrada(et(11, 0, d=12), "15:30"))  # sábado


if __name__ == "__main__":
    unittest.main()
