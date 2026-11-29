#!/usr/bin/env python3
"""Prueba del Vigía con un registro.db y un motor falsos. No toca nada real ni manda mensajes."""
import json, os, sqlite3, sys, tempfile, threading, time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bot  # noqa: E402

ESQ = """
CREATE TABLE gatillos (id INTEGER PRIMARY KEY, clave TEXT UNIQUE, ts TEXT, ticker TEXT, direccion TEXT, modo TEXT,
 ruta TEXT, conviccion TEXT, regimen TEXT, squeeze INTEGER, volx REAL, espera INTEGER, entrada REAL, entrada_plan REAL,
 stop REAL, parcial REAL, final REAL, atr REAL, bloqueo TEXT, gex_viejo INTEGER, fuentes TEXT, gex TEXT, contrato TEXT,
 prima REAL, prima_stop REAL, modo_global TEXT, version_reglas TEXT, snapshot TEXT, estado TEXT DEFAULT 'ABIERTO',
 ts_parcial TEXT, best REAL, stop_actual REAL, mfe_pct REAL DEFAULT 0, mfe_r REAL, mae_pct REAL DEFAULT 0, mae_r REAL,
 ts_salida TEXT, resultado TEXT, r_final REAL, mov_final_pct REAL, motivo_cierre TEXT, ts_cierre TEXT);
CREATE TABLE log_motor (clave TEXT PRIMARY KEY, ts_visto TEXT, t TEXT, ticker TEXT, txt TEXT);
CREATE TABLE transiciones (ts TEXT, ticker TEXT, direccion TEXT, de TEXT, a TEXT, modo TEXT, ruta TEXT);
"""
ESTADO = {"at": 0, "modo": "MIXTO", "trades": {"SPY": {"CALL": {"state": "VIGILANDO"}, "PUT": {"state": "ACTIVADO"}},
                                               "QQQ": {"CALL": {"state": "VIGILANDO"}, "PUT": {"state": "VIGILANDO"}}},
          "plans": {}, "log": [], "alerts": [],
          "traza": {"NVDACALL": [{"hm": "10:01", "k": "ok", "txt": "x", "sc": 62,
                                  "checks": [{"n": "GEX", "ok": True, "d": "ok"}, {"n": "VWAP", "ok": False, "d": "debajo"}]}]}}


PX = {"NVDA": (157.3, 0.004), "SPY": (740.0, -0.011), "QQQ": (661.0, -0.009), "AAPL": (99.5, 0.0)}


STREAM_VACIO = {"on": False}


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        syms = req["args"]["symbols"].split(",")
        b = json.dumps({"ok": True, "data": [{"symbol": k, "price": str(PX[k][0]), "change_ratio": str(PX[k][1])}
                                             for k in syms if k in PX]}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if self.path == "/stream":
            b = json.dumps({"ok": True, "data": [] if STREAM_VACIO["on"] else
                            [{"symbol": k, "price": str(v), "stream_at": time.time() * 1000, "change_ratio": c}
                             for k, (v, c) in PX.items()]}).encode()
            self.send_response(200); self.end_headers(); self.wfile.write(b); return
        if self.headers.get("Authorization") != "Bearer tok":
            self.send_response(404); self.end_headers(); return
        ESTADO["at"] = time.time() * 1000
        b = json.dumps(ESTADO).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a):
        pass


def fila(con, id_, tk, d, entrada, stop, parcial, final, ts, **kw):
    snap = {"scoreObj": {"score": kw.pop("score", 60), "band": "MEDIA", "parts": [{"k": "Estructura", "pts": 20, "max": 25}]}}
    con.execute("insert into gatillos(id,clave,ts,ticker,direccion,modo,ruta,conviccion,regimen,entrada,stop,parcial,final,atr,"
                "fuentes,gex,contrato,prima,prima_stop,snapshot,estado,r_final,ts_parcial,resultado,gex_viejo) "
                "values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (id_, f"{tk}|{d}|{ts}|{id_}", ts, tk, d, kw.get("modo", "RETESTEO"), "retesteo-bloqueo", kw.get("conv", "ALTA"),
                 "negativo", entrada, stop, parcial, final, kw.get("atr", 0.5),
                 json.dumps({"entrada": kw.get("src", "Mín día"), "parcial": "Redondo", "final": "OI", "stop": "ATR"}),
                 json.dumps({"flip": None, "call": 160, "put": 150}), f"{tk}261116C00157000", 1.2, 0.84,
                 json.dumps(snap), kw.get("estado", "ABIERTO"), kw.get("r"), kw.get("tp"), kw.get("res"), kw.get("gv", 0)))
    con.commit()


