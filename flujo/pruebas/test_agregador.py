"""flujo v1 — pruebas del agregador de operaciones con lado (lógica pura)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
from agregador import Agregador, lado, nivel  # noqa: E402

T0 = 1797600000000  # múltiplo de 60 s


def tk(ms, precio, vol, side="B"):
    return {"time": str(ms), "price": str(precio), "volume": str(vol), "side": side}


def tipos(ag, tipo):
    return [e for e in ag.eventos(0) if e["tipo"] == tipo]


class Lados(unittest.TestCase):
    def test_lados(self):
        self.assertEqual([lado(s) for s in "BSNGL"], [1, -1, 0, 0, 0])
        self.assertEqual(lado("G", {"G": 1, "L": -1}), 1)
        self.assertEqual(lado("L", {"G": 1, "L": -1}), -1)

    def test_nivel(self):
        self.assertEqual(nivel(687.66), 687.7)
        self.assertEqual(nivel(45.123), 45.12)
        self.assertEqual(nivel(150.03), 150.05)


class Agregar(unittest.TestCase):
    def test_dedup(self):
        ag = Agregador("SPY", 1e6)
        lote = [tk(T0 + 1, 690, 100), tk(T0 + 2, 690.1, 50, "S")]
        self.assertEqual(ag.agregar(lote), 2)
        self.assertEqual(ag.agregar(lote), 0)

    def test_iguales_en_el_lote(self):
        ag = Agregador("SPY", 1e6)
        lote = [tk(T0 + 1, 690, 100), tk(T0 + 1, 690, 100), tk(T0 + 2, 690, 5)]
        self.assertEqual(ag.agregar(lote), 3)
        self.assertEqual(ag.velas(0)[0]["compra"], 205)
        self.assertEqual(ag.agregar(lote + [tk(T0 + 1, 690, 100)]), 1)   # tercera igual: nueva
        self.assertEqual(ag.velas(0)[0]["compra"], 305)

    def test_velas_delta(self):
        ag = Agregador("SPY", 1e6)
        ag.agregar([tk(T0 + i, 690, 100) for i in range(3)] + [tk(T0 + 5, 690.1, 50, "S"), tk(T0 + 6, 690, 10, "N")])
        v = ag.velas(0)[0]
        self.assertEqual((v["t"], v["compra"], v["venta"], v["neutro"], v["delta"], v["hueco"]), (T0, 300, 50, 10, 250, False))
        self.assertEqual(v["niveles"], {690.0: [300, 0], 690.1: [0, 50]})

    def test_hueco(self):
        ag = Agregador("SPY", 1e6)
        ag.agregar([tk(T0 + 120000 + i, 690, 1) for i in range(10)])
        ag.agregar([tk(T0 + 60000 + i * 10, 690, 2) for i in range(1000)])
        v = {x["t"]: x["hueco"] for x in ag.velas(0)}
        self.assertTrue(v[T0 + 60000])
        self.assertFalse(v[T0 + 120000])

    def test_grande(self):
        ag = Agregador("SPY", 1e6)
        ag.agregar([tk(T0, 690, 1500), tk(T0 + 1, 690, 100)])
        g = tipos(ag, "GRANDE")
        self.assertEqual(len(g), 1)
        self.assertEqual((g[0]["lado"], g[0]["valor"]), (1, 1035000.0))


class Eventos(unittest.TestCase):
    def historia_10s(self, ag, n=31, vol=100):
        ag.agregar([tk(T0 + i * 10000, 690, vol) for i in range(n)])

    def test_rafaga(self):
        ag = Agregador("SPY", 1e9)
        self.historia_10s(ag)
        ag.agregar([tk(T0 + 31 * 10000 + j, 690, 250) for j in range(4)] + [tk(T0 + 32 * 10000, 690, 1)])
        r = tipos(ag, "RAFAGA")
        self.assertEqual(len(r), 1)
        self.assertEqual((r[0]["t"], r[0]["lado"], r[0]["valor"]), (T0 + 310000, 1, 1000))

    def test_sin_rafaga(self):
        ag = Agregador("SPY", 1e9)
        self.historia_10s(ag)
        ag.agregar([tk(T0 + 31 * 10000, 690, 300), tk(T0 + 32 * 10000, 690, 1)])
        self.assertEqual(tipos(ag, "RAFAGA"), [])

    def minutos(self, ag, n=6):
        for m in range(n):
            ag.agregar([tk(T0 + m * 60000 + 1, 690, 100)])

    def test_absorcion(self):
        ag = Agregador("SPY", 1e9)
        self.minutos(ag)
        m = T0 + 6 * 60000
        ag.agregar([tk(m + i, 690, 200) for i in range(5)] + [tk(m + 70000, 690, 1)])
        a = tipos(ag, "ABSORCION")
        self.assertEqual(len(a), 1)
        self.assertEqual((a[0]["t"], a[0]["lado"]), (m, 1))

    def test_sin_absorcion_si_avanza(self):
        ag = Agregador("SPY", 1e9)
        self.minutos(ag)
        m = T0 + 6 * 60000
        ag.agregar([tk(m + i, 690 + i * 0.25, 200) for i in range(5)] + [tk(m + 70000, 691, 1)])
        self.assertEqual(tipos(ag, "ABSORCION"), [])

    def test_desequilibrio(self):
        ag = Agregador("SPY", 1e9)
        lote = []
        for k, p in enumerate((690.0, 690.1, 690.2)):
            lote += [tk(T0 + k * 3, p, 300), tk(T0 + k * 3 + 1, p, 50, "S")]
        ag.agregar(lote + [tk(T0 + 60001, 690, 1)])
        d = tipos(ag, "DESEQUILIBRIO")
        self.assertEqual(len(d), 1)
        self.assertEqual((d[0]["lado"], d[0]["precio"], d[0]["valor"]), (1, 690.0, 3))

    def test_sin_desequilibrio(self):
        ag = Agregador("SPY", 1e9)
        lote = []
        for k, p in enumerate((690.0, 690.1, 690.2)):
            lote += [tk(T0 + k * 3, p, 100), tk(T0 + k * 3 + 1, p, 50, "S")]
        ag.agregar(lote + [tk(T0 + 60001, 690, 1)])
        self.assertEqual(tipos(ag, "DESEQUILIBRIO"), [])


if __name__ == "__main__":
    unittest.main()
