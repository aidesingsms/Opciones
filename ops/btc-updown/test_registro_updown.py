"""Pruebas del registrador (sin red): python3 -m pytest ops/btc-updown -q"""
import csv
from datetime import datetime, timezone

import registro_updown as r


def test_resumir_libro_ordena_y_mide_profundidad():
    bids = [("0.30", "100"), ("0.37", "10"), ("0.35", "20"), ("0.34", "50")]
    asks = [("0.45", "5"), ("0.40", "10"), ("0.42", "30"), ("0.43", "7")]
    x = r.resumir_libro(bids, asks)
    assert (x["bid"], x["n_bid"]) == (0.37, 10)
    assert (x["ask"], x["n_ask"]) == (0.40, 10)
    assert x["usd_bid_2c"] == round(0.37 * 10 + 0.35 * 20, 2)  # 0.34 queda fuera
    assert x["usd_ask_2c"] == round(0.40 * 10 + 0.42 * 30, 2)  # 0.43 queda fuera


def test_resumir_libro_vacio_e_ignora_cantidad_cero():
    x = r.resumir_libro([("0.5", "0")], [])
    assert x["bid"] is None and x["ask"] is None and x["usd_ask_2c"] == 0.0


def test_libro_kalshi_convierte_no_en_venta_de_si():
    ob = {"orderbook_fp": {"yes_dollars": [["0.36", "100"], ["0.35", "50"]],
                           "no_dollars": [["0.55", "40"], ["0.60", "20"]]}}
    x = r.libro_kalshi(ob)
    assert x["bid"] == 0.36
    assert abs(x["ask"] - 0.40) < 1e-9 and x["n_ask"] == 20.0  # NO a 0.60 = vender SÍ a 0.40


def test_segundos_hasta():
    ahora = datetime(2026, 12, 18, 23, 10, tzinfo=timezone.utc)
    assert r.segundos_hasta("2026-12-18T23:15:00.000Z", ahora) == 300


def test_registrar_escribe_encabezado_una_vez(tmp_path):
    ruta = tmp_path / "x" / "libros.csv"
    r.registrar([{"ts_utc": "a", "plataforma": "kalshi", "otro": 1}], ruta)
    r.registrar([{"ts_utc": "b", "plataforma": "gemini"}], ruta)
    filas = list(csv.DictReader(ruta.open()))
    assert [f["ts_utc"] for f in filas] == ["a", "b"]