def main():
    tmp = tempfile.mkdtemp()
    reg = os.path.join(tmp, "registro.db")
    con = sqlite3.connect(reg); con.executescript(ESQ); con.execute("PRAGMA journal_mode=WAL")
    ahora = bot.ahora_et()
    viejo = (ahora - timedelta(days=2)).isoformat()
    # historial: 12 RETESTEO·ALTA perdedores -> historial flojo
    for i in range(1, 13):
        fila(con, i, "AAPL", "PUT", 100, 101, 99, 97, viejo, estado="CERRADO", r=-0.3, res="FALLIDA")
    with open(os.path.join(tmp, "panel.json"), "w") as fh:
        json.dump({"a": {"kind": "fp"}, "b": {"kind": "fp"}, "open-trades": {"kind": "open"}}, fh)

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ.update(REGISTRO_TOKEN_MOTOR="tok", TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID="")

    cfg = bot.cargar_cfg(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.toml"))
    cfg["bot"]["db"] = os.path.join(tmp, "bot.db")
    cfg["fuentes"].update(registro_db=reg, estado_url=f"http://127.0.0.1:{srv.server_port}/interno/estado",
                          panel_json=os.path.join(tmp, "panel.json"), datos_url=f"http://127.0.0.1:{srv.server_port}")
    cfg["riesgo"].update(inicio="00:00", fin="23:59", zona_muerta=["00:00", "00:00"])
    v = bot.Vigia(cfg)
    v.seguidor._en_sesion = lambda: True
    v.scanner.inicializar()
    v.L.set("resumen_dia", bot.ahora_et().strftime("%Y-%m-%d"))
    v.L.set("revision_dia", bot.ahora_et().strftime("%Y-%m-%d")); v.L.set("aprendizaje_sem", bot.ahora_et().strftime("%G-W%V"))
    v.ciclo()
    assert not v.tg.salida, "no debe avisar del historial previo"

    t = (ahora - timedelta(minutes=3)).isoformat()
    # 13: buena señal CALL de NVDA (pero SPY en PUT activado -> baja convicción)
    fila(con, 13, "NVDA", "CALL", 157.0, 156.0, 157.6, 158.5, t, modo="RUPTURA", conv="ALTA")
    # 14: R:R malo -> rechazada
    fila(con, 14, "GOOGL", "PUT", 283.24, 285.60, 282.5, 280.0, t, modo="RUPTURA")
    # 15: llegó tarde -> rechazada
    fila(con, 15, "MU", "PUT", 717.7, 722.5, 712.0, 705.0, (ahora - timedelta(minutes=10)).isoformat())
    # 16: stop del lado equivocado
    fila(con, 16, "TSLA", "CALL", 380, 382, 383, 386, t)
    # 17: RETESTEO·ALTA con historial flojo
    fila(con, 17, "AAPL", "PUT", 100, 101, 99, 97, t)
    con.execute("insert into log_motor values('k1',?, '10:00','NVDA','Noticia NEGATIVA: algo malo')", (t,)); con.commit()
    v.ciclo()

    dec = {r["gatillo_id"]: dict(r) for r in v.L.con.execute("select * from decisiones where tipo='SENAL'")}
    assert dec[13]["aprobada"] == 1 and dec[13]["enviado"] == 0  # sin Telegram no se marca enviado
    assert dec[14]["aprobada"] == 0 and "R:R a la parcial" in dec[14]["motivo"], dec[14]["motivo"]
    assert dec[15]["aprobada"] == 0 and "tarde" in dec[15]["motivo"]
    assert dec[16]["aprobada"] == 0 and "lado equivocado" in dec[16]["motivo"]
    assert dec[17]["aprobada"] == 1 and "historial flojo" in dec[17]["motivo"], dec[17]["motivo"]
    assert dec[13]["conviccion_final"] == "BAJA", dec[13]  # ALTA -1 SPY PUT -1 noticia
    msg = [m for m in v.tg.salida if "NVDA" in m][0]
    assert "Ahora: NVDA 157.30" in msg and "SPY 740.00 (-1.1%)" in msg, msg
    assert "SPY/QQQ -1.1% hoy en contra" in dec[13]["motivo"], dec[13]["motivo"]
    # seguimiento: la 13 tiene precio 157.3, entrada 157, stop 156 -> +0.3R
    sg = v.L.con.execute("select * from seguimiento where gatillo_id=13").fetchone()
    assert sg and abs(sg["mfe_r"] - 0.3) < 1e-6 and sg["r5"] is None, dict(sg)
    v.L.con.execute("update seguimiento set t_act=t_act-16*60000 where gatillo_id=13"); v.L.con.commit()
    PX["NVDA"] = (156.6, 0.0); v.seguidor.actualizar()
    sg = v.L.con.execute("select * from seguimiento where gatillo_id=13").fetchone()
    assert abs(sg["r5"] + 0.4) < 1e-6 and abs(sg["r15"] + 0.4) < 1e-6 and abs(sg["mae_r"] + 0.4) < 1e-6, dict(sg)
    assert "SEÑAL CALL" in msg and "157.00" in msg and "No se envió ninguna orden" in msg
    assert "checks 1/2" in msg, msg
    print(bot.re.sub(r"<[^>]+>", "", msg))

    # cooldown: otra NVDA CALL al instante -> rechazada (marcamos la anterior como enviada)
    v.L.marcar_enviado(dec[13]["id"])
    fila(con, 18, "NVDA", "CALL", 157.2, 156.2, 157.8, 158.8, (bot.ahora_et() - timedelta(minutes=3)).isoformat())
    v.ciclo()
    d18 = v.L.con.execute("select * from decisiones where gatillo_id=18").fetchone()
    assert d18["aprobada"] == 0 and "cooldown" in d18["motivo"]

    # parcial y cierre de la 13 -> avisos de seguimiento
    n0 = len(v.tg.salida)
    con.execute("update gatillos set ts_parcial=? where id=13", (t,)); con.commit(); v.ciclo()
    con.execute("update gatillos set estado='CERRADO', resultado='FINAL', r_final=1.5, mfe_r=1.6 where id=13"); con.commit(); v.ciclo()
    nuevos = v.tg.salida[n0:]
    assert any("tocó la parcial" in m for m in nuevos) and any("+1.50R" in m for m in nuevos), nuevos
    # la 17 no te llegó como enviada -> su cierre no se avisa
    con.execute("update gatillos set estado='CERRADO', resultado='FALLIDA', r_final=-0.3 where id=17"); con.commit(); v.ciclo()
    assert not any("AAPL PUT</b> cerrado" in m for m in v.tg.salida)

    # comandos
    for c in ("/hoy", "/estado", "/stats", "/datos", "/revision", "/aprendizaje 30", "/silencio 5", "/reanudar", "/ayuda"):
        out = v.comando(c)
        assert out and "Error" not in out, (c, out)
    assert "fp 2" in v.comando("/datos")
    assert "Revisión" in v.comando("/revision") and "Aprendizaje" in v.comando("/aprendizaje 30")
    # la IA de revisión se simula: debe agregar el texto y registrar el costo
    v.analista.ia_activa = lambda dia: True
    v.analista.llamar = lambda s_, u, m=300: ("RESUMEN: prueba.", 1234, 0.01)
    out = v.publicar_revision("APRENDIZAJE", dias=30, enviar=False)
    assert "🤖 RESUMEN: prueba." in out, out
    assert v.L.gasto_ia_hoy(bot.ahora_et().strftime("%Y-%m-%d")) >= 0.01
    v.analista.ia_activa = lambda dia: False
    assert v.silenciado() is False

    # salud: motor deja de publicar en horario
    v.estado = {"at": (time.time() - 600) * 1000}
    v.en_mercado = lambda ahora=None: True
    v.f.estado = lambda: v.estado
    v.chequear_salud()
    assert any("Motor sin publicar" in m for m in v.tg.salida)

    STREAM_VACIO["on"] = True
    px = v.f.precios()
    assert v.f.fuente_precios == "http" and abs(px["SPY"][0] - 740.0) < 1e-9 and "NVDA" in px, px
    print("\nOK: señal, rechazos (R:R, tarde, stop, cooldown), historial, contexto, parcial, cierre, comandos y salud")
    srv.shutdown()


if __name__ == "__main__":
    main()
