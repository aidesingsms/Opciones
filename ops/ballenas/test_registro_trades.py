"""Pruebas de registro-trades v1: python3 -m pytest -q ops/ballenas (o python3 test_registro_trades.py)."""
import gzip
import tempfile
from pathlib import Path

import registro_trades as rt


def t(tn, q="0.1", s="buy", d=None):
    return {"d": d or str(tn), "t": tn // 1_000_000, "tn": tn, "q": q, "p": "47000.5", "s": s, "i": "BTC_USD"}


def test_nuevos_filtra_vistos_y_ordena():
    estado = {"ult_id": 200}
    lote = [t(300), t(200), t(250), t(100)]
    nuevos, hueco = rt.nuevos(lote, estado)
    assert [x["tn"] for x in nuevos] == [250, 300]
    assert hueco is False
    assert estado == {"ult_id": 300}


def test_tn_inestable_no_duplica():
    # un nodo devuelve tn redondeado y otro completo: manda el id, no el tn
    estado = {"ult_id": 0}
    rt.nuevos([t(1000, d="500")], estado)
    nuevos, _ = rt.nuevos([t(1999, d="500"), t(1999, d="501")], estado)
    assert [x["d"] for x in nuevos] == ["501"]


def test_lote_viejo_de_otro_nodo_no_retrocede():
    estado = {"ult_id": 900}
    nuevos, hueco = rt.nuevos([t(800), t(850)], estado)
    assert nuevos == [] and hueco is False and estado["ult_id"] == 900


def test_hueco_si_el_lote_no_se_solapa():
    estado = {"ult_id": 100}
    _, hueco = rt.nuevos([t(500), t(400)], estado)
    assert hueco is True


def test_primer_lote_sin_estado_no_es_hueco():
    estado = {"ult_id": 0}
    nuevos, hueco = rt.nuevos([t(5), t(6)], estado)
    assert len(nuevos) == 2 and hueco is False


def test_guardar_escribe_csv_gz_por_dia_utc():
    with tempfile.TemporaryDirectory() as d:
        carpeta = Path(d)
        # 2026-12-19 00:00:00 UTC = 1797638400 s
        rt.guardar([t(1797638400_000_000_000, q="2.5", s="sell")], carpeta)
        rt.guardar([t(1797638401_000_000_000)], carpeta)
        f = carpeta / "trades-2026-12-19.csv.gz"
        filas = gzip.open(f, "rt").read().splitlines()
        assert filas[0] == "ts_ms,id,lado,precio,btc"
        assert filas[1].endswith(",sell,47000.5,2.5")
        assert len(filas) == 3   # una sola cabecera aunque se escriba dos veces


if __name__ == "__main__":
    for nombre, f in list(globals().items()):
        if nombre.startswith("test_"):
            f()
    print("OK")
