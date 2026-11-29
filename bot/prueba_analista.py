#!/usr/bin/env python3
"""Prueba de /analiza, /plan y el HTTP del panel con un servicio datos falso. La IA se simula."""
import json, os, sqlite3, sys, tempfile, threading, time, urllib.request
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bot, analista  # noqa: E402
from prueba_simulada import ESQ, fila  # noqa: E402

LLAMADAS = []


class Datos(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj):
        b = json.dumps(obj).encode(); self.send_response(200); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if self.path == "/stream":
            return self._send({"ok": True, "data": []})
        if self.path.startswith("/interno"):
            return self._send({"at": time.time() * 1000, "trades": {"NVDA": {"CALL": {"state": "VIGILANDO"}}},
                               "plans": {"NVDA": {"CALL": {"entry": 157.0, "entrySrc": "Redondo", "stop": 155.8,
                                                           "partial": 157.5, "final": 158.1, "atr": 0.35,
                                                           "gexSig": {"call": 160, "put": 155, "flip": None}}}},
                               "traza": {"NVDACALL": [{"hm": "14:30", "txt": "se fue sin activarse", "sc": 52}]}})

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        t, a = req["tool"], req["args"]
        LLAMADAS.append(t)
        hoy = bot.ahora_et().replace(hour=9, minute=30, second=0, microsecond=0)
        if t == "get_stock_snapshot":
            return self._send({"ok": True, "data": [{"symbol": s, "price": "156.14", "pre_close": "160.0", "high": "159",
                                                     "low": "155.5", "open": "158.9", "extend_hour_last_price": "155.0"}
                                                    for s in a["symbols"].split(",")]})
        if t == "get_stock_bars":
            barras = [{"time": (hoy - timedelta(days=1) + timedelta(minutes=5 * i)).isoformat(), "open": 160, "high": 161,
                       "low": 159, "close": 160, "volume": 1000} for i in range(78)]
            barras += [{"time": (hoy + timedelta(minutes=5 * i)).isoformat(), "open": 159 - i * 0.05, "high": 159.2 - i * 0.05,
                        "low": 158.8 - i * 0.05, "close": 158.9 - i * 0.05, "volume": 2000} for i in range(60)]
            return self._send({"ok": True, "data": [{"symbol": a["symbols"][0], "result": barras}]})
        if t == "get_stock_news":
            return self._send({"ok": True, "data": {"data": [{"title": "Nvidia CEO resigns", "sentiment": "NEGATIVE",
                                                              "publish_time": "2026-11-16 08:01", "source": "Benzinga"}]}})
        if t == "get_stock_earnings_calendar":
            return self._send({"ok": True, "data": [{"expected_publish_date": "2099-11-17", "eps_est": "2.47", "rev_est": "108.8e9"}]})
        if t == "get_macroeconomic_calendar":
            return self._send({"ok": True, "data": [{"event_name": "CPI YoY", "publish_time": hoy.strftime("%Y-%m-%d") + " 08:30:00"},
                                                    {"event_name": "Baker Hughes", "publish_time": "x"}]})
        self._send({"ok": False, "code": "tool", "message": t})


def main():
    tmp = tempfile.mkdtemp()
    reg = os.path.join(tmp, "registro.db")
    con = sqlite3.connect(reg); con.executescript(ESQ)
    fila(con, 1, "NVDA", "PUT", 155.93, 157, 155, 154, (bot.ahora_et() - timedelta(minutes=30)).isoformat(),
         estado="CERRADO", r=-0.23, res="PRIMA")
    srv = HTTPServer(("127.0.0.1", 0), Datos)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    os.environ.update(REGISTRO_TOKEN_MOTOR="tok", TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID="", ANTHROPIC_API_KEY="x")
    cfg = bot.cargar_cfg(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.toml"))
    cfg["bot"]["db"] = os.path.join(tmp, "bot.db")
    cfg["fuentes"].update(registro_db=reg, estado_url=base + "/interno/estado", panel_json="", datos_url=base)
    cfg["ia"]["activo"] = True

    v = bot.Vigia(cfg)
    p = analista.paquete(v, "NVDA")
    assert p["precio"]["cambio_pct"] == -2.41 and p["precio"]["extendido_pct"] == -3.12, p["precio"]
    vel = p["velas_5m"]
    assert vel["vwap"] and vel["maximo"].startswith("159.20 a las 09:30") and len(vel["tramos_30m"]) == 10, vel
    assert vel["ayer"]["cierre"] == 160, vel
    assert p["noticias"][0]["sentimiento"] == "NEGATIVE" and p["earnings"]["fecha"] == "2099-11-17"
    assert p["motor"]["planes"]["CALL"]["entry"] == 157.0 and "score 52" in p["motor"]["traza"][0]
    assert "PRIMA -0.23R" in p["registro"]["gatillos_hoy"][0], p["registro"]
    assert "SPY" in p["mercado"]
    assert analista.macro_hoy(v)[0].endswith("08:30 CPI YoY") or "CPI YoY" in analista.macro_hoy(v)[0]

    # IA simulada: debe recibir los datos y la pregunta
    vistos = {}
    def falsa(sis, usuario, m=300):
        vistos["sis"], vistos["u"] = sis, json.loads(usuario)
        return "QUÉ PASÓ: cayó con la noticia.", 4000, 0.02
    v.trab.v = bot.Vigia(cfg, trabajador=False)
    v.trab.v.analista.llamar = falsa
    out = v.trab.ejecutar("ANALIZA", "nvda", "¿por qué cayó?")
    assert "🤖 NVDA" in out and "QUÉ PASÓ" in out and vistos["u"]["pregunta"] == "¿por qué cayó?", out
    assert "QUÉ ESPERAR" in vistos["sis"]
    out = v.trab.ejecutar("PLAN")
    assert "Plan pre-mercado" in out and "macro_hoy" in vistos["u"] and len(vistos["u"]["tickers"]) == 16, out
    n = v.L.con.execute("select count(*), sum(costo) from decisiones where tipo in ('ANALIZA','PLAN')").fetchone()
    assert n[0] == 2 and n[1] >= 0.04, n

    # HTTP interno del panel
    http = v.trab.servir(0)
    puerto = http.server_address[1]
    def post(path, body, tok="tok"):
        r = urllib.request.Request(f"http://127.0.0.1:{puerto}{path}", data=json.dumps(body).encode(),
                                   headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=20) as x:
                return x.status, json.loads(x.read())
        except urllib.error.HTTPError as e:
            return e.code, None
    st, j = post("/analiza", {"ticker": "NVDA", "pregunta": "hola"})
    assert st == 200 and j["ok"] and "QUÉ PASÓ" in j["texto"] and "<b>" not in j["texto"], j
    assert post("/analiza", {"ticker": "NVDA"}, tok="malo")[0] == 404
    assert post("/analiza", {"ticker": "../etc"})[0] == 400

    # Telegram: /analiza responde al instante y el resultado llega después
    v.trab.v.tg = v.tg
    r = v.comando("/analiza TSLA ¿y mañana?")
    assert "Analizando TSLA" in r
    for _ in range(50):
        if any("🤖 TSLA" in m for m in v.tg.salida):
            break
        time.sleep(0.1)
    assert any("🤖 TSLA" in m for m in v.tg.salida), v.tg.salida
    http.shutdown(); srv.shutdown()
    print("OK: analiza (precio, velas, VWAP, noticias, earnings, motor, registro), plan, HTTP del panel y Telegram")


if __name__ == "__main__":
    main()
