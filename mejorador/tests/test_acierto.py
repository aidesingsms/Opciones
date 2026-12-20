from acierto import acierta, cambio_pct, en_horario, tickers_de


def test_call_acierta_si_sube_umbral():
    assert acierta("CALL", 0.20, 0.15)
    assert not acierta("CALL", 0.10, 0.15)


def test_put_acierta_si_baja_umbral():
    assert acierta("PUT", -0.16, 0.15)
    assert not acierta("PUT", 0.30, 0.15)


def test_neutral_acierta_si_no_se_mueve():
    assert acierta("NEUTRAL", 0.14, 0.15)
    assert not acierta("NEUTRAL", -0.30, 0.15)


def test_cambio_pct_a_60_min():
    velas = [(1000, 100, 100, 100, 100.0, 1), (1000 + 3600, 0, 0, 0, 100.5, 1)]
    assert round(cambio_pct(velas, 1000, 60), 6) == 0.5


def test_cambio_pct_sin_vela_posterior():
    velas = [(1000, 100, 100, 100, 100.0, 1)]
    assert cambio_pct(velas, 1000, 60) is None


def test_cambio_pct_sin_vela_base():
    velas = [(5000, 100, 100, 100, 100.0, 1), (9000, 0, 0, 0, 101.0, 1)]
    assert cambio_pct(velas, 1000, 60) is None


def test_en_horario():
    assert not en_horario("2026-12-18T15:30:00-05:00")
    assert not en_horario("2026-12-19T10:00:00-05:00")  # sábado
    assert not en_horario("2026-12-18T09:00:00-05:00")
    assert en_horario("2026-12-18T10:00:00-05:00")
    assert not en_horario("basura")


def test_tickers_de():
    assert tickers_de("no-json") == ["SPY"]
    assert tickers_de(None) == ["SPY"]
    assert tickers_de("[]") == ["SPY"]
    assert tickers_de('["TSLA","XYZ"]') == ["TSLA", "XYZ"]
