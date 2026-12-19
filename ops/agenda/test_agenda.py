"""Pruebas de la agenda diaria de trading. Correr: python3 -m pytest ops/agenda -q  (o python3 ops/agenda/test_agenda.py)"""
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agenda as a

CFG = a.cargar()


def et(*args):
    return datetime(*args, tzinfo=a.ET)


def test_envia_dia_habil_en_la_ventana():
    assert a.debe_enviar(et(2026, 12, 22, 9, 15), CFG, ultimo="")


def test_no_envia_antes_ni_despues_de_la_ventana():
    assert not a.debe_enviar(et(2026, 12, 22, 9, 10), CFG, ultimo="")
    assert not a.debe_enviar(et(2026, 12, 22, 9, 30), CFG, ultimo="")


def test_no_envia_fin_de_semana_ni_feriado():
    assert not a.debe_enviar(et(2026, 12, 19, 9, 15), CFG, ultimo="")   # sábado
    assert not a.debe_enviar(et(2026, 12, 25, 9, 15), CFG, ultimo="")   # Navidad


def test_no_repite_el_mismo_dia():
    assert not a.debe_enviar(et(2026, 12, 22, 9, 20), CFG, ultimo="2026-12-22")


def test_mensaje_martes_tiene_aviso_especial():
    m = a.mensaje(date(2026, 12, 22), CFG)
    assert "martes 22-dic" in m
    assert "10:30" in m
    assert "2 pérdidas seguidas" in m and "$450" in m


def test_mensaje_lunes_sin_aviso_de_martes():
    m = a.mensaje(date(2026, 12, 21), CFG)
    assert "lunes 21-dic" in m
    assert "HOY ES MARTES" not in m


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok", n)
