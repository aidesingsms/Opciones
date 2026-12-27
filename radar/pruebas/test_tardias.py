"""tardias v1 — no se guardan señales de días anteriores que aparecen al recalcular con menos historia."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
os.environ.setdefault("RADAR_DB", str(Path(tempfile.mkdtemp()) / "radar.db"))
os.environ.setdefault("RADAR_CONFIG", "/no/existe.toml")
import radar  # noqa: E402


class Tardias(unittest.TestCase):
    def test_reglas(self):
        ayer, hoy = {"dia": "2026-12-28"}, {"dia": "2026-12-29"}
        self.assertFalse(radar.es_tardia(hoy, None, "2026-12-29"), "señal nueva de hoy se guarda")
        self.assertTrue(radar.es_tardia(ayer, None, "2026-12-29"), "señal nueva de ayer no se guarda")
        self.assertTrue(radar.es_tardia(ayer, {"estado": "CONFIRMADA", "resultado": "STOP"}, "2026-12-29"), "la cerrada no se recalcula")
        self.assertTrue(radar.es_tardia(ayer, {"estado": "FALLÓ", "resultado": None}, "2026-12-29"))
        self.assertFalse(radar.es_tardia(ayer, {"estado": "CONFIRMADA", "resultado": None}, "2026-12-29"), "la abierta se termina de seguir")


if __name__ == "__main__":
    unittest.main()
