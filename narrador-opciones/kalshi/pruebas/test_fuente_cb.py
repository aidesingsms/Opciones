"""coinbase v1 — de dónde sale el precio que se compara con el objetivo de Kalshi."""
import os, sys, tempfile, time, unittest
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("KALSHI_BASE", tempfile.mkdtemp())
import bot_kalshi as B  # noqa: E402
import fuente_cb as F  # noqa: E402

FIN = 1_798_300_800_000
V15 = {"fin": FIN, "objetivo": 50010.0}   # Crypto.com va +10 sobre el objetivo oficial (50000)


def tk(precio, hace_s=1):
    t = datetime.fromtimestamp(time.time() - hace_s, timezone.utc)
    return {"price": str(precio), "time": t.strftime("%Y-%m-%dT%H:%M:%S.123Z")}


class Elegir(unittest.TestCase):
    def test_usa_coinbase(self):
        self.assertEqual(F.elegir_precio(50010, 49999, 50000, V15, FIN), (49999, "coinbase"))

    def test_sin_coinbase_corrige_el_desvio(self):
        px, fuente = F.elegir_precio(50010, None, 50000, V15, FIN)
        self.assertAlmostEqual(px, 50000)
        self.assertEqual(fuente, "crypto.com ajustado")

    def test_coinbase_muy_separado_no_se_usa(self):
        self.assertEqual(F.elegir_precio(50010, 49000, 50000, V15, FIN)[1], "crypto.com ajustado")

    def test_otra_ventana_no_ajusta(self):
        self.assertEqual(F.elegir_precio(50010, None, 50000, {"fin": FIN - 900000, "objetivo": 49000}, FIN), (50010, "crypto.com"))
        self.assertEqual(F.elegir_precio(50010, None, 50000, {}, FIN), (50010, "crypto.com"))


class Lector(unittest.TestCase):
    def test_lee(self):
        c = F.Coinbase(leer=lambda: tk(50000.5)); c.actualizar()
        self.assertEqual(c.px(), 50000.5)

    def test_ticker_congelado_sin_hora_o_error(self):
        def falla():
            raise OSError("caído")
        for leer in (lambda: tk(50000, hace_s=60), lambda: {"price": "50000"}, falla):
            c = F.Coinbase(leer=leer); c.actualizar()
            self.assertIsNone(c.px())

    def test_lectura_vieja_caduca(self):
        c = F.Coinbase(); c.ult = (time.time() - 6, 50000)
        self.assertIsNone(c.px())


class EnElBot(unittest.TestCase):
    def vuelta(self, cb):
        ahora = B.ahora_ms(); fin = ahora + 60000
        velas = [{"t": ahora - (80 - i) * 60000, "c": 50000 + (i % 2) * 20} for i in range(75)]
        E = {"ts": ahora, "px": 50008, "velas": velas, "ventanas": {"15": {"fin": fin, "objetivo": 50010.0}}}
        m = {"ticker": "KXBTC15M-P", "objetivo": 50000.0, "inicio_ms": ahora - 840000, "fin_ms": fin}
        b = B.Bot(api=None, leer_estado=lambda: E, leer_mercado=lambda a: m, cb=cb)
        b.entrar = lambda *a: None
        b.vigilar_stop = lambda C: None
        b.vuelta(B.cfg("/no/existe.toml"))
        return b

    def test_p_del_bot_sale_de_coinbase(self):
        """Caso del 24-dic: Crypto.com arriba del objetivo y Coinbase debajo. La p de UP debe quedar < 0.50."""
        c = F.Coinbase(); c.ult = (time.time(), 49990.0)
        b = self.vuelta(c)
        self.assertEqual((b.px, b.fuente), (49990.0, "coinbase"))
        self.assertLess(b.p_up, 0.5)
        self.assertFalse(b.zz["KXBTC15M-P"]["arriba"])   # el zigzag usa el mismo precio

    def test_sin_coinbase_usa_ajustado(self):
        b = self.vuelta(None)
        self.assertEqual(b.fuente, "crypto.com ajustado")
        self.assertLess(b.p_up, 0.5)


if __name__ == "__main__":
    unittest.main()
