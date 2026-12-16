"""quantiva-e1 v1 — Academy recibe solo las claves permitidas de noticias y agenda."""
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app" / "servidor.py"
os.environ.setdefault("DATOS", tempfile.mkdtemp())
spec = importlib.util.spec_from_file_location("comunidad_prueba", APP)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class Filtros(unittest.TestCase):
    def test_filtra_claves(self):
        n = m.filtrar_noticias([{"ts": "2026-12-16T14:00:00Z", "titulo": "Sube el petróleo", "sesgo": "alcista",
                                 "fuente": "X", "razon": "r", "url": "http://x", "impacto": "8"}])
        self.assertEqual(n, [{"ts": "2026-12-16T14:00:00Z", "titulo": "Sube el petróleo", "sesgo": "alcista"}])
        a = m.filtrar_agenda([{"t": 1, "nombre": "IPC", "impacto": "alto", "previo": "1", "pronostico": "2",
                               "real": None, "fed": True, "tipo": "x"}])
        self.assertEqual(a, [{"t": 1, "nombre": "IPC", "impacto": "alto", "previo": "1", "pronostico": "2", "real": None}])

    def test_listas_vacias(self):
        for f in (m.filtrar_noticias, m.filtrar_agenda):
            self.assertEqual(f(None), [])
            self.assertEqual(f([]), [])
            self.assertEqual(f("basura"), [])


if __name__ == "__main__":
    unittest.main()
