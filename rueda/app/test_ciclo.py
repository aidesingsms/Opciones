"""Recorre el ciclo completo con precios inventados: abre, asigna, vende CALL y entrega."""
import datetime as D
import os
import tempfile
import unittest
from pathlib import Path

T = tempfile.mkdtemp()
os.environ.update(RUEDA_DB=T + "/r.db", RUEDA_SALIDA=T + "/index.html", RUEDA_HISTORIA=str(Path(__file__).parents[1] / "historia"))
import rueda as R  # noqa: E402


class Ciclo(unittest.TestCase):
    def setUp(self):
        Path(T + "/r.db").unlink(missing_ok=True)
        R._contratos.clear(); R._earnings.clear()
        self.reporte = "2026-12-10"
        self.px, self.hora, self.ask_viejo = {"SOFI": 13.0, "F": 12.5, "TQQQ": 52.0}, None, False
        R.pedir = self.pedir
        self.c = R.db()

    def pedir(self, tool, **a):
        if tool == "get_stock_snapshot":
            return [dict(symbol=k, price=str(v)) for k, v in self.px.items()]
        if tool == "get_stock_earnings_calendar":
            return [dict(expected_publish_date=self.reporte, eps_actual="1")] if self.reporte else []
        if tool == "get_option_contracts":
            tk, hoy = a["underlying_symbols"], self.hora.date()
            return [dict(symbol=f"{tk}|{a['option_type']}|{k}", root_symbol=tk, option_type=a["option_type"], strike_price=str(k),
                         expiration_date=(hoy + D.timedelta(days=d)).isoformat()) for d in (8, 30)
                    for k in [round(self.px[tk] * m) for m in (.8, .9, 1, 1.1, 1.2)]]
        out = []
        for s in a["symbols"].split(","):
            tk, _, k = s.split("|")
            cerca = abs(abs(float(k) / self.px[tk] - 1) - .08) < .05
            out.append(dict(symbol=s, strike_price=k, bid="0.40", ask="0.42", delta="0.25" if cerca else "0.9", imp_vol="0.5",
                            quote_time=(self.hora.timestamp() - (9999 if self.ask_viejo else 5)) * 1000))
        return out

    def paso(self, *f):
        self.hora = D.datetime(*f, tzinfo=R.ET)
        R.ciclo(self.c, self.hora)

    def bolsa(self, tk):
        return dict(self.c.execute("select * from bolsa where clave=?", (tk + " 30 días",)).fetchone())

    def test_no_abre_fuera_de_hora_ni_con_precio_viejo(self):
        self.paso(2026, 12, 23, 9, 45)
        self.ask_viejo = True
        self.paso(2026, 12, 23, 11, 0)
        self.assertEqual(self.c.execute("select count(*) from opcion").fetchone()[0], 0)

    def test_ocho_dias_y_treinta_van_aparte(self):
        self.paso(2026, 12, 23, 10, 5)
        self.assertEqual(R.abierta(self.c, "SOFI 8 días")["vence"], "2026-12-31")
        self.assertEqual(R.abierta(self.c, "SOFI 30 días")["vence"], "2027-01-22")

    def test_earnings_bloquea_solo_lo_que_cruza_la_fecha(self):
        self.reporte = "2026-10-27"   # límite estimado: 19-ene
        self.paso(2026, 12, 23, 10, 5)
        self.assertIsNotNone(R.abierta(self.c, "SOFI 8 días"))
        self.assertIsNone(R.abierta(self.c, "SOFI 30 días"))
        self.assertIsNotNone(R.abierta(self.c, "TQQQ 30 días"))

    def test_sin_datos_de_earnings_no_abre_acciones(self):
        self.reporte = None
        self.paso(2026, 12, 23, 10, 5)
        self.assertIsNone(R.abierta(self.c, "SOFI 8 días"))
        self.assertIsNotNone(R.abierta(self.c, "TQQQ 8 días"))

    def test_tqqq_nunca_pasa_de_un_contrato(self):
        self.px["TQQQ"] = 40.0
        self.paso(2026, 12, 23, 10, 5)
        self.assertEqual(R.abierta(self.c, "TQQQ 30 días")["n"], 1)

    def test_vuelta_completa(self):
        self.paso(2026, 12, 23, 10, 5)
        self.paso(2026, 12, 23, 10, 10)
        op = R.abierta(self.c, "SOFI 30 días")
        self.assertEqual((op["tipo"], op["strike"], op["n"]), ("PUT", 12.0, 2))
        self.assertEqual(self.c.execute("select count(*) from opcion").fetchone()[0], 6)
        self.px["SOFI"] = 11.5
        self.paso(2027, 1, 22, 15, 0)
        self.assertEqual(self.bolsa("SOFI")["acciones"], 0)
        self.paso(2027, 1, 22, 16, 6)
        self.assertEqual(self.bolsa("SOFI")["acciones"], 200)
        self.paso(2027, 1, 25, 10, 5)
        op = R.abierta(self.c, "SOFI 30 días")
        self.assertEqual(op["tipo"], "CALL")
        self.assertGreaterEqual(op["strike"], 12 - .40)
        self.px["SOFI"] = 20.0
        self.paso(2027, 2, 25, 16, 6)
        b = self.bolsa("SOFI")
        self.assertEqual(b["acciones"], 0)
        self.assertGreater(b["efectivo"], 2500)
        self.assertIn("ACCIONES ENTREGADAS", Path(T + "/index.html").read_text())


if __name__ == "__main__":
    unittest.main()
