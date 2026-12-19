import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sombra as S

AHORA = 1766163000.0   # 2025-12-19 16:50:00 UTC aprox (epoch fijo)


def _t(seg_antes):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(AHORA - seg_antes, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.123456789Z")


def test_ticker_reciente_es_fresco():
    assert S.ticker_fresco({"price": "1", "time": _t(3)}, AHORA)


def test_ticker_congelado_no_es_fresco():
    # caso real 19-dic: última operación de Coinbase 46 min antes
    assert not S.ticker_fresco({"price": "47159.99", "time": _t(2760)}, AHORA)


def test_limite_justo():
    assert S.ticker_fresco({"time": _t(S.CB_TRADE_MAX_S - 1)}, AHORA)
    assert not S.ticker_fresco({"time": _t(S.CB_TRADE_MAX_S + 1)}, AHORA)


def test_sin_hora_se_acepta():
    assert S.ticker_fresco({"price": "1"}, AHORA)
    assert S.ticker_fresco({"price": "1", "time": "basura"}, AHORA)
