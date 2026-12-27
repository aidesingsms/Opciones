"""papel v1 — la versión nueva se calcula igual que en el estudio y el registro no se rompe sin datos."""
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
os.environ.setdefault("RADAR_DB", str(Path(tempfile.mkdtemp()) / "radar.db"))
os.environ.setdefault("RADAR_CONFIG", "/no/existe.toml")
import papel  # noqa: E402

T0 = 1798468200                       # inicio de la 2.ª vela
S = {"dir": 1, "lado": "CALL", "tk": "SPY", "dia": "2026-12-28", "px_conf": 100.0, "atr": 1.0, "stop": 99.0, "t_conf": T0, "t_ign": T0 - 180, "volr": 2.0}


def minutos(precios):
    """precios: (o, h, l, c) por minuto desde el cierre de la 2.ª vela."""
    return [(T0 + 180 + 60 * i, *p, 10) for i, p in enumerate(precios)]


class Salida(unittest.TestCase):
    def test_protege_al_devolver_25(self):
        x = papel.salida(S, minutos([(100, 103, 100, 102.9), (102.9, 102.9, 102, 102)]), T0 + 9999)
        self.assertEqual((x["motivo"], round(x["r"], 2)), ("GANANCIA", 2.25))

    def test_no_sale_por_vela_en_contra_antes_de_2(self):
        self.assertIsNone(papel.salida(S, minutos([(100, 101.9, 100, 101.8), (101.8, 101.8, 99.5, 99.6)]), T0 + 180 + 120))

    def test_stop_y_hueco(self):
        self.assertEqual(papel.salida(S, minutos([(100, 100.5, 98.9, 99)]), T0 + 9999)["r"], -1.0)
        self.assertEqual(papel.salida(S, minutos([(98.5, 98.6, 98, 98.2)]), T0 + 9999)["r"], -1.5)

    def test_put_y_tiempo(self):
        s = {**S, "dir": -1, "lado": "PUT", "stop": 101.0}
        x = papel.salida(s, minutos([(100, 100.2, 99, 99.5)] * 30), T0 + 9999)
        self.assertEqual((x["motivo"], x["r"]), ("TIEMPO", 0.5))

    def test_minuto_sin_cerrar_no_cuenta(self):
        self.assertIsNone(papel.salida(S, minutos([(100, 100, 98, 98)]), T0 + 180 + 30))


class Registro(unittest.TestCase):
    def setUp(self):
        papel._DIARIAS.update(dia=None, v={})
        papel._CONTRATOS.clear()
        self.c = sqlite3.connect(":memory:")
        self.B = [{"t": T0 - 360 + 180 * i, "dia": "2026-12-28", "o": 99, "h": 100, "l": 98, "c": 99.5} for i in range(2)]

    def pedir(self, tool, args):
        if tool == "get_stock_bars":
            return [{"symbol": "SPY", "result": [{"time": f"2026-12-{d}T05:00:00", "high": "102", "low": "99", "close": "100"} for d in (17, 18, 21, 22, 23)]}]
        if tool == "get_option_contracts":
            return [{"option_type": "CALL", "strike_price": k, "symbol": f"SPY{k}", "expiration_date": args["start_date"], "root_symbol": "SPY"} for k in ("99", "100", "105")]
        return [{"bid": "1.00", "ask": "1.10", "delta": "0.5"}]

    def test_ciclo_completo(self):
        abierta = minutos([(100, 103, 100, 102.9)])
        papel.actualizar(self.c, "x", dict(S), self.B, abierta, ["SPY"], T0 + 245, self.pedir, print)
        r = papel.resumen(self.c)
        self.assertEqual((r["nueva"]["n"], r["filas"][0]["contrato"], r["filas"][0]["pasa"]), (0, "SPY100", 1))
        self.assertEqual((r["filas"][0]["maximo"], r["filas"][0]["nivel"]), (3.0, 102.25), "abierta: ya protege el 75 % de +3")
        cerrada = abierta + minutos([(0, 0, 0, 0), (102.9, 102.9, 102, 102)])[1:]
        papel.actualizar(self.c, "x", {**S, "resultado": "SALIDA", "r": 2.0, "t_fin": T0 + 300}, self.B, cerrada, ["SPY"], T0 + 305, self.pedir, print)
        r = papel.resumen(self.c)
        self.assertAlmostEqual(r["nueva"]["r"], 2.15)
        self.assertAlmostEqual(r["hoy"]["r"], 1.90)
        self.assertAlmostEqual(r["nueva"]["usd"], -10)

    def test_sin_datos_guarda_el_r(self):
        def falla(*_):
            raise OSError("sin conexión")
        papel.actualizar(self.c, "x", dict(S), self.B, minutos([(100, 100, 98, 98)]), ["SPY"], T0 + 245, falla, lambda *a: None)
        f = papel.resumen(self.c)["filas"][0]
        self.assertEqual((f["r_nueva"], f["usado"], f["ask_ent"]), (-1.0, None, None))


if __name__ == "__main__":
    unittest.main()
