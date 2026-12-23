import os
import tempfile
import unittest
from unittest import mock

import ruptura_btc as R

T0 = 1_797_900_000 // 300 * 300


def velas(ultima, n=60):
    base = [{"t": T0 + i * 300, "o": 100.0, "h": 101.0, "l": 99.0, "c": 100.0, "v": 10.0} for i in range(n)]
    return base + [{"t": T0 + n * 300, "o": 100.0, **ultima}]


SUBE = {"h": 104.0, "l": 100.0, "c": 103.0, "v": 90.0}
BAJA = {"h": 100.0, "l": 96.0, "c": 97.0, "v": 90.0}


class Regla(unittest.TestCase):
    def test_arriba_y_abajo(self):
        s = R.detectar(velas(SUBE), 60)
        self.assertEqual((s["direccion"], s["nivel"], s["stop"], s["vol_x"]), ("ARRIBA", 101.0, 100.0, 9.0))
        self.assertEqual(R.detectar(velas(BAJA), 60)["direccion"], "ABAJO")

    def test_sin_volumen_o_sin_cierre_fuera(self):
        self.assertIsNone(R.detectar(velas({**SUBE, "v": 79.0}), 60))
        self.assertIsNone(R.detectar(velas({**SUBE, "c": 100.9}), 60))
        self.assertIsNone(R.detectar(velas(SUBE), 47))

    def test_vela_abierta_se_descarta(self):
        fila = [T0, 99, 101, 100, 100.5, 5]
        self.assertEqual(R.ordenar([fila], T0 + 299), [])
        self.assertEqual(R.ordenar([fila], T0 + 300)[0]["l"], 99.0)
        with self.assertRaises(ValueError):
            R.ordenar({"message": "error"}, T0)


class Avisos(unittest.TestCase):
    def setUp(self):
        self.v, self.cierre = velas(SUBE), T0 + 61 * 300

    def test_no_repite_ni_avisa_viejas(self):
        self.assertEqual(len(R.nuevas(self.v, {}, self.cierre + 10)), 1)
        self.assertEqual(R.nuevas(self.v, {"visto": self.cierre}, self.cierre + 10), [])
        self.assertEqual(R.nuevas(self.v, {}, self.cierre + R.MAX_ATRASO + 1), [])

    def test_pausa_solo_en_la_misma_direccion(self):
        hace_1h = self.cierre - 3600
        self.assertEqual(R.nuevas(self.v, {"ultimos": {"ARRIBA": hace_1h}}, self.cierre), [])
        self.assertEqual(len(R.nuevas(self.v, {"ultimos": {"ABAJO": hace_1h}}, self.cierre)), 1)

    def test_resultado_con_signo(self):
        sig = [{"t": self.cierre + i * 300, "h": 105.0, "l": 95.0, "c": 98.0} for i in range(24)]
        caso = {"cierre_ts": str(self.cierre), "precio": "100", "direccion": "ABAJO"}
        self.assertIsNone(R.resultado(caso, sig[:23]))
        self.assertEqual(R.resultado(caso, sig), {"ret_30m": 2.0, "ret_1h": 2.0, "ret_2h": 2.0,
                                                  "max_favor": 5.0, "max_contra": -5.0})

    def test_ciclo_completo_y_reintento(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.multiple(R, DIR=d, ESTADO=os.path.join(d, "e.json"), CASOS=os.path.join(d, "c.csv"),
                                    ESPERA_CIERRE=0, bajar=lambda _: self.v), \
                mock.patch.object(R.time, "time", return_value=self.cierre + 10), \
                mock.patch.object(R, "enviar", side_effect=RuntimeError("caído")) as envio, \
                mock.patch("builtins.print"):
            with self.assertRaises(RuntimeError):
                R.revisar()
            self.assertEqual((R.leer_estado(), R.leer_casos()), ({}, []))
            envio.side_effect = None
            R.revisar()
            R.revisar()
            self.assertEqual(envio.call_count, 2)   # falla + reintento; la tercera no repite
            self.assertEqual(len(R.leer_casos()), 1)


if __name__ == "__main__":
    unittest.main()
