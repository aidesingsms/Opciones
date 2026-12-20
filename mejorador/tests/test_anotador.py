import sqlite3
from datetime import datetime

from anotador import anotar_dia, crear_tablas

TS_OK = "2026-12-18T10:00:00-05:00"
T0 = int(datetime.fromisoformat(TS_OK).timestamp())


def _noticias():
    c = sqlite3.connect(":memory:")
    c.execute("create table noticias (id TEXT, ts_pub TEXT, titulo TEXT, resumen TEXT, fuente TEXT,"
              " relacionados TEXT, sesgo TEXT, impacto INTEGER, afecta TEXT)")
    filas = [("a", TS_OK, "t1", "", "f", "", "CALL", 50, '["TSLA"]'),
             ("b", "2026-12-18T15:45:00-05:00", "t2", "", "f", "", "PUT", 50, '["TSLA"]'),
             ("c", TS_OK, "t3", "", "f", "", "PUT", 50, '["XYZ"]'),
             ("d", TS_OK, "t4", "", "f", "", None, None, '["TSLA"]')]
    c.executemany("insert into noticias values (?,?,?,?,?,?,?,?,?)", filas)
    return c


def _velas(tks):
    return {"TSLA": [(T0, 0, 0, 0, 100.0, 1), (T0 + 1800, 0, 0, 0, 100.2, 1), (T0 + 3600, 0, 0, 0, 101.0, 1)]}


def test_anotar_dia_solo_horario_y_sin_duplicar():
    mej = sqlite3.connect(":memory:")
    crear_tablas(mej)
    nuevas = anotar_dia(_noticias(), mej, _velas, "2026-12-18")
    assert nuevas == 2
    filas = dict(mej.execute("select id_noticia, cambio60 from casos").fetchall())
    assert round(filas["a"], 6) == 1.0
    assert filas["c"] is None
    assert "b" not in filas and "d" not in filas
    assert anotar_dia(_noticias(), mej, _velas, "2026-12-18") == 0
    assert mej.execute("select count(*) from casos").fetchone()[0] == 2


def test_anotar_dia_reintenta_sin_precio():
    mej = sqlite3.connect(":memory:")
    crear_tablas(mej)
    anotar_dia(_noticias(), mej, lambda tks: {}, "2026-12-18")
    assert mej.execute("select count(*) from casos where cambio60 is null").fetchone()[0] == 2
    anotar_dia(_noticias(), mej, _velas, "2026-12-18")
    assert mej.execute("select count(*) from casos where cambio60 is not null").fetchone()[0] == 1
