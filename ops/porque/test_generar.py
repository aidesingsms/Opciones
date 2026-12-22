import datetime as D, json, os, sqlite3, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generar as P

ET = D.timezone(D.timedelta(hours=-5))
G = {"id": 1, "ts": "2026-12-22T11:00:00-05:00", "ticker": "NVDA", "direccion": "CALL", "modo": "RETESTEO", "ruta": "retesteo-bloqueo", "conviccion": "BAJA", "volx": 0.62,
     "entrada": 100.0, "stop": 98.0, "parcial": 101.0, "final": 103.0, "atr": 1.0, "estado": "ACTIVO", "ts_parcial": None, "ts_cierre": None, "r_final": None, "resultado": None, "et_contrato": None,
     "snapshot": json.dumps({"wait": 4, "scoreObj": {"score": 49}, "plan": {}})}
C = lambda **k: {x["n"]: x for x in P.chequeos_activado({**G, **k}, json.loads(G["snapshot"]))}
fila = lambda txt: {"clave": "k", "ts_visto": "2026-12-22T10:27:03-05:00", "t": "10:27", "ticker": "IWM", "txt": txt}


class Porque(unittest.TestCase):
    def test_retesteo_usa_valores_reales(self):
        c = C(); self.assertEqual([c[n]["v"] for n in ("Retesteo", "Volumen", "Puntaje", "Parcial", "Stop")], ["vela 4", "0.6×", "49", "1.0 ATR", "2.0 ATR"])
        self.assertTrue(all(x["ok"] for x in c.values()))

    def test_limite_exacto_no_pasa(self): self.assertFalse(C(volx=1.5)["Volumen"]["ok"])
    def test_sin_dato_no_finge_aprobado(self): self.assertIsNone(C(volx=None)["Volumen"]["ok"]); self.assertIsNone(C(atr=None)["Stop"]["ok"])

    def test_premercado_no_aplica_filtro(self):
        c = C(modo="PREMERCADO", volx=1.8); self.assertIsNone(c["Volumen"]["ok"]); self.assertNotIn("Retesteo", c)

    def test_descarte(self):
        d = P.descarte(fila("PUT filtro A+B: retesteo descartado a 266.11 (convicción ALTA · parcial a 2.2 ATR (≥1.5) · stop a 4.2 ATR (≥2.5))"))
        self.assertEqual({x["n"]: x["v"] for x in d["chk"] if x["ok"] is False}, {"Convicción": "ALTA", "Parcial": "2.2 ATR", "Stop": "4.2 ATR"}); self.assertEqual((d["lado"], d["precio"]), ("PUT", 266.11))

    def test_descarte_motivo_desconocido_se_ve(self): self.assertEqual([x["v"] for x in P.descarte(fila("CALL filtro A+B: retesteo descartado a 1.00 (sin ATR)"))["chk"] if x["ok"] is False], ["sin ATR"])
    def test_otra_linea_se_ignora(self): self.assertIsNone(P.descarte(fila("CALL STOP 1.00")))

    def test_final_sin_hora_cuenta_como_parcial(self):
        self.assertTrue(P.toco_parcial({**G, "resultado": "FINAL"})); self.assertFalse(P.toco_parcial({**G, "resultado": "STOP"}))
        L = [{**G, "ts": "2026-12-21T11:00:00-05:00", "ts_cierre": "2026-12-21T12:00:00-05:00", "r_final": 1.0, "resultado": r} for r in ["FINAL"] * 10 + ["STOP"] * 20]
        self.assertEqual((P.historial(L, G)["n"], P.historial(L, G)["parcial"]), (30, 10))

    def test_datos_toma_ultimo_dia_y_marca_abierto(self):
        c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
        c.execute(f"create table gatillos({','.join(G)})"); c.execute("create table log_motor(clave,ts_visto,t,ticker,txt)")
        for g in (G, {**G, "id": 2, "ts": "2026-12-21T11:00:00-05:00"}): c.execute(f"insert into gatillos values({','.join('?' * len(G))})", list(g.values()))
        d = P.datos(c, D.datetime(2026, 12, 22, 11, 5, tzinfo=ET)); f, = d["fichas"]
        self.assertEqual((f["id"], f["hora"], f["abierto"], f["viejo"], f["por100"]), ("g-1", "11:03", True, False, None))
        self.assertTrue(P.datos(c, D.datetime(2026, 12, 23, 9, 0, tzinfo=ET))["fichas"][0]["viejo"])


if __name__ == "__main__": unittest.main()
