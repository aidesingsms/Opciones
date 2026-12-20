import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from anotador import crear_tablas
from ia import IA, TopeAlcanzado
from mejorar import instrucciones_actuales, juzgar, puntaje, semanal

CFG = {"umbral_pct": 0.15, "min_validacion": 40, "tope_semana_usd": 2.0, "modelo": "x"}
NOTICIAS_PY = "/opt/opciones/noticias/app/noticias.py"


class IAFalsa:
    """Proponer → dos variantes; componer → 'PERFECTA'; juzgar con 'PERFECTA' acierta todo, si no dice NEUTRAL."""

    def __init__(self, verdad):
        self.verdad, self.llamadas = verdad, 0

    def llamar(self, system, user):
        self.llamadas += 1
        if "TAREA: PROPONER" in user:
            return json.dumps({"general": "G {tickers}", "especifica": "E {tickers}", "lecciones": ["leccion 1"]}), 0.01
        if "TAREA: COMPONER" in user:
            return json.dumps({"compuesta": "PERFECTA {tickers}"}), 0.01
        lote = json.loads(user)
        res = [{"i": x["i"], "sesgo": self.verdad[x["titulo"]] if system.startswith("PERFECTA") else "NEUTRAL"}
               for x in lote]
        return json.dumps(res), 0.01


def _mej_con_casos(n_val, n_prueba=40):
    con = sqlite3.connect(":memory:")
    crear_tablas(con)
    verdad = {}
    hoy = datetime.now(timezone.utc).astimezone()
    dias = [hoy - timedelta(days=d) for d in range(1, 7)]
    par = [d for d in dias if d.day % 2 == 0][0]
    impar = [d for d in dias if d.day % 2 == 1][0]
    for k, (dia, n) in enumerate([(par, n_prueba), (impar, n_val)]):
        for j in range(n):
            idn = f"{k}-{j}"
            verdad[idn] = "CALL"
            con.execute("insert into casos values (?,?,?,?,?,?,?,?,?,?,?)",
                        (idn, "SPY", dia.replace(hour=10).isoformat(), idn, "", "f", "", "NEUTRAL", 10, 0.5, 0.5))
    con.commit()
    return con, verdad


def test_instrucciones_actuales_del_juez():
    assert instrucciones_actuales(NOTICIAS_PY).startswith("Eres el agente de NOTICIAS")


def test_puntaje_ausente_cuenta_como_fallo():
    casos = [{"id_noticia": str(i), "cambio60": 0.5} for i in range(4)]
    ver = {"0": "CALL", "1": "CALL", "2": "CALL"}
    assert puntaje(casos, ver, 0.15) == (0.75, 4)


def test_juzgar_respuesta_invalida():
    class Basura:
        def llamar(self, s, u):
            return "basura", 0.0
    assert juzgar(Basura(), "X", [{"id_noticia": "a", "titulo": "t", "resumen": "", "fuente": "", "relacionados": ""}]) == {}


def test_tope_corta_antes_de_llamar():
    con = sqlite3.connect(":memory:")
    crear_tablas(con)
    con.execute("insert into gasto values (?, ?)", (datetime.now(timezone.utc).isoformat(), 1.97))

    class ClienteQueFalla:
        @property
        def messages(self):
            raise AssertionError("no debía llamar a la API")
    ia = IA(con, CFG, cliente=ClienteQueFalla())
    assert round(ia.gasto_semana(), 2) == 1.97
    with pytest.raises(TopeAlcanzado):
        ia.llamar("s", "u")


def test_semanal_muestra_chica_no_recomienda():
    con, verdad = _mej_con_casos(n_val=20)
    ia = IAFalsa(verdad)
    inf = semanal(ia, con, NOTICIAS_PY, CFG)
    assert inf["recomendar"] is False
    assert inf["n_val"] == 20
    assert ia.llamadas == 0
    assert con.execute("select count(*) from cuaderno").fetchone()[0] == 0


def test_semanal_recomienda_si_mejora_en_validacion():
    con, verdad = _mej_con_casos(n_val=60)
    inf = semanal(IAFalsa(verdad), con, NOTICIAS_PY, CFG)
    assert inf["recomendar"] is True
    assert inf["actual"] == 0.0 and inf["propuesta"] == 1.0
    assert inf["texto"].startswith("PERFECTA")
    assert con.execute("select count(*) from propuestas").fetchone()[0] == 1
    assert con.execute("select leccion from cuaderno").fetchall() == [("leccion 1",)]
