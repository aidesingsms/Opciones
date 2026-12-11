"""Prueba de punta a punta con un `datos` falso (HTTP, forma real de Webull) y un bot.db falso de Vigía."""
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

APP = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(APP))
import ejecutor as E  # noqa: E402
from fuentes import Datos, Vigia  # noqa: E402
from libro import Libro  # noqa: E402

ET = ZoneInfo("America/New_York")
ESQUEMA_VIGIA = """
CREATE TABLE decisiones (id INTEGER PRIMARY KEY, ts TEXT, tipo TEXT, gatillo_id INTEGER, ticker TEXT, direccion TEXT,
  etapa TEXT, aprobada INTEGER, conviccion_motor TEXT, conviccion_final TEXT, motivo TEXT, detalle TEXT, mensaje TEXT,
  enviado INTEGER DEFAULT 0, tokens INTEGER DEFAULT 0, costo REAL DEFAULT 0);
CREATE TABLE corredor (gatillo_id INTEGER PRIMARY KEY, ticker TEXT, direccion TEXT, t_act INTEGER, entrada REAL,
  stop REAL, riesgo REAL, mejor REAL, mfe_r REAL, trail REAL, estado TEXT DEFAULT 'ESPERA', vela_aviso TEXT,
  r_aviso REAL, r_salida REAL, motivo TEXT, ts_fin TEXT);
"""


class Mercado:
    """Estado del mercado falso que sirve el `datos` falso."""
    def __init__(self):
        self.precio = {"AMD": 413.67}
        self.opciones = {  # strike -> (delta, bid, ask) para PUT 2026-12-11
            410.0: (-0.56, 10.45, 11.15), 412.5: (-0.60, 11.8, 12.6), 415.0: (-0.6477, 13.25, 14.25),
            417.5: (-0.71, 14.9, 15.9), 420.0: (-0.76, 16.8, 17.9)}
        self.llamadas = []


def servidor(mercado):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            mercado.llamadas.append(q["tool"])
            self.responder(self.resolver(q["tool"], q["args"]))

        def resolver(self, tool, a):
            if tool == "get_stock_snapshot":
                return {"ok": True, "data": [{"symbol": s, "price": str(mercado.precio[s])} for s in a["symbols"]]}
            if tool == "get_option_contracts":
                if a["start_date"] != "2026-12-11":
                    return {"ok": True, "data": []}
                return {"ok": True, "data": [
                    {"symbol": f"AMD261211P{int(k * 1000):08d}", "strike_price": f"{k:.10f}", "expiration_date": "2026-12-11"}
                    for k in mercado.opciones]}
            if tool == "get_option_snapshot":
                if len(a["symbols"]) > 20:
                    return {"ok": False, "message": "symbols size must be between 1 and 20."}
                out = []
                for s in a["symbols"]:
                    k = int(s[-8:]) / 1000
                    d, b, ak = mercado.opciones[k]
                    out.append({"symbol": s, "delta": str(d), "bid": str(b), "ask": str(ak), "strike_price": f"{k:.2f}"})
                return {"ok": True, "data": out}
            return {"ok": False, "message": "tool desconocida"}

        def responder(self, obj):
            b = json.dumps(obj).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class TgFalso:
    def __init__(self):
        self.msgs = []

    def enviar(self, t):
        self.msgs.append(t)
        return True


CFG = {"modo": "simulado", "ciclo_seg": 10, "tickers_excluidos": ["BTC", "MSTR"], "edad_max_senal_min": 2.0,
       "hora_ultima_entrada": "15:30", "hora_cierre": "15:50", "hora_resumen": "16:05", "delta_min": 0.6,
       "delta_max": 0.7, "delta_ideal": 0.65, "hora_corte_0dte": "14:00", "dias_max_vencimiento": 7,
       "rango_strikes_pct": 6.0, "riesgo_por_trade": 200.0, "riesgo_max_un_contrato": 300.0, "max_posiciones": 3,
       "perdidas_seguidas_max": 2, "perdida_diaria_max": 450.0, "stop_prima_pct": 50.0}


