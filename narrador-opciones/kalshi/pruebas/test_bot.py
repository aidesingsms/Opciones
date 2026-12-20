"""kalshi v1 — reglas del bot: riesgo, freno, stop, retoma de abiertas y mercados ausentes."""
import csv, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["KALSHI_BASE"] = tempfile.mkdtemp()
import bot_kalshi as B  # noqa: E402

C = B.cfg("/no/existe.toml")


def fila(ts, pnl="", llenado="2", costo="1.76", modo="papel", lado="UP", ticker="KXBTC15M-26DEC161200-00"):
    return {"ts_et": ts, "modo": modo, "ticker": ticker, "lado": lado, "orden_id": "x", "llenado": llenado, "costo": costo, "pnl": pnl}


class Reglas(unittest.TestCase):
    def test_config_igual_a_polymarket(self):
        for k, v in {"usd_por_op": 2.0, "perdida_max_dia": 10.0, "precio_min": 0.85, "precio_max": 0.93, "deslizamiento": 0.02,
                     "seg_min_restantes": 30, "horas_bloqueadas": [6, 15, 23], "max_ordenes_ventana": 3, "stop_modo": "real",
                     "stop_pct": 0.30, "stop_p": 0.50, "stop_desliz": 0.03, "stop_pct_sin_ultimos_seg": 180, "freno_n": 20,
                     "freno_acierto": 0.90, "modo": "papel"}.items():
            self.assertEqual(C[k], v, k)

    def test_pnl_dia(self):
        F = [fila("2026-12-16 09:00:00", pnl="-1.70"), fila("2026-12-16 10:00:00"), fila("2026-12-15 10:00:00", pnl="-5"),
             fila("2026-12-16 11:00:00", pnl="-3", modo="real")]
        self.assertEqual(B.pnl_dia(F, "papel", "2026-12-16", ""), (-1.70, 1.76))

    def test_freno(self):
        F = [fila(f"2026-12-16 1{i % 10}:00:00", pnl="0.24" if i < 17 else "-1.7") for i in range(20)]
        v = B.resumen_freno(F, "papel", "")
        self.assertEqual((v["con_resultado"], v["ganadas"]), (20, 17))
        self.assertIn("freno", B.motivo_freno(v, C))
        self.assertIsNone(B.motivo_freno(B.resumen_freno(F[:19], "papel", ""), C))

    def test_decidir_stop(self):
        self.assertIn("pérdida", B.decidir_stop(C, q=2, costo=1.76, px_lado=0.60, p_lado=0.7, quedan_s=400))
        self.assertIsNone(B.decidir_stop(C, q=2, costo=1.76, px_lado=0.60, p_lado=0.7, quedan_s=100))   # últimos 3 min: no por pérdida
        self.assertIn("p 0.45", B.decidir_stop(C, q=2, costo=1.76, px_lado=0.80, p_lado=0.45, quedan_s=100))
        self.assertIsNone(B.decidir_stop(C, q=2, costo=1.76, px_lado=0.80, p_lado=0.45, quedan_s=10))     # < 15 s: no intenta

    def test_decidir_cobro(self):
        K = dict(C, cobrar_px=0.995)
        self.assertIn("cobro", B.decidir_cobro(K, px_lado=0.995, quedan_s=200))
        self.assertIn("cobro", B.decidir_cobro(K, px_lado=0.998, quedan_s=5))      # cobra aunque falten segundos
        self.assertIsNone(B.decidir_cobro(K, px_lado=0.99, quedan_s=200))
        self.assertIsNone(B.decidir_cobro(K, px_lado=None, quedan_s=200))
        self.assertIsNone(B.decidir_cobro(K, px_lado=0.995, quedan_s=0))
        self.assertIsNone(B.decidir_cobro(C, px_lado=0.999, quedan_s=200))         # cobrar_px 0 = apagado

    def test_orden_cobro(self):
        L = {"yes_bid": 0.996, "no_bid": 0.997}
        self.assertEqual(B.mercado.orden_cobro("UP", L, 0.995), ("ask", 0.995, 0.996))    # vende SÍ, nunca por debajo de 0.995
        self.assertEqual(B.mercado.orden_cobro("DOWN", L, 0.995), ("bid", 0.005, 0.997))  # vende NO: precio en SÍ = 1 − 0.995
        self.assertIsNone(B.mercado.orden_cobro("UP", {"yes_bid": 0.99}, 0.995))
        self.assertIsNone(B.mercado.orden_cobro("DOWN", {"no_bid": None}, 0.995))

    def test_resumen_dias(self):
        F = [fila("2026-12-16 13:00:00", pnl="0.24", modo="real"), fila("2026-12-16 23:55:00", pnl="-1.29", modo="real"),
             fila("2026-12-17 00:20:00", pnl="0.24", modo="real"), fila("2026-12-17 00:50:00", modo="real"),        # abierta: no cuenta
             fila("2026-12-17 01:00:00", llenado="0", modo="real"), fila("2026-12-17 02:00:00", pnl="5", modo="papel")]
        D = B.resumen_dias(F, "real", capital=10.0)
        self.assertEqual([d["dia"] for d in D], ["2026-12-16", "2026-12-17"])
        self.assertEqual((D[0]["operaciones"], D[0]["ganadas"], D[0]["perdidas"], D[0]["pnl"], D[0]["pct"]), (2, 1, 1, -1.05, -10.5))
        self.assertEqual((D[1]["operaciones"], D[1]["ganadas"], D[1]["pnl"], D[1]["pct"], D[1]["acierto"]), (1, 1, 0.24, 2.4, 1.0))

    def test_camino_registra_filas(self):
        ruta = os.path.join(os.environ["KALSHI_BASE"], "camino_prueba.csv")
        B.anotar_camino({"ticker": "KXBTC15M-26DEC172045-45", "lado": "UP"}, quedan=24.4, p_lado=0.3412, lb={"yes_bid": 0.32, "yes_bid_n": 40.0},
                        q=23.0, ruta=ruta)
        B.anotar_camino({"ticker": "KXBTC15M-26DEC172045-45", "lado": "DOWN"}, quedan=10.0, p_lado=None, lb={"no_bid": None}, q=23.0, ruta=ruta)
        filas = list(csv.DictReader(open(ruta)))
        self.assertEqual(len(filas), 2)
        self.assertEqual((filas[0]["lado"], filas[0]["quedan_s"], filas[0]["p_lado"], filas[0]["bid_lado"], filas[0]["bid_n"]), ("UP", "24.4", "0.3412", "0.32", "40.0"))
        self.assertEqual((filas[1]["p_lado"], filas[1]["bid_lado"]), ("", ""))

    def test_venta_sin_llenar_queda_anotada(self):
        class ApiVacia:
            def pedir(self, metodo, ruta, cuerpo=None):
                return 201, {"fill_count": "0", "order_id": "x1"}
        b = B.Bot(api=ApiVacia(), leer_estado=lambda: {}, leer_mercado=lambda a: None)
        r = fila("2026-12-17 20:41:00", llenado="23", costo="19.78", modo="real", lado="UP")
        st = {}
        with self.assertLogs("kalshi", level="INFO") as L:
            b.vender(dict(C, modo="real"), r, st, 23.0, ("ask", 0.29, 0.32), {"yes_bid": 0.32}, "p 0.34 < 0.40", [r])
        self.assertTrue(any("SIN LLENAR" in x for x in L.output))
        self.assertEqual(st["venta"]["intentos"], 1)
        self.assertEqual(st["venta"]["sin_llenar"][0]["limite"], 0.29)

    def test_zigzag_cuenta_cruces(self):
        z = {}
        for t, px in ((0, 101), (2, 99), (5, 99), (10, 101), (15, 101), (20, 99), (300, 99)):
            B.registrar_cruce(z, t, px, objetivo=100.0, cada_s=5)
        self.assertEqual(z["cruces"], [5, 10, 20])               # la muestra de t=2 se ignora (menos de 5 s)
        self.assertEqual(B.cruces_recientes(z, 30, 180), 3)
        self.assertEqual(B.cruces_recientes(z, 300, 180), 0)     # ya pasaron más de 180 s
        self.assertEqual(B.cruces_recientes({}, 30, 180), 0)

    def test_zigzag_modos(self):
        self.assertEqual(B.decidir_zigzag(dict(C, zigzag_modo="sombra", zigzag_seg=180), 2), (False, "zigzag sombra: 2 cruces del objetivo en 180 s (la habría filtrado)"))
        self.assertEqual(B.decidir_zigzag(dict(C, zigzag_modo="real", zigzag_seg=180), 1), (True, "zigzag: 1 cruces del objetivo en 180 s"))
        self.assertEqual(B.decidir_zigzag(dict(C, zigzag_modo="sombra", zigzag_seg=180), 0), (False, ""))
        self.assertEqual(B.decidir_zigzag(dict(C, zigzag_modo="off", zigzag_seg=180), 5), (False, ""))
        self.assertEqual(C["zigzag_modo"], "off")                # sin toml: apagado

    def test_retoma_abiertas(self):
        F = [fila("2026-12-16 09:00:00", pnl="0.2"), fila("2026-12-16 10:00:00"), fila("2026-12-16 10:05:00", llenado="0"),
             fila("2026-12-16 10:10:00", modo="real")]
        self.assertEqual([r["ts_et"] for r in B.abiertas(F, "papel")], ["2026-12-16 10:00:00"])

    def test_sin_mercado(self):
        b = B.Bot(api=None, leer_estado=lambda: {"ts": B.ahora_ms(), "px": 42000, "velas": [{"t": 0, "c": 42000}] * 70, "ventanas": {}},
                  leer_mercado=lambda ahora: None)
        b.vuelta(C)   # no debe fallar
        self.assertEqual(b.ultimo, "sin mercado abierto de Kalshi")

    def test_liquidacion(self):
        self.assertAlmostEqual(B.pnl_final(q=2, costo=1.76, venta_q=0, venta_ingreso=0, gano=True), 0.24)
        self.assertAlmostEqual(B.pnl_final(q=2, costo=1.76, venta_q=2, venta_ingreso=1.10, gano=True), -0.66)
        self.assertAlmostEqual(B.pnl_final(q=2, costo=1.76, venta_q=0, venta_ingreso=0, gano=False), -1.76)

    def test_comision(self):
        self.assertAlmostEqual(B.comision(2, 0.88), 0.02)   # 0.07 × 2 × 0.88 × 0.12 = 0.0148 → 0.02

    def test_horas_bloqueadas_semana_solo_lunes_a_viernes(self):
        from datetime import datetime
        C = {"horas_bloqueadas": [0, 1, 2], "horas_bloqueadas_semana": [7, 8, 9, 10]}
        sabado = datetime(2026, 12, 19, 7, 30, tzinfo=B.ET)
        lunes = datetime(2026, 12, 21, 7, 30, tzinfo=B.ET)
        self.assertFalse(B.hora_bloqueada(C, sabado))
        self.assertTrue(B.hora_bloqueada(C, lunes))
        self.assertTrue(B.hora_bloqueada(C, sabado.replace(hour=1)))
        self.assertFalse(B.hora_bloqueada({"horas_bloqueadas": [0]}, lunes))   # sin la clave = sin bloqueo semanal


class Shard(unittest.TestCase):   # shard v1 (20-dic)
    def test_saldos_por_shard_respuesta_real(self):
        d = {"subaccount_balances": [{"balance": "58.8000", "exchange_index": 0, "subaccount_number": 0},
                                     {"balance": "11.0590", "exchange_index": 2, "subaccount_number": 0},
                                     {"balance": "0.0000", "exchange_index": 3, "subaccount_number": 0},
                                     {"balance": "5.0000", "exchange_index": 2, "subaccount_number": 1}]}
        self.assertEqual(B.saldos_por_shard(d), {0: 58.8, 2: 11.06, 3: 0.0})

    def test_saldos_centavos_y_vacio(self):
        self.assertEqual(B.saldos_por_shard({"subaccount_balances": [{"balance": 2050, "exchange_index": 2}]}), {2: 20.5})
        self.assertEqual(B.saldos_por_shard({}), {})


if __name__ == "__main__":
    unittest.main()
