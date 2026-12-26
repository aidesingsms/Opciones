import csv, gzip, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import grabador_flujo as G


def t(i, side="buy"):
    return {"trade_id": i, "side": side, "size": "0.01", "price": "50000.1", "time": "2026-12-26T16:42:02.605200Z"}


def fuente(ids):
    def leer(url):
        tope = int(url.split("after=")[1]) if "after=" in url else 10**12
        return [t(i) for i in sorted(ids, reverse=True) if i < tope][:3]
    return leer


class Trades(unittest.TestCase):
    def test_agresor_es_el_contrario(self):
        self.assertEqual((G.convertir(t(1, "sell"))["agresor"], G.convertir(t(1, "buy"))["agresor"]), ("C", "V"))
        self.assertEqual(G.convertir(t(1))["ts_ms"], 1798303322605)

    def test_pagina_hasta_el_ultimo(self):
        F, faltan = G.nuevas(3, fuente(range(1, 11)), pausa=0)
        self.assertEqual(([f["id"] for f in F], faltan), (list(range(4, 11)), 0))

    def test_sin_novedad_y_arranque(self):
        self.assertEqual(G.nuevas(10, fuente(range(1, 11)), pausa=0), ([], 0))
        F, faltan = G.nuevas(None, fuente(range(1, 11)), pausa=0)
        self.assertEqual(([f["id"] for f in F], faltan), ([8, 9, 10], 0))

    def test_cuenta_huecos(self):
        self.assertEqual(G.nuevas(3, fuente([1, 2, 3, 6, 7]), pausa=0)[1], 2)
        self.assertEqual(G.nuevas(0, fuente(range(1, 11)), paginas=2, pausa=0)[1], 4)

    def test_operacion_que_llega_tarde(self):
        """La 5 aparece después de la 6: no se avanza hasta que pasen 10 s y entonces entran las dos."""
        ts = G.convertir(t(1))["ts_ms"]
        self.assertEqual(G.nuevas(4, fuente([3, 4, 6]), pausa=0, hasta_ms=ts - 1), ([], 0))
        F, faltan = G.nuevas(4, fuente([3, 4, 5, 6]), pausa=0, hasta_ms=ts)
        self.assertEqual(([f["id"] for f in F], faltan), ([5, 6], 0))


class Gex(unittest.TestCase):
    def c(self, k, tipo, oi=10, T=7 / 365): return {"k": k, "tipo": tipo, "T": T, "oi": oi, "iv": .5, "base": 1.0}

    def test_contrato(self):
        v, k, tipo = G.contrato("BTC-29JAN27-90000-C")
        self.assertEqual((G.dia(v * 1000), k, tipo), ("2027-01-29", 90000.0, "C"))

    def test_gamma_contra_diferencia_numerica(self):
        import math
        N = lambda x: .5 * (1 + math.erf(x / 2 ** .5))
        c = self.c(51000, "C", oi=1); s = c["iv"] * c["T"] ** .5
        delta = lambda S: N((math.log(S / c["k"]) + s * s / 2) / s)
        self.assertAlmostEqual(G.gex(c, 50000), (delta(50001) - delta(49999)) / 2 * 50000 ** 2 * .01, delta=.5)

    def test_signo_muros_y_flip(self):
        cs = [self.c(45000, "P", 20), self.c(55000, "C", 20), self.c(60000, "C", 1)]
        r = G.resumen_gex(cs, 50000, 0)
        self.assertEqual((r["muro_call"], r["muro_put"]), (55000, 45000))
        self.assertTrue(45000 < r["flip"] < 55000)
        self.assertLess(G.gex(cs[0], 45000), 0)

    def test_omite_vencidos_y_vacios(self):
        o = {"instrument_name": "BTC-29JAN27-90000-C", "open_interest": 5, "mark_iv": 50, "underlying_price": 50500, "estimated_delivery_price": 50000}
        v = G.contrato(o["instrument_name"])[0]
        self.assertEqual((len(G.preparar([o, {**o, "open_interest": 0}], v - 1)), len(G.preparar([o], v + 1))), (1, 0))


class Archivos(unittest.TestCase):
    def test_parte_por_dia_y_un_encabezado(self):
        d = tempfile.mkdtemp(); f = G.convertir(t(1)); g = {**f, "ts_ms": f["ts_ms"] + 86400000, "id": 2}
        G.escribir("trades", G.C_TRADES, [f, g], d); G.escribir("trades", G.C_TRADES, [{**f, "id": 3}], d)
        self.assertEqual(len(os.listdir(d)), 2)
        R = list(csv.DictReader(gzip.open(os.path.join(d, "trades-2026-12-26.csv.gz"), "rt")))
        self.assertEqual([r["id"] for r in R], ["1", "3"])


if __name__ == "__main__":
    unittest.main()
