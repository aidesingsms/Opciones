import gzip, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import grabador as G

LIBRO = {"bids": [{"px": {"value": "0.65"}, "qty": "0.01"}, {"px": {"value": "0.60"}, "qty": "1"},
                  {"px": {"value": "0.55"}, "qty": "500"}],
         "offers": [{"px": {"value": "0.70"}, "qty": "300"}]}
V = {"slug": "cpc-btc-updown-15m-x", "p_up": 0.8, "lock": {"lado": "UP"}, "fin": 1_000_000}
NARR = {"px": 100.0, "objetivo": 99.0}


def test_limpiar_quita_polvo():
    assert G.limpiar(LIBRO["bids"]) == [(0.60, 1.0), (0.55, 500.0)]


def test_precio_para():
    n = G.limpiar(LIBRO["bids"])
    assert G.precio_para(n, 2) == 0.55
    assert G.precio_para(n, 600) is None


def test_lado_vacio():
    f = G.fila_libro("t", "15m", V, NARR, {"bids": LIBRO["bids"], "offers": []}, 990)
    assert f["ask2"] == "" and f["o1_px"] == "" and f["deseq"] == 1.0


def test_polvo_flag():
    f = G.fila_libro("t", "15m", V, NARR, LIBRO, 990)
    assert f["polvo_bid"] == 1 and f["polvo_ask"] == 0


def test_narrador_vacio():
    f = G.fila_libro("t", "15m", {"slug": "s", "fin": 1_000_000}, {}, LIBRO, 990)
    assert f["p_up"] == "" and f["lock"] == "" and f["b1_px"] == 0.60


def test_seg_restantes():
    assert G.fila_libro("t", "15m", V, NARR, LIBRO, 990)["seg_restantes"] == 10


def test_columnas_completas():
    f = G.fila_libro("t", "15m", V, NARR, LIBRO, 990)
    assert list(f) == G.COLUMNAS and f["tipo"] == "libro" and f["lock"] == "UP"
    assert list(G.fila_liquidacion("t", "15m", "s", 1.0)) == G.COLUMNAS


def test_escribir_dos_bloques(tmp_path):
    f = G.fila_liquidacion("t", "15m", "s", 1.0)
    G.escribir([f], "2026-12-15", str(tmp_path)); G.escribir([f], "2026-12-15", str(tmp_path))
    L = gzip.open(tmp_path / "2026-12-15.csv.gz", "rt").read().splitlines()
    assert len(L) == 3 and L[0].startswith("tipo,")


def test_escribir_cambio_dia(tmp_path):
    f = G.fila_liquidacion("t", "15m", "s", 1.0)
    G.escribir([f], "2026-12-15", str(tmp_path)); G.escribir([f], "2026-12-16", str(tmp_path))
    assert sorted(os.listdir(tmp_path)) == ["2026-12-15.csv.gz", "2026-12-16.csv.gz"]


def test_espera():
    assert G.espera_siguiente(3, False, 0) == (6, 0)
    assert G.espera_siguiente(48, False, 0) == (60, 0)
    assert G.espera_siguiente(12, True, 4) == (3, 0)
    assert G.espera_siguiente(12, True, 1) == (12, 2)
