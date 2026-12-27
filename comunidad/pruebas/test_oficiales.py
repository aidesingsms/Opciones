import os, sys, unittest
from datetime import datetime
sys.path.insert(0, "/opt/opciones/comunidad/app")
os.environ["OFICIALES_JSON"] = "/no/existe.json"
import oficiales as O
T = lambda m, d, h=8: int(datetime(2026, m, d, h, 30, tzinfo=O.ET).timestamp())
EST = {"series": {"CUSR0000SA0": {"2026-10": 200.0, "2026-11": 201.0}, "CUUR0000SA0": {"2026-11": 206.0, "2025-11": 200.0}, "CES0000000001": {"2026-09": 100, "2026-10": 150, "2026-11": 144}},
       "tasas": [["2026-12-09", 3.75, 4.0], ["2026-12-10", 4.0, 4.25]], "at": 0, "dia": "", "n": 0}
class Prueba(unittest.TestCase):
    def test_real_solo_despues_de_publicarse(self):
        e = {"t": T(12, 10) * 1000, "nombre": "CPI MM, SA"}
        self.assertEqual(O.completar(e, EST, T(12, 10) + 60)["real"], "0.5 %")
        self.assertNotIn("real", O.completar(e, EST, T(12, 10) - 60))
        self.assertNotIn("real", e, "no cambia el original")
    def test_mes_faltante_no_se_inventa(self):
        x = O.completar({"t": T(12, 10) * 1000, "nombre": "CPI YY, NSA"}, EST, T(12, 11))
        self.assertEqual((x["previo"], x["real"]), ("", "3.0 %"))
    def test_empleo_y_enero(self):
        x = O.completar({"t": T(12, 4) * 1000, "nombre": "Non-Farm Payrolls"}, EST, T(12, 5))
        self.assertEqual((x["previo"], x["real"]), ("+50 mil", "-6 mil")); self.assertEqual(O.mes_mas("2026-01", -2), "2025-11")
    def test_fed_y_evento_sin_fuente(self):
        x = O.completar({"t": T(12, 9, 14) * 1000, "nombre": O.TASA}, EST, T(12, 11))
        self.assertEqual((x["previo"], x["real"], x["fuente"]), ("3.75–4.00 %", "4.00–4.25 %", "Fed"))
        e = {"t": 1000, "nombre": "ISM Manufacturing PMI"}; self.assertEqual(O.completar(e, EST, 9e9), e)
    def test_cupo(self):
        ahora = T(12, 10) + 300; ev = [{"t": T(12, 10) * 1000, "nombre": "JOLTS Job Openings"}]; hoy = "2026-12-10"
        self.assertTrue(O.toca({**EST, "at": ahora - 700, "dia": hoy, "n": 3}, ev, ahora)); self.assertFalse(O.toca({**EST, "at": ahora - 300, "dia": hoy, "n": 3}, ev, ahora))
        self.assertFalse(O.toca({**EST, "at": 0, "dia": hoy, "n": O.TOPE_DIA}, ev, ahora)); self.assertFalse(O.toca({**EST, "at": ahora - 700}, [], ahora))
if __name__ == "__main__": unittest.main()
