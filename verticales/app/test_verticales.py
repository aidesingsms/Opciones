"""cd verticales/app && python3 -m unittest test_verticales"""
import datetime as D
import json
import os
import sqlite3
import tempfile
import unittest

T = tempfile.mkdtemp()
os.environ.update(SIM_DB=T + "/s.db", VERT_DB=T + "/v.db", VERT_SALIDA=T + "/v.json")
import verticales as v  # noqa: E402

CAMPOS = "id,dia,tk,lado,abierta_ts,vence,entrada,aproximada,estado,parcial_ts,parcial_prima,cierre_ts,cierre_prima"


def h(m, s=0):
    return D.datetime(2026, 12, 23, 10, m, s, tzinfo=v.ET)


class Verticales(unittest.TestCase):
    def setUp(self):
        for f in ("s.db", "v.db"):
            if os.path.exists(f"{T}/{f}"):
                os.remove(f"{T}/{f}")
        self.s = sqlite3.connect(T + "/s.db")
        self.s.execute(f"create table posiciones({CAMPOS})")
        self.c, self.q = v.db(), {}
        v._strikes.clear()
        v.pedir = self.pedir

    def pedir(self, tool, **a):
        if tool == "get_stock_snapshot":
            return [dict(price="700.4")]
        if tool == "get_option_contracts":
            return [dict(root_symbol="SPY", option_type=a["option_type"], expiration_date=a["start_date"], strike_price=str(k),
                         symbol=f"{a['option_type'][0]}{k}") for k in range(690, 712)]
        return [dict(symbol=s, bid=str(self.q[s][0]), ask=str(self.q[s][1])) for s in a["symbols"].split(",") if s in self.q]

    def sim(self, **x):
        d = dict(id=1, dia="2026-12-23", tk="SPY", lado="CALL", abierta_ts=h(5).isoformat(), vence="2026-12-23", entrada=1.5, aproximada=0,
                 estado="ABIERTA", parcial_ts=None, parcial_prima=None, cierre_ts=None, cierre_prima=None) | x
        self.s.execute("delete from posiciones where id=?", (d["id"],))
        self.s.execute(f"insert into posiciones values({','.join('?' * 13)})", [d[k] for k in CAMPOS.split(",")])
        self.s.commit()

    def fila(self):
        return dict(self.c.execute("select * from vertical").fetchone())

    def test_strikes(self):
        ks = [float(k) for k in range(690, 712)]
        self.assertEqual(v.elegir(ks, 700.4, "PUT"), (700, 696))     # 0.5 % = 3.5 -> 696 u 697; empate al primero más cercano
        self.assertEqual(v.elegir(ks, 700.4, "CALL")[0], 701)
        self.assertIsNone(v.elegir([700.0], 700.4, "PUT"))

    def test_call_abre_vertical_de_put_y_compara(self):
        self.q = {f"P{k}": (max(.05, 1.4 - .3 * (700 - k)), max(.06, 1.42 - .3 * (700 - k))) for k in range(690, 701)}
        self.sim(); v.ciclo(self.c, h(5, 10))
        f = self.fila()
        self.assertEqual((f["tipo"], f["k_corto"], f["omitida"]), ("PUT", 700, None))
        cobro = f["credito"]
        self.q[f["corto"]], self.q[f["largo"]] = (.50, .52), (.10, .12)
        self.sim(parcial_ts=h(9).isoformat(), parcial_prima=2.0); v.ciclo(self.c, h(9, 5))
        self.q[f["corto"]], self.q[f["largo"]] = (3.0, 3.1), (.9, 1.0)
        self.sim(parcial_ts=h(9).isoformat(), parcial_prima=2.0, estado="CERRADA", cierre_ts=h(20).isoformat(), cierre_prima=.5); v.ciclo(self.c, h(20, 5))
        v.escribir(self.c, h(21))
        d = json.load(open(T + "/v.json"))
        p = d["ultimas"][0]
        self.assertAlmostEqual(p["v_parcial"], (cobro - .42) * 100 - 2.6, places=2)
        self.assertAlmostEqual(p["n_parcial"], 48.7)
        self.assertAlmostEqual(p["v_motor"], (cobro - 2.2) * 100 - 2.6, places=2)
        self.assertAlmostEqual(p["n_motor"], -101.3)
        self.assertEqual((d["pares"], d["veredicto"]), (1, "EN CURSO"))

    def test_nunca_paga_mas_que_el_ancho(self):
        self.q = {f"P{k}": (1.4 - .3 * (700 - k) if k > 696 else .1, 1.42 - .3 * (700 - k) if k > 696 else .12) for k in range(690, 701)}
        self.sim(); v.ciclo(self.c, h(5, 10)); f = self.fila()
        self.q[f["corto"]], self.q[f["largo"]] = (9, 12), (5, 6)
        self.sim(estado="CERRADA", cierre_ts=h(8).isoformat(), cierre_prima=.1); v.ciclo(self.c, h(8, 5))
        self.assertEqual(self.fila()["motor"], f["k_corto"] - f["k_largo"])

    def test_omite_lo_visto_tarde_y_sin_precio(self):
        self.sim(); v.ciclo(self.c, h(9))
        self.assertEqual(self.fila()["omitida"], "gatillo visto tarde")
        self.sim(id=2, abierta_ts=h(9).isoformat()); v.ciclo(self.c, h(9, 5))
        self.assertEqual(self.c.execute("select omitida from vertical where sim_id=2").fetchone()[0], "sin precio")

    def test_cierre_visto_tarde_no_cuenta(self):
        self.q = {f"P{k}": (max(.05, 1.4 - .3 * (700 - k)), max(.06, 1.42 - .3 * (700 - k))) for k in range(690, 701)}
        self.sim(); v.ciclo(self.c, h(5, 10))
        self.sim(estado="CERRADA", cierre_ts=h(8).isoformat(), cierre_prima=.1); v.ciclo(self.c, h(15)); v.escribir(self.c, h(16))
        d = json.load(open(T + "/v.json"))
        self.assertEqual((d["pares"], d["omitidas"]), (0, {"cierre visto tarde": 1}))

    def test_veredicto(self):
        p = lambda a, b: dict(v_parcial=a, n_parcial=b)
        self.assertEqual(v.veredicto([p(5, 1)] * 59), "EN CURSO")
        self.assertEqual(v.veredicto([p(5, 1)] * 60), "GANA EL VERTICAL")
        self.assertEqual(v.veredicto([p(9, 1)] * 30 + [p(-5, 1)] * 30), "NO GANA EL VERTICAL")
        self.assertEqual(v.veredicto([p(5, 6)] * 60), "NO GANA EL VERTICAL")


if __name__ == "__main__":
    unittest.main()
