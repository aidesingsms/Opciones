"""quantiva-e1 v1 — rutas /api/agenda y /api/noticias del Narrador (solo lectura)."""
import importlib.util
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app" / "narrador_opciones.py"


def cargar(tmp):
    os.environ["CONTEXTO_DB"] = str(tmp / "contexto.db")
    os.environ["NOTICIAS_DB"] = str(tmp / "noticias.db")
    os.environ["NO_DB"] = str(tmp / "propia.db")
    spec = importlib.util.spec_from_file_location("narrador_opciones_prueba", APP)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Rutas(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.m = cargar(self.tmp)
        hoy0 = datetime.now(self.m.ET).replace(hour=0, minute=0, second=0, microsecond=0)
        c = sqlite3.connect(self.tmp / "contexto.db")
        c.execute("CREATE TABLE eventos (ts_utc INTEGER, nombre TEXT, impacto TEXT, previo TEXT, pronostico TEXT, real TEXT)")
        self.h = lambda d, hr: int((hoy0 + timedelta(days=d, hours=hr)).timestamp())
        for ts, n in [(self.h(1, 8.5), "manana"), (self.h(0, 14), "hoy tarde"), (self.h(0, 8.5), "hoy temprano"),
                      (self.h(-1, 10), "ayer"), (self.h(9, 10), "lejos")]:
            c.execute("INSERT INTO eventos VALUES (?,?,?,?,?,?)", (ts, n, "alto", "1", "2", None))
        c.commit(); c.close()
        n = sqlite3.connect(self.tmp / "noticias.db")
        n.execute("CREATE TABLE noticias (ts_pub TEXT, ts_visto TEXT, titulo TEXT, titulo_es TEXT, sesgo TEXT, impacto TEXT, razon TEXT, fuente TEXT, relacionados TEXT, afecta TEXT)")
        n.commit(); n.close()

    def test_agenda_orden(self):
        ev = self.m.eventos_rango(self.h(0, 0), self.h(2, 0))
        self.assertEqual([e["nombre"] for e in ev], ["hoy temprano", "hoy tarde", "manana"])
        self.assertEqual(ev[0]["t"], self.h(0, 8.5) * 1000)

    def test_agenda_limites(self):
        self.assertEqual(self.m.dias_agenda("0"), 1)
        self.assertEqual(self.m.dias_agenda("99"), 7)
        self.assertEqual(self.m.dias_agenda(None), 5)
        self.assertEqual(self.m.dias_agenda("x"), 5)

    def test_noticias_tk_invalido(self):
        codigo, _ = self.m.ruta_noticias({"tk": ["SPY;--"]})
        self.assertEqual(codigo, 400)
        codigo, d = self.m.ruta_noticias({"tk": ["MERCADO"], "n": ["500"]})
        self.assertEqual((codigo, d["tk"], d["noticias"]), (200, "MERCADO", []))


if __name__ == "__main__":
    unittest.main()
