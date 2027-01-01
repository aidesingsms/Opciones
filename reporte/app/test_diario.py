"""cd reporte/app && python3 -m unittest test_diario"""
import datetime as dt
import unittest
from unittest import mock

import anual
import reporte as r


def et(d, h, m=0, mes=1, anio=2027):
    return dt.datetime(anio, mes, d, h, m, tzinfo=r.ET)


class Corte(unittest.TestCase):
    def test_ultimo_cierre(self):
        for ahora, esperado in [(et(5, 16, 29), "2027-01-04"), (et(5, 16, 30), "2027-01-05"), (et(6, 9), "2027-01-05"),
                                (et(9, 12), "2027-01-08"), (et(10, 20), "2027-01-08"), (et(11, 9), "2027-01-08")]:
            self.assertEqual(r.ultimo_cierre(ahora, "16:30").isoformat(), esperado)


class Diario(unittest.TestCase):
    def correr(self, e, ahora, **kw):
        with mock.patch.object(anual, "generar", **kw) as g, mock.patch.object(r, "guardar_estado") as s, \
                mock.patch.object(r, "log"):
            r.anual_diario(e, ahora, {"anual_hora": "16:30"})
        return g.call_count, s.call_count

    def test_una_vez_por_dia(self):
        e = {}
        self.assertEqual(self.correr(e, et(5, 16, 30)), (1, 1))
        self.assertEqual(self.correr(e, et(5, 16, 31)), (0, 0))
        self.assertEqual(self.correr(e, et(6, 16, 30)), (1, 1))

    def test_sin_sesion_reintenta_hasta_el_dia_siguiente(self):
        e = {}
        self.assertEqual(self.correr(e, et(5, 16, 30), side_effect=r.SinSesion("x"))[0], 1)
        self.assertEqual(self.correr(e, et(5, 16, 45))[0], 0)
        self.assertEqual(self.correr(e, et(6, 9))[0], 1)
        self.assertEqual(e["anual_hecho"], "2027-01-05")


class CambioDeAnio(unittest.TestCase):
    def generar(self, trades, anio=None):
        datos = lambda txs, valor, a, c: {"anio": a, "total": {"n": trades[a], "neto": 0}}
        ahora = et(1, 17)
        with mock.patch.object(anual, "descargar", return_value=([], 0)), mock.patch.object(anual, "analizar", datos), \
                mock.patch.object(anual, "escribir") as w, mock.patch.object(r, "log"), \
                mock.patch.object(anual.dt, "datetime", mock.Mock(now=lambda tz: ahora)):
            anual.generar(anio)
        return [c.args[0]["anio"] for c in w.call_args_list]

    def test_conserva_el_anterior_hasta_el_primer_trade(self):
        self.assertEqual(self.generar({2027: 0, 2026: 9}), [2026])
        self.assertEqual(self.generar({2027: 1, 2026: 9}), [2027])
        self.assertEqual(self.generar({2027: 0, 2026: 0}), [2027])
        self.assertEqual(self.generar({2027: 0, 2026: 9}, 2027), [2027])


if __name__ == "__main__":
    unittest.main()
