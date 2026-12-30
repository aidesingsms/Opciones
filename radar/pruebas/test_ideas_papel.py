import json, os, sys, tempfile, unittest
from datetime import datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import ideas_papel as I
ts = lambda d, h, m: datetime.fromisoformat(f"{d}T{h:02}:{m:02}:05").replace(tzinfo=I.ET).timestamp()
class Falso:
    def __init__(s): s.px = {}; s.vela = []; s.diarias = []; s.q = (1.0, 1.1); s.pedidos = []; s.ahora = 0; s.viejo = False
    def __call__(s, tool, a):
        s.pedidos.append((tool, a))
        if tool == "get_stock_snapshot": return [{"symbol": k, "price": p, "open": o, "pre_close": c, "last_trade_time": (s.ahora - (9999 if s.viejo else 1)) * 1000} for k, (p, o, c) in s.px.items()]
        if tool == "get_option_contracts":
            return [{"option_type": a["option_type"], "strike_price": k, "expiration_date": e, "root_symbol": a["underlying_symbols"], "symbol": f"{a['option_type']}{k}_{e}"} for k in (95, 100, 101) for e in (a["start_date"], a["end_date"])]
        if tool == "get_option_snapshot":
            if s.q is None: raise RuntimeError("sin datos")
            return [{"bid": s.q[0], "ask": s.q[1]}]
        if a["timespan"] == "D": return [{"symbol": k, "result": [{"time": f + "T05:00", "close": c} for f, c in s.diarias]} for k in a["symbols"]]
        return [{"result": s.vela}]
class T(unittest.TestCase):
    def setUp(s): s.d = tempfile.mkdtemp(); s.db, s.js = s.d + "/i.db", s.d + "/i.json"; s.f = Falso()
    def ir(s, d, h, m): s.f.ahora = ts(d, h, m); r = I.correr(s.f.ahora, s.f, s.db, s.js); return r and json.load(open(s.js))
    def test_hueco_call_y_tiempo(s):
        s.f.px = {"SPY": (101.5, 101, 100), "QQQ": (100.5, 101, 100), "IWM": (100.3, 100.2, 100)}
        r = s.ir("2027-01-05", 10, 0); s.assertEqual([(f["tk"], f["lado"], f["stop"]) for f in r["filas"]], [("SPY", "CALL", 101)])
        s.assertEqual(r["filas"][0]["contrato"], "CALL101_2027-01-05"); s.assertEqual(len(s.ir("2027-01-05", 10, 1)["filas"]), 1)
        s.f.px["SPY"] = (103, 101, 100); s.f.q = (2.0, 2.1); r = s.ir("2027-01-05", 15, 55); f = r["filas"][0]
        s.assertEqual(f["motivo"], "15:55"); s.assertAlmostEqual(f["usd"], (2 - 1.1) * 100 - 1.3); s.assertAlmostEqual(f["pct"], (103 / 101.5 - 1) * 100 - .02)
    def test_hueco_put_stop(s):
        s.f.px = {"SPY": (98.5, 99, 100)}; s.assertEqual(s.ir("2027-01-05", 10, 0)["filas"][0]["lado"], "PUT")
        s.f.vela = [{"time": datetime.fromtimestamp(ts("2027-01-05", 9, 59)).astimezone().isoformat(), "high": 99.5, "low": 98}]
        s.assertIsNone(s.ir("2027-01-05", 10, 5)["filas"][0]["t_sal"])            # vela anterior a la entrada no cuenta
        s.f.vela = [{"time": datetime.fromtimestamp(ts("2027-01-05", 10, 6)).astimezone().isoformat(), "high": 99.1, "low": 98}]
        f = s.ir("2027-01-05", 10, 7)["filas"][0]; s.assertEqual((f["motivo"], f["px_sal"]), ("STOP", 99))
        s.f.vela = []
    def test_stop_con_salto(s):
        s.f.px = {"SPY": (101.5, 101, 100)}; s.ir("2027-01-05", 10, 0); s.f.px = {"SPY": (100, 101, 100)}
        s.assertEqual(s.ir("2027-01-05", 10, 9)["filas"][0]["px_sal"], 100)
    def diarias(s, fin, ult):
        d = datetime.fromisoformat(fin); F = []
        while len(F) < 220:
            d -= timedelta(days=1)
            if d.weekday() < 5: F.insert(0, d.date().isoformat())
        C = [80 + i * .1 for i in range(220 - len(ult))] + ult; return list(zip(F, C))
    def test_rebote(s):
        s.f.diarias = s.diarias("2027-01-05", [106, 105, 104]); s.f.px = {"SPY": (103, 104, 104)}
        s.assertEqual(s.ir("2027-01-05", 15, 50)["filas"], [])
        r = s.ir("2027-01-05", 15, 57); s.assertEqual([f["idea"] for f in r["filas"]], ["REBOTE_A", "REBOTE_B"]); s.assertTrue(r["filas"][0]["contrato"].startswith("CALL"))
        s.f.diarias = s.diarias("2027-01-06", [106, 105, 104, 103]); s.f.px = {"SPY": (103.5, 103, 103)}
        r = {f["idea"]: f["motivo"] for f in s.ir("2027-01-06", 15, 57)["filas"]}; s.assertEqual(r, {"REBOTE_A": None, "REBOTE_B": "REBOTÓ"})
    def test_reglas(s):
        base = [100 + i * .1 for i in range(210)]
        s.assertFalse(I.entra_rebote("REBOTE_B", [200] * 210 + [103, 102, 101, 100])); s.assertTrue(I.entra_rebote("REBOTE_B", base + [120, 119, 118, 117]))
        s.assertEqual(I.sale_rebote("REBOTE_B", base + [110, 109], 5), "TIEMPO"); s.assertIsNone(I.sale_rebote("REBOTE_A", base + [110, 109], 9)); s.assertEqual(I.sale_rebote("REBOTE_A", base + [110, 109], 10), "TIEMPO")
    def test_sin_cotizacion_feriado_y_fuera_de_hora(s):
        s.f.px = {"SPY": (101.5, 101, 100)}; s.f.viejo = True; s.assertEqual(s.ir("2027-01-05", 10, 0)["filas"], [])
        s.f.viejo = False; s.f.q = None; f = s.ir("2027-01-05", 10, 1)["filas"][0]; s.assertIsNone(f["ask_ent"])
        s.assertFalse(s.ir("2027-01-09", 10, 0)); s.assertFalse(s.ir("2027-01-05", 16, 0))
    def test_veredicto(s):
        s.assertEqual(I.veredicto([1] * 29), "EN CURSO"); s.assertEqual(I.veredicto([1] * 30), "APROBADA"); s.assertEqual(I.veredicto([-1] * 27 + [50] * 3), "NO APROBADA")
unittest.main()
