"""cd reporte/app && python3 -m unittest test_cumplimiento"""
import datetime as dt
import unittest

import cumplimiento as k

C = dict(max_por_trade=200.0, max_diario=450.0, entrada_desde="10:00", entrada_hasta="14:00", cumplimiento_desde="2026-12-23")


def op(a, b, pnl, dia=28):
    h = lambda s: dt.datetime(2026, 12, dia, *map(int, s.split(":")))
    return dict(t0=h(a), t1=h(b), pnl=float(pnl), dia=dt.date(2026, 12, dia))


def rotas(*ops):
    return [x["rotas"] for x in k.evaluar(list(ops), C)]


class Cumplimiento(unittest.TestCase):
    def test_horario_incluye_10_00_y_excluye_14_00(self):
        self.assertEqual(rotas(op("9:59", "10:05", 5), op("10:00", "10:05", 5), op("13:59", "14:20", 5), op("14:00", "14:05", 5)),
                         [[k.HORARIO], [], [], [k.HORARIO]])

    def test_perdida_grande_cuenta_solo_el_exceso(self):
        o = k.evaluar([op("10:10", "10:20", -200), op("11:10", "11:20", 50), op("12:00", "12:10", -583)], C)
        self.assertEqual([x["rotas"] for x in o], [[], [], [k.GRANDE]])
        self.assertAlmostEqual(k.costo(k.GRANDE, o, C), -383)

    def test_para_tras_dos_perdidas_seguidas(self):
        r = rotas(op("10:00", "10:10", -20), op("10:15", "10:20", -20), op("10:18", "10:40", 9), op("10:30", "10:35", 90))
        self.assertEqual(r, [[], [], [], [k.RACHA]])     # la de 10:18 ya estaba abierta

    def test_una_ganancia_corta_la_racha(self):
        self.assertEqual(rotas(op("10:00", "10:10", -20), op("10:11", "10:15", 5), op("10:20", "10:25", -20), op("10:30", "10:35", 5)), [[]] * 4)

    def test_maximo_diario_y_dias_separados(self):
        r = rotas(op("10:00", "10:10", -190), op("10:11", "10:12", 1), op("10:20", "10:25", -190), op("10:30", "10:32", 1),
                  op("10:40", "10:45", -190), op("11:00", "11:05", 10), op("11:00", "11:05", 10, dia=29))
        self.assertEqual(r, [[], [], [], [], [], [k.DIARIO], []])

    def test_perdida_grande_permitida_cuenta_como_permitida(self):
        s = "\n".join(k.texto(k.evaluar([op("10:10", "10:20", -300), op("15:00", "15:05", 40)], C), [], C))
        self.assertIn("Entradas permitidas: −$300.00 · entradas que no tocaban: +$40.00", s)

    def test_meta(self):
        bien = k.evaluar([op("10:00", "10:10", 10, dia=1 + i % 28) for i in range(100)], C)
        self.assertIn("Meta cumplida", "\n".join(k.texto([], bien, C)))
        self.assertIn("no subas", "\n".join(k.texto([], bien[:99], C)))
        tarde = k.evaluar([op("15:00", "15:10", 10, dia=1 + i % 28) for i in range(100)], C)
        self.assertIn("Todavía no", "\n".join(k.texto([], tarde, C)))


if __name__ == "__main__":
    unittest.main()
