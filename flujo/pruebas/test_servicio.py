"""flujo v1 — pruebas del servicio (horario, base, rutas, errores de datos)."""
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
os.environ["FLUJO_DB"] = str(Path(tempfile.mkdtemp()) / "flujo.db")
os.environ["FLUJO_CONFIG"] = "/no/existe.toml"
import flujo  # noqa: E402

ET = ZoneInfo("America/New_York")


class Servicio(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        flujo.crear_tablas(self.db)

    def test_horario(self):
        self.assertFalse(flujo.en_horario(datetime(2026, 12, 19, 11, 0, tzinfo=ET)))   # sábado
        self.assertFalse(flujo.en_horario(datetime(2026, 12, 15, 9, 29, tzinfo=ET)))
        self.assertTrue(flujo.en_horario(datetime(2026, 12, 15, 10, 0, tzinfo=ET)))
        self.assertFalse(flujo.en_horario(datetime(2026, 12, 15, 16, 0, 30, tzinfo=ET)))

    def test_guardar_leer(self):
        v = [{"t": 1000 * 60000, "compra": 300.0, "venta": 50.0, "neutro": 0.0, "delta": 250.0, "hueco": False,
              "niveles": {690.0: [300.0, 0.0], 690.1: [0.0, 50.0]}}]
        e = [{"t": 1000 * 60000 + 5, "tipo": "GRANDE", "precio": 690.0, "lado": 1, "valor": 1035000.0}]
        flujo.guardar(self.db, "SPY", v, e)
        flujo.guardar(self.db, "SPY", v, e)   # repetir no duplica
        lv = flujo.leer_velas(self.db, "SPY", 0)
        self.assertEqual(len(lv), 1)
        self.assertEqual((lv[0]["delta"], lv[0]["hueco"], lv[0]["niveles"]["690.1"]), (250.0, False, [0.0, 50.0]))
        self.assertEqual(flujo.leer_eventos(self.db, "SPY", 0), e)

    def test_ticker_no_grabado(self):
        codigo, d = flujo.ruta(self.db, "/api/flujo", {"tk": ["TSLA"]})
        self.assertEqual((codigo, d["error"]), (404, "ticker no grabado"))
        codigo, _ = flujo.ruta(self.db, "/oficina/flujo/api/eventos", {"tk": ["SPY;--"]})
        self.assertEqual(codigo, 404)
        codigo, d = flujo.ruta(self.db, "/oficina/flujo/api/flujo", {"tk": ["spy"]})
        self.assertEqual((codigo, d["tk"], d["velas"]), (200, "SPY", []))

    def test_arranque_en_horario_no_pisa_minutos(self):
        flujo.DESDE_SEGURO.clear()
        flujo.marcar_arranque("SPY", [{"time": str(1000 * 60000 + 30000)}], en_horario=True)
        self.assertEqual(flujo.DESDE_SEGURO["SPY"], 1001 * 60000)
        flujo.marcar_arranque("QQQ", [{"time": str(1000 * 60000 + 30000)}], en_horario=False)
        self.assertEqual(flujo.DESDE_SEGURO["QQQ"], 0)

    def test_error_datos(self):
        def falla(tk):
            raise RuntimeError("datos caído")
        flujo.una_vuelta(falla)
        self.assertIn("datos caído", flujo.ESTADO["error"])
        codigo, d = flujo.ruta(self.db, "/salud", {})
        self.assertEqual((codigo, d["ok"]), (200, True))
        self.assertIn("datos caído", d["error"])


if __name__ == "__main__":
    unittest.main()
