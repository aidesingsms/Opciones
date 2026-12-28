#!/usr/bin/env python3
"""Prueba de /etrade mes con datos falsos. No llama a E*TRADE ni manda mensajes."""
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bot  # noqa: E402


def dia(trades=(), abiertas=(), error=None):
    return {"ok": True, "cuentas": [{"cuenta": "1111", "saldo": {"valor": 5000.0}, "trades": list(trades),
                                     "abiertas": list(abiertas), "error": error}]}


def trade(pnl, contrato="SPY 600 CALL 12/01"):
    return {"contrato": contrato, "pnl": pnl, "comisiones": 1.0}


class MesEtrade(unittest.TestCase):
    def texto(self, datos, hoy=date(2026, 12, 7)):
        self.pedidos = []

        def dia_json(d):
            self.pedidos.append(d)
            r = datos.get(d, dia())
            if isinstance(r, Exception):
                raise r
            return r
        return bot.etrade_mes_texto(hoy, dia_json)

    def test_incluye_hoy_y_salta_fin_de_semana(self):
        t = self.texto({"2026-12-01": dia([trade(100)]), "2026-12-07": dia([trade(-30)])})
        self.assertEqual(self.pedidos, ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07"])
        self.assertIn("+$70.00", t)
        self.assertIn("2 trades · 1 ganadores (50%) · comisiones $2.00", t)
        self.assertIn("Lun 07/12: <b>−$30.00</b>", t)

    def test_une_trade_que_pasa_la_noche(self):
        c = "TSLA 427.5 CALL 12/04"
        t = self.texto({
            "2026-12-02": dia(abiertas=[{"contrato": c, "cantidad": 3, "monto": -2239.53, "comisiones": 1.5}]),
            "2026-12-03": dia(abiertas=[{"contrato": c, "cantidad": -3, "monto": 2437.34, "comisiones": 1.5}])})
        self.assertIn("Jue 03/12: <b>+$197.81</b> · 1 trade", t)
        self.assertNotIn("Sin cerrar", t)

    def test_posicion_sin_cerrar_se_avisa_y_no_se_suma(self):
        t = self.texto({"2026-12-07": dia(abiertas=[{"contrato": "QQQ 500 PUT 12/11", "cantidad": 1, "monto": -90.0, "comisiones": 1}])})
        self.assertIn("Sin operaciones cerradas en el mes", t)
        self.assertIn("Sin cerrar dentro del mes: QQQ 500 PUT 12/11 ×1", t)

    def test_dia_que_falla_se_avisa(self):
        t = self.texto({"2026-12-01": dia([trade(10)]), "2026-12-02": TimeoutError()})
        self.assertIn("Mié 02/12: E*TRADE no respondió", t)
        self.assertIn("+$10.00", t)

    def test_sin_sesion(self):
        self.assertIn("No hay sesión activa", self.texto({"2026-12-01": {"ok": False, "sin_sesion": True}}))


if __name__ == "__main__":
    unittest.main()
