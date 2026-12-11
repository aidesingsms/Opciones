"""Base propia del ejecutor (ejecutor.db): señales vistas, trades con P&L doble y estado."""
import sqlite3

ESQUEMA = """
CREATE TABLE IF NOT EXISTS senales (
  gatillo_id INTEGER PRIMARY KEY, decision_id INTEGER, ts_senal TEXT, ticker TEXT, direccion TEXT,
  conviccion TEXT, accion TEXT, motivo TEXT, ts_proc TEXT
);
CREATE TABLE IF NOT EXISTS trades (
  id INTEGER PRIMARY KEY, gatillo_id INTEGER UNIQUE, modo TEXT, ticker TEXT, direccion TEXT, conviccion TEXT,
  contrato TEXT, vence TEXT, strike REAL, delta REAL, contratos INTEGER, riesgo_estimado REAL,
  ts_entrada TEXT, und_entrada REAL, stop_und REAL, bid_e REAL, ask_e REAL, entrada_paper REAL, entrada_real REAL,
  ts_salida TEXT, und_salida REAL, bid_s REAL, ask_s REAL, salida_paper REAL, salida_real REAL,
  motivo_salida TEXT, pnl_paper REAL, pnl_real REAL, slippage REAL, estado TEXT DEFAULT 'ABIERTA'
);
CREATE INDEX IF NOT EXISTS ix_trades_estado ON trades(estado);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""


class Libro:
    def __init__(self, ruta):
        self.con = sqlite3.connect(ruta, timeout=10)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(ESQUEMA)
        self.con.commit()

    # ── estado ──
    def get(self, k, defecto=None):
        r = self.con.execute("select v from kv where k=?", (k,)).fetchone()
        return r[0] if r else defecto

    def put(self, k, v):
        self.con.execute("insert into kv(k,v) values(?,?) on conflict(k) do update set v=excluded.v", (k, str(v)))
        self.con.commit()

    def activo(self):
        return self.get("activo", "1") == "1"

    # ── señales ──
    def vista(self, gatillo_id):
        return self.con.execute("select 1 from senales where gatillo_id=?", (gatillo_id,)).fetchone() is not None

    def marcar(self, s, accion, motivo, ahora):
        self.con.execute("insert or ignore into senales values(?,?,?,?,?,?,?,?,?)",
                         (s["gatillo_id"], s.get("decision_id"), s["ts"], s["ticker"], s["direccion"],
                          s.get("conviccion_final"), accion, motivo, ahora.isoformat(timespec="seconds")))
        self.con.commit()

    # ── trades ──
    def abrir(self, t):
        cols = ",".join(t)
        self.con.execute(f"insert into trades({cols}) values({','.join('?' * len(t))})", list(t.values()))
        self.con.commit()

    def abiertas(self):
        return [dict(r) for r in self.con.execute("select * from trades where estado='ABIERTA' order by id")]

    def cerrar(self, trade_id, datos):
        sets = ",".join(f"{k}=?" for k in datos)
        self.con.execute(f"update trades set {sets}, estado='CERRADA' where id=?", list(datos.values()) + [trade_id])
        self.con.commit()

    def cerradas_del_dia(self, dia_iso):
        return [dict(r) for r in self.con.execute(
            "select * from trades where estado='CERRADA' and substr(ts_salida,1,10)=? order by ts_salida", (dia_iso,))]

    def resumen_senales(self, dia_iso):
        return [dict(r) for r in self.con.execute(
            "select accion, count(*) n from senales where substr(ts_senal,1,10)=? group by accion", (dia_iso,))]
