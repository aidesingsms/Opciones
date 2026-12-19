"""callput-btc v1 — Narrador BTC para miembros: sin enlace al bot, solo 2 lecturas del Narrador, caché.

Correr: cd /opt/opciones/comunidad && python3 -m unittest pruebas/test_btc.py
"""
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import btc  # noqa: E402

HTML = ('<html><head><title>Aidesing Bitcoin Predictions · BTC 5m · 15m</title></head><body>'
        '<div class="clockb"><b id="sessclk">--:--</b><a href="bot/" style="display:block;margin-top:4px">'
        '🤖 Panel del bot →</a></div><script>poll();</script></body></html>')


class Pagina(unittest.TestCase):
    def test_quita_enlace_bot(self):
        t = btc.transformar_pagina(HTML)
        self.assertNotIn("bot/", t)
        self.assertNotIn("Panel del bot", t)
        self.assertIn('<b id="sessclk">--:--</b>', t)   # lo demás queda

    def test_marca_y_manifest(self):
        t = btc.transformar_pagina(HTML)
        self.assertIn("<title>CallPut Academy · Bitcoin</title>", t)
        self.assertIn('rel="manifest"', t)
        self.assertIn("serviceWorker.register", t)


class UpDown(unittest.TestCase):
    def test_up_down_en_vez_de_call_put(self):
        js = ("x.dir === 'UP' ? '▲ CALL' : '▼ PUT'; (d === 'UP' ? '▲ ALCISTA (CALL)' : '▼ BAJISTA (PUT)'); "
              "'. Los compradores del día toman el control; para un CALL, que el retesteo aguante aquí.' "
              "'. Los vendedores del día toman el control; para un PUT, que el retesteo falle aquí.'")
        js += " (lock.side === 'UP' ? '↑ ARRIBA' : '↓ ABAJO')"
        t = btc.transformar_pagina(HTML.replace("poll();", js))
        self.assertIn("'↑ UP' : '↓ DOWN'", t)
        self.assertNotIn("CALL", t)
        self.assertNotIn("PUT", t)
        for texto in ("'▲ UP' : '▼ DOWN'", "'▲ ALCISTA (UP)' : '▼ BAJISTA (DOWN)'",
                      "para UP, que el retesteo aguante", "para DOWN, que el retesteo falle"):
            self.assertIn(texto, t)


class Rutas(unittest.TestCase):
    def test_ruta_estado(self):
        self.assertEqual(btc.ruta_api("/btc/api/estado", {"activo": ["BTC"]}), "/api/estado?activo=BTC")
        self.assertEqual(btc.ruta_api("/btc/api/estado", {}), "/api/estado?activo=BTC")

    def test_ruta_velas(self):
        self.assertEqual(btc.ruta_api("/btc/api/velas", {"tf": ["60"], "activo": ["btc"]}), "/api/velas?tf=60&activo=BTC")
        self.assertIsNone(btc.ruta_api("/btc/api/velas", {"tf": ["../x"]}))
        self.assertIsNone(btc.ruta_api("/btc/api/velas", {"tf": ["60"], "activo": ["ETH"]}))
        self.assertIsNone(btc.ruta_api("/btc/api/velas", {}))

    def test_ruta_desconocida(self):
        for p in ("/btc/bot/api", "/btc/api/estado/x", "/btc/api/parar", "/btc/../admin/lista", "/btc/kalshi/api"):
            self.assertIsNone(btc.ruta_api(p, {}), p)


class Cache(unittest.TestCase):
    def test_cache_ttl(self):
        n = []
        c = btc.Cache()
        cargar = lambda: n.append(1) or b"x"  # noqa: E731
        self.assertEqual(c.get("k", 0.2, cargar), b"x")
        c.get("k", 0.2, cargar)
        self.assertEqual(len(n), 1)
        time.sleep(0.25)
        c.get("k", 0.2, cargar)
        self.assertEqual(len(n), 2)

    def test_cache_una_carga_a_la_vez(self):
        n = []

        def lento():
            n.append(1)
            time.sleep(0.2)
            return b"y"
        c = btc.Cache()
        hilos = [threading.Thread(target=c.get, args=("k", 5, lento)) for _ in range(8)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual(len(n), 1)

    def test_error_no_se_guarda(self):
        c = btc.Cache()

        def falla():
            raise OSError("caído")
        with self.assertRaises(OSError):
            c.get("k", 5, falla)
        self.assertEqual(c.get("k", 5, lambda: b"z"), b"z")


if __name__ == "__main__":
    unittest.main()
