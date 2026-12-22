import os, sqlite3, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import marcador as M

op = lambda p, m=None: {"dia": "2026-12-22", "tk": "SPY", "lado": "CALL", "parcial": p, "motor": p if m is None else m}


class Marcador(unittest.TestCase):
    def test_vacio(self): r = M.evaluar([]); self.assertEqual((r["n"], r["estado"]), (0, "EN CURSO"))
    def test_29_no_decide(self): self.assertEqual(M.evaluar([op(10)] * 29)["estado"], "EN CURSO")
    def test_aprueba(self): self.assertEqual(M.evaluar([op(10)] * 30)["estado"], "APROBADA")
    def test_falla_una_salida(self): self.assertEqual(M.evaluar([op(10, -1)] * 30)["estado"], "NO APROBADA")
    def test_falla_una_mitad(self): self.assertEqual(M.evaluar([op(50)] * 15 + [op(-1)] * 15)["estado"], "NO APROBADA")
    def test_depende_de_3_mejores(self): self.assertEqual(M.evaluar(([op(500)] + [op(-5)] * 13 + [op(500)]) * 2)["estado"], "APROBADA")
    def test_depende_de_3_mejores_falla(self): self.assertEqual(M.evaluar([op(500)] + [op(-5)] * 14 + [op(500), op(500)] + [op(-5)] * 13)["estado"], "NO APROBADA")
    def test_solo_cuentan_las_primeras_30(self): self.assertEqual(M.evaluar([op(10)] * 30 + [op(-9999)] * 5)["estado"], "APROBADA")

    def test_lee_solo_lo_que_toca(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "s.db"); c = sqlite3.connect(f)
            c.execute("create table posiciones(id integer primary key, dia, tk, lado, modo, estado, aproximada, entrada, parcial_prima, cierre_prima, abierta_ts)")
            base = ("2026-12-22", "SPY", "CALL", "PREMERCADO", "CERRADA", 0, 2.0, 3.0, 2.5, "a")
            cambios = [{}, {0: "2026-12-21"}, {1: "AMD"}, {3: "RETESTEO"}, {4: "ABIERTA"}, {5: 1}, {7: None}]
            for x in cambios: c.execute("insert into posiciones(dia,tk,lado,modo,estado,aproximada,entrada,parcial_prima,cierre_prima,abierta_ts) values(?,?,?,?,?,?,?,?,?,?)", [x.get(i, v) for i, v in enumerate(base)])
            c.commit(); c.close(); o = M.leer(f"file:{f}?mode=ro")
        self.assertEqual([(x["parcial"], x["motor"]) for x in o], [(98.7, 48.7), (48.7, 48.7)])


if __name__ == "__main__": unittest.main()
