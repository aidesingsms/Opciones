"""Mejorador v1 — anota a cada titular juzgado el cambio real del ticker a 30 y 60 min."""
from datetime import datetime

from acierto import cambio_pct, en_horario, tickers_de

ESQUEMA = """
CREATE TABLE IF NOT EXISTS casos (
  id_noticia TEXT, ticker TEXT, ts_pub TEXT, titulo TEXT, resumen TEXT, fuente TEXT, relacionados TEXT,
  sesgo TEXT, impacto INTEGER, cambio30 REAL, cambio60 REAL, PRIMARY KEY (id_noticia, ticker));
CREATE TABLE IF NOT EXISTS gasto (ts TEXT, usd REAL);
CREATE TABLE IF NOT EXISTS cuaderno (ts TEXT, leccion TEXT, evidencia TEXT);
CREATE TABLE IF NOT EXISTS propuestas (ts TEXT, texto TEXT, acierto_actual REAL, acierto_prop REAL, n INTEGER);
CREATE TABLE IF NOT EXISTS hecho (tarea TEXT PRIMARY KEY, clave TEXT);
"""


def crear_tablas(con):
    con.executescript(ESQUEMA)
    con.commit()


def _titulares(con_noticias, fecha):
    q = ("select id, ts_pub, titulo, resumen, fuente, relacionados, sesgo, impacto, afecta from noticias"
         " where ts_pub like ? and sesgo is not null")
    return [f for f in con_noticias.execute(q, (fecha + "%",)).fetchall() if en_horario(f[1])]


def anotar_dia(con_noticias, con_mej, leer_velas, fecha: str) -> int:
    """Anota los titulares de `fecha` (YYYY-MM-DD ET). Reintenta los que quedaron sin precio.
    Devuelve cuántas filas nuevas o completadas hubo."""
    pendientes = []
    for f in _titulares(con_noticias, fecha):
        for tk in tickers_de(f[8]):
            fila = con_mej.execute("select cambio60 from casos where id_noticia=? and ticker=?", (f[0], tk)).fetchone()
            if fila is None or fila[0] is None:
                pendientes.append((f, tk, fila is None))
    if not pendientes:
        return 0
    velas = leer_velas(sorted({tk for _, tk, _ in pendientes})) or {}
    cambios = 0
    for f, tk, nueva in pendientes:
        ts = int(datetime.fromisoformat(f[1]).timestamp())
        c30, c60 = cambio_pct(velas.get(tk, []), ts, 30), cambio_pct(velas.get(tk, []), ts, 60)
        con_mej.execute("insert or replace into casos values (?,?,?,?,?,?,?,?,?,?,?)",
                        (f[0], tk, f[1], f[2], f[3], f[4], f[5], f[6], f[7], c30, c60))
        cambios += 1 if (nueva or c60 is not None) else 0
    con_mej.commit()
    return cambios
