"""temprano v1 — evaluador en sombra (sin red)."""
import csv, gzip, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import evaluar_temprano as E  # noqa: E402

BASE = {"narr_edad_s": "1", "objetivo": "100", "p_up": "0.7", "bid": "0.60", "ask": "0.61", "ask_n": "0.62", "bid_n": "0.59",
        "libro_bid": "0.60", "libro_ask": "0.61", "libro_edad_s": "3"}


class Lectura(unittest.TestCase):
    def test_pm_ok_prudente(self):
        m, d = E.lectura("pm", BASE)
        self.assertIsNone(m)
        self.assertEqual((d["up"], d["down"]), (0.62, 0.41))   # para 22: UP 0.62; DOWN 1 − 0.59

    def test_motivos(self):
        self.assertEqual(E.lectura("pm", {**BASE, "narr_edad_s": "30"})[0], "Narrador viejo")
        self.assertEqual(E.lectura("pm", {**BASE, "objetivo": ""})[0], "sin referencia")
        self.assertEqual(E.lectura("pm", {**BASE, "libro_edad_s": "40"})[0], "libro viejo")
        m, d = E.lectura("pm", {**BASE, "libro_ask": "0.70", "libro_edad_s": "25"})   # v2: no se descarta, se paga el peor
        self.assertIsNone(m)
        self.assertEqual(d["up"], 0.70)
        self.assertEqual(E.lectura("kalshi", {**BASE, "ask_n": ""})[0], "sin liquidez")
        self.assertIsNone(E.lectura("kalshi", {**BASE, "libro_edad_s": ""})[0])   # Kalshi no usa libro_*

    def test_lado_mercado_vs_modelo(self):
        d = {"p": 0.3, "up": 0.62, "down": 0.41, "mid": 0.605}
        self.assertEqual(E.lado(d, False)[0], "DOWN")
        self.assertEqual(E.lado(d, True)[0], "UP")


class Regla(unittest.TestCase):
    def test_entrada_sombra(self):
        self.assertTrue(E.entrada_sombra(200, 180, 315, 0.80, 0.70, 0.0, True, False))
        self.assertFalse(E.entrada_sombra(200, 180, 315, 0.80, 0.70, 0.0, True, True))    # ya registrada
        self.assertFalse(E.entrada_sombra(200, 180, 315, 0.80, 0.70, 0.0, False, False))   # datos dudosos
        self.assertFalse(E.entrada_sombra(400, 180, 315, 0.80, 0.70, 0.0, True, False))    # fuera de tramo
        self.assertFalse(E.entrada_sombra(200, 180, 315, None, 0.70, 0.0, True, False))    # sin calibración

    def test_costos_y_wilson(self):
        self.assertAlmostEqual(E.costo("pm", 0.60), 0.609)
        self.assertAlmostEqual(E.costo("kalshi", 0.60), 0.6168)
        self.assertLess(E.wilson(45, 50), 0.9)


class Decidir(unittest.TestCase):
    def test_solo_dias_anteriores(self):
        _, d = E.lectura("kalshi", BASE)
        c = {"dia": "2026-12-22", "s": 1.0, "filas": [(200, None, d), (330, None, {**d, "p": 0.85, "up": 0.88})]}
        cal = {("kalshi", "modelo", "A", 0.7): [("2026-12-21", True)] * 45 + [("2026-12-22", False)] * 100}
        out = E.decidir("kalshi", c, cal)
        self.assertEqual(out["A-modelo"][0], "UP")                 # usa solo el 21-dic (45/45): entra
        self.assertEqual(out["B-modelo"], "sin calibración")
        self.assertEqual(out["REF"][:2], ("UP", 0.88))             # p 0.85 ≥ 0.80 y precio 0.88 en rango


class Archivo(unittest.TestCase):
    def test_carga_e_informe(self):
        with tempfile.TemporaryDirectory() as t:
            with gzip.open(os.path.join(t, "2026-12-21.csv.gz"), "wt") as fh:
                w = csv.DictWriter(fh, ["tipo", "plataforma", "mercado", "inicio_ms", "seg", "settlement"] + list(BASE))
                w.writeheader()
                w.writerow({"tipo": "libro", "plataforma": "pm", "mercado": "s", "inicio_ms": "1797782400000", "seg": "200", **BASE})
                w.writerow({"tipo": "liquidacion", "plataforma": "pm", "mercado": "s", "settlement": "1"})
            contratos, dec = E.evaluar(t)
            self.assertEqual(dec[("pm", "s")]["A-modelo"], "sin calibración")
            texto = E.informe(contratos, dec)
            E.guardar(t, contratos, dec, texto)
            self.assertIn("Polymarket: 1 contratos", texto)
            self.assertTrue(os.path.exists(os.path.join(t, "decisiones.csv")))


class Grupos(unittest.TestCase):   # temprano v2
    def test_fija_c_y_stop(self):
        _, d = E.lectura("kalshi", BASE)
        bien = {**d, "p": 0.85, "up": 0.88}
        cae = {**d, "p": 0.30, "v_up": 0.20}
        c = {"dia": "2026-12-22", "s": 1.0, "filas": [(500, None, bien), (600, None, cae), (890, None, cae)]}
        out = E.decidir("kalshi", c, {})
        lado, px, sin, seg, con, stop = out["C-fija"]
        self.assertEqual((lado, px, seg, stop), ("UP", 0.88, 500, True))
        self.assertAlmostEqual(sin, 1 - E.costo("kalshi", 0.88))                       # ganó al cierre
        self.assertAlmostEqual(con, 0.20 - E.comision_venta("kalshi", 0.20) - E.costo("kalshi", 0.88))
        self.assertEqual(out["A-fija"], "sin lecturas en el tramo")

    def test_sin_stop_en_los_ultimos_15s(self):
        _, d = E.lectura("kalshi", BASE)
        c = {"dia": "2026-12-22", "s": 1.0, "filas": [(500, None, {**d, "p": 0.85, "up": 0.88}), (890, None, {**d, "p": 0.1})]}
        self.assertFalse(E.decidir("kalshi", c, {})["C-fija"][5])

    def test_venta_prudente_pm(self):
        _, d = E.lectura("pm", BASE)
        self.assertEqual((d["v_up"], d["v_down"]), (0.59, 0.38))   # min(0.60, 0.60, 0.59) · 1 − max(0.61, 0.61, 0.62)


if __name__ == "__main__":
    unittest.main()
