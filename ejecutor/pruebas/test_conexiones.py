"""Vigía debe cerrar cada conexión a bot.db: si no, la memoria crece hasta el límite del contenedor."""
import gc
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from fuentes import Vigia  # noqa: E402


class ConexionesCerradas(unittest.TestCase):
    def test_no_deja_conexiones_abiertas(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "bot.db")
            con = sqlite3.connect(ruta)
            con.executescript(
                "create table decisiones(id, ts, gatillo_id, ticker, direccion, conviccion_final, tipo, enviado, aprobada);"
                "create table corredor(gatillo_id, entrada, stop, riesgo, estado, trail, motivo);")
            con.close()
            vigia = Vigia(ruta)
            gc.disable()
            try:
                antes = len(os.listdir("/proc/self/fd"))
                for _ in range(20):
                    vigia.senales_desde("2026-01-01")
                    vigia.corredor(1)
                self.assertEqual(len(os.listdir("/proc/self/fd")), antes)
            finally:
                gc.enable()


if __name__ == "__main__":
    unittest.main()
