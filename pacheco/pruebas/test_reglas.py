"""Pruebas de las reglas de acciones de Pacheco. Correr: python3 -m unittest discover -s /opt/opciones/pacheco/pruebas"""
import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import reglas  # noqa: E402

ET = reglas.ET
LUNES_ABIERTO = datetime(2026, 12, 14, 10, 0, tzinfo=ET)     # lunes 10:00 ET
LUNES_CERRADO = datetime(2026, 12, 14, 17, 5, tzinfo=ET)
SABADO = datetime(2026, 12, 19, 11, 0, tzinfo=ET)


class Mercado(unittest.TestCase):
    def test_horario(self):
        self.assertTrue(reglas.mercado_abierto(LUNES_ABIERTO))
        self.assertFalse(reglas.mercado_abierto(LUNES_CERRADO))
        self.assertFalse(reglas.mercado_abierto(SABADO))
        self.assertFalse(reglas.mercado_abierto(datetime(2026, 12, 14, 9, 29, tzinfo=ET)))
        self.assertTrue(reglas.mercado_abierto(datetime(2026, 12, 14, 9, 30, tzinfo=ET)))
        self.assertFalse(reglas.mercado_abierto(datetime(2026, 12, 14, 16, 0, tzinfo=ET)))


class Resolver(unittest.TestCase):
    def test_exacto_alias_y_parcial(self):
        self.assertEqual(reglas.resolver("radar")[0], "radar")
        self.assertEqual(reglas.resolver("Vigía")[0], "opciones-bot-1")
        self.assertEqual(reglas.resolver("motor")[0], "opciones-motor-1")
        self.assertEqual(reglas.resolver("noticia")[0], "noticias")

    def test_ambiguo_y_desconocido(self):
        c, e = reglas.resolver("obsidian")          # alias explícito
        self.assertEqual(c, "obsidian-mcp")
        c, e = reglas.resolver("opciones")
        self.assertIsNone(c); self.assertIn("varios", e)
        c, e = reglas.resolver("zzz")
        self.assertIsNone(c); self.assertIn("No conozco", e)

    def test_intocables(self):
        for n in ("caddy", "pacheco", "opciones-caddy-1"):
            c, e = reglas.resolver(n)
            self.assertIsNone(c, n); self.assertIn("No puedo tocar", e)


class Validar(unittest.TestCase):
    def test_accion_invalida(self):
        for a in ("down", "rm", "", None, "reiniciar; ls"):
            self.assertFalse(reglas.validar(a, "radar")["ok"], a)

    def test_inyeccion_en_nombre(self):
        for n in ("radar; rm -rf /", "radar && ls", "$(id)", "../etc"):
            self.assertFalse(reglas.validar("reiniciar", n)["ok"], n)

    def test_niveles(self):
        self.assertEqual(reglas.validar("reiniciar", "radar", LUNES_ABIERTO)["nivel"], "normal")
        self.assertEqual(reglas.validar("reiniciar", "datos", LUNES_ABIERTO)["nivel"], "critico")

    def test_regla7_bloquea_app_motor_vigia_en_horario(self):
        for n in ("app", "motor", "vigia"):
            for a in ("iniciar", "parar", "reiniciar"):
                v = reglas.validar(a, n, LUNES_ABIERTO)
                self.assertFalse(v["ok"], (a, n)); self.assertIn("Mercado abierto", v["motivo"])
            self.assertTrue(reglas.validar("reiniciar", n, LUNES_CERRADO)["ok"], n)
            self.assertTrue(reglas.validar("reiniciar", n, SABADO)["ok"], n)

    def test_otros_servicios_si_en_horario(self):
        self.assertTrue(reglas.validar("reiniciar", "radar", LUNES_ABIERTO)["ok"])
        self.assertTrue(reglas.validar("parar", "datos", LUNES_ABIERTO)["ok"])   # datos/registro: solo botón, sin bloqueo horario


class OrdenParar(unittest.TestCase):
    def test_son_ordenes_de_parar(self):
        for t in ("para", "Para.", "PARA!", "pare", "detente", "Detente", "cállate", "callate", "silencio", "basta", "stop",
                  "Pacheco, para", "pacheco detente", "para ya", "para por favor", "¡Cállate!", "ya basta", "  alto  "):
            self.assertTrue(reglas.es_orden_parar(t), t)

    def test_no_son_ordenes_de_parar(self):
        for t in ("para qué sirve el radar", "ve para allá", "reinicia el radar para probar", "parar el motor", "para el motor",
                  "abre la calculadora", "cómo está el servidor", "", None, "paraguay", "stop loss de kalshi", "alto riesgo"):
            self.assertFalse(reglas.es_orden_parar(t), t)


if __name__ == "__main__":
    unittest.main()