class PuntaAPunta(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bot = Path(self.tmp.name) / "bot.db"
        con = sqlite3.connect(self.bot)
        con.executescript(ESQUEMA_VIGIA)
        con.commit()
        con.close()
        self.m = Mercado()
        self.srv = servidor(self.m)
        self.reloj = datetime(2026, 12, 11, 11, 0, 30, tzinfo=ET)
        self.tg = TgFalso()
        self.ej = E.Ejecutor(dict(CFG), Vigia(str(self.bot)),
                             Datos(f"http://127.0.0.1:{self.srv.server_port}/tool"),
                             Libro(str(Path(self.tmp.name) / "ejecutor.db")), self.tg, reloj=lambda: self.reloj)

    def tearDown(self):
        self.srv.shutdown()
        self.tmp.cleanup()

    def vigia(self, sql, *args):
        con = sqlite3.connect(self.bot)
        con.execute(sql, args)
        con.commit()
        con.close()

    def senal(self, gid, ticker="AMD", direccion="PUT", ts="2026-12-11T11:00:00-05:00", enviado=1, corredor=True,
              entrada=413.67, stop=417.5):
        self.vigia("insert into decisiones(ts,tipo,gatillo_id,ticker,direccion,etapa,aprobada,conviccion_final,enviado) "
                   "values(?,?,?,?,?,?,?,?,?)", ts, "SENAL", gid, ticker, direccion, "redactor", 1, "MEDIA", enviado)
        if corredor:
            self.vigia("insert into corredor(gatillo_id,ticker,direccion,t_act,entrada,stop,riesgo,mejor,mfe_r) "
                       "values(?,?,?,?,?,?,?,?,0)", gid, ticker, direccion, 0, entrada, stop, abs(entrada - stop), entrada)

    def test_salta_si_un_contrato_arriesga_mas_del_tope(self):
        # Señal real de AMD del 10-dic: stop a 3.83. Con delta 0.6477: (0.6477*3.83 + 1.0)*100 = 348 > 300 -> se salta
        self.senal(529)
        self.ej.ciclo()
        self.assertEqual(self.ej.libro.abiertas(), [])
        accion, motivo = self.ej.libro.con.execute("select accion, motivo from senales").fetchone()
        self.assertEqual(accion, "SALTADA")
        self.assertIn("1 contrato arriesga 348", motivo)

    def setup_stop_cercano(self):
        self.senal(530, entrada=413.67, stop=414.67)  # stop a 1.0: riesgo 1 contrato = (0.6477*1 + 1)*100 = 164.77
        self.ej.ciclo()
        return self.ej.libro.abiertas()[0]

    def test_tamano_respeta_riesgo(self):
        t = self.setup_stop_cercano()
        self.assertEqual(t["contratos"], 1)
        self.assertEqual(t["entrada_real"], 14.25)
        self.assertEqual(t["entrada_paper"], 13.75)
        self.assertAlmostEqual(t["slippage"], 0.5)
        self.assertIn("Ejecutor [simulado]", self.tg.msgs[0])

    def test_sale_por_stop_propio_con_pnl_realista(self):
        self.setup_stop_cercano()
        self.m.precio["AMD"] = 414.8  # PUT: subió por encima del stop
        self.m.opciones[415.0] = (-0.75, 12.0, 12.6)
        self.reloj = self.reloj.replace(minute=5)
        self.ej.ciclo()
        self.assertEqual(self.ej.libro.abiertas(), [])
        t = self.ej.libro.cerradas_del_dia("2026-12-11")[0]
        self.assertEqual(t["motivo_salida"], "stop del plan (propio)")
        self.assertEqual(t["pnl_real"], round((12.0 - 14.25) * 100, 2))
        self.assertEqual(t["pnl_paper"], round((12.3 - 13.75) * 100, 2))

    def test_sale_cuando_vigia_cierra_el_corredor(self):
        self.setup_stop_cercano()
        self.vigia("update corredor set estado='FIN', motivo='salida por trailing' where gatillo_id=530")
        self.ej.ciclo()
        self.assertEqual(self.ej.libro.cerradas_del_dia("2026-12-11")[0]["motivo_salida"], "Vigía: salida por trailing")

    def test_cierre_forzado_1550(self):
        self.setup_stop_cercano()
        self.reloj = self.reloj.replace(hour=15, minute=50)
        self.ej.ciclo()
        self.assertEqual(self.ej.libro.cerradas_del_dia("2026-12-11")[0]["motivo_salida"], "cierre 15:50")

    def test_senal_opuesta_cierra_y_no_abre(self):
        self.setup_stop_cercano()
        self.senal(531, direccion="CALL", ts="2026-12-11T11:00:20-05:00", entrada=413.67, stop=412.0)
        self.ej.ciclo()
        self.assertEqual(self.ej.libro.abiertas(), [])
        self.assertEqual(self.ej.libro.cerradas_del_dia("2026-12-11")[0]["motivo_salida"], "señal opuesta")

    def test_filtros_de_senal(self):
        self.senal(1, ticker="MSTR")
        self.senal(2, enviado=0)                              # Vigía no la envió: ni se lee
        self.senal(3, ts="2026-12-11T10:55:00-05:00")         # vieja
        self.senal(4, ticker="AMD", corredor=False, ts="2026-12-11T11:00:10-05:00")  # sin plan: espera
        self.ej.ciclo()
        acc = {r["gatillo_id"]: (r["accion"], r["motivo"]) for r in
               self.ej.libro.con.execute("select * from senales").fetchall()}
        self.assertEqual(acc[1], ("SALTADA", "ticker excluido"))
        self.assertNotIn(2, acc)
        self.assertEqual(acc[3][0], "SALTADA")
        self.assertNotIn(4, acc)
        self.assertEqual(self.ej.libro.abiertas(), [])

    def test_apagado_y_limites_del_dia(self):
        self.ej.libro.put("activo", "0")
        self.senal(10, stop=414.67)
        self.ej.ciclo()
        self.assertEqual(self.ej.libro.con.execute("select motivo from senales").fetchone()[0], "ejecutor apagado")
        self.ej.libro.put("activo", "1")
        self.ej.libro.put("parado:2026-12-11", "2 pérdidas seguidas")
        self.senal(11, stop=414.67, ts="2026-12-11T11:00:25-05:00")
        self.ej.ciclo()
        self.assertEqual(self.ej.libro.abiertas(), [])

    def test_dos_perdidas_apagan_el_dia(self):
        for gid, ts in ((20, "11:00:00"), (21, "11:00:20")):
            self.m.opciones[415.0] = (-0.6477, 13.25, 14.25)
            self.m.precio["AMD"] = 413.67
            self.senal(gid, stop=414.67, ts=f"2026-12-11T{ts}-05:00")
            self.ej.ciclo()
            self.m.precio["AMD"] = 414.9
            self.ej.ciclo()
        self.assertEqual(self.ej.libro.get("parado:2026-12-11"), "2 pérdidas seguidas")
        self.assertTrue(any("sin entradas nuevas hoy" in m for m in self.tg.msgs))

    def test_resumen_una_vez(self):
        self.reloj = self.reloj.replace(hour=16, minute=6)
        self.ej.ciclo()
        self.ej.ciclo()
        self.assertEqual(sum("📒" in m for m in self.tg.msgs), 1)

    def test_sin_llaves_de_broker(self):
        import os
        os.environ["WEBULL_APP_KEY"] = "x"
        try:
            with self.assertRaises(SystemExit):
                E.sin_llaves_de_broker()
        finally:
            del os.environ["WEBULL_APP_KEY"]


if __name__ == "__main__":
    unittest.main()
