from datetime import datetime

from main import informe_texto, toca
from acierto import ET

CFG = {"hora_anotar": "16:30", "dia_mejorar": "sabado", "hora_mejorar": "11:00", "min_validacion": 40}


def _et(s):
    return datetime.fromisoformat(s).replace(tzinfo=ET)


def test_toca_anotar_viernes_tarde():
    assert toca(_et("2026-12-18T16:31"), CFG, {}) == ["anotar"]
    assert toca(_et("2026-12-18T16:00"), CFG, {}) == []
    assert toca(_et("2026-12-18T16:31"), CFG, {"anotar": "2026-12-18"}) == []


def test_toca_mejorar_sabado():
    assert toca(_et("2026-12-19T11:05"), CFG, {}) == ["mejorar"]
    assert toca(_et("2026-12-19T11:05"), CFG, {"mejorar": "2026-W51"}) == []
    assert toca(_et("2026-12-20T11:05"), CFG, {}) == []


def test_informe_muestra_chica():
    t = informe_texto({"actual": 0.5, "propuesta": None, "n_val": 12, "recomendar": False,
                       "error": "muestra chica", "diff": ""}, CFG)
    assert "muestra chica" in t
    assert "comprar" not in t.lower() and "vender" not in t.lower()


def test_informe_recomienda():
    t = informe_texto({"actual": 0.58, "propuesta": 0.66, "n_val": 140, "recomendar": True,
                       "error": None, "diff": "- viejo\n+ nuevo", "lecciones": ["x"]}, CFG)
    assert "actual 58%" in t and "propuesto 66%" in t and "aprobar" in t and "+ nuevo" in t
    assert "comprar" not in t.lower() and "vender" not in t.lower()


def test_ejecutar_marca_hecho_aunque_falle():
    import sqlite3
    from anotador import crear_tablas
    from main import ejecutar
    con = sqlite3.connect(":memory:")
    crear_tablas(con)

    def revienta(con, cfg):
        raise RuntimeError("telegram caído")
    ejecutar("mejorar", revienta, con, CFG, _et("2026-12-19T11:05"))
    assert dict(con.execute("select tarea, clave from hecho").fetchall()) == {"mejorar": "2026-W51"}
    assert toca(_et("2026-12-19T11:10"), CFG, {"mejorar": "2026-W51"}) == []
