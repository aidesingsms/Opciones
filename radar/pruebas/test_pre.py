"""radar pre v1 — velas de premarket para el gráfico (solo mostrar; las reglas siguen con la sesión regular)."""
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
os.environ.setdefault("RADAR_DB", str(Path(tempfile.mkdtemp()) / "radar.db"))
os.environ.setdefault("RADAR_CONFIG", "/no/existe.toml")
import radar  # noqa: E402

ET = ZoneInfo("America/New_York")


def ts(h, m, dia=16):
    return int(datetime(2026, 12, dia, h, m, tzinfo=ET).timestamp())


class Pre(unittest.TestCase):
    def test_velas_3m_pre_alineadas(self):
        m1 = [(ts(9, 20) + i * 60, 100, 101, 99, 100 + i, 10) for i in range(9)]   # 9:20 a 9:28
        B = radar.velas_3m(m1, 240, 570)
        self.assertEqual([b["m"] for b in B], [558, 561, 564, 567])              # 9:18, 9:21, 9:24, 9:27 (alineadas a 9:30)
        self.assertEqual(B[1]["c"], 103)
        self.assertEqual(radar.velas_3m(m1), [])                                  # por defecto, solo sesión regular

    def test_en_pre(self):
        self.assertTrue(radar.en_pre(ts(4, 0)))
        self.assertTrue(radar.en_pre(ts(9, 29)))
        self.assertFalse(radar.en_pre(ts(9, 30)))
        self.assertFalse(radar.en_pre(ts(3, 59)))
        self.assertFalse(radar.en_pre(int(datetime(2026, 12, 19, 8, 0, tzinfo=ET).timestamp())))   # sábado

    def test_bandas_pre(self):
        rth = [{"t": i, "c": 100.0} for i in range(14)]
        pre = [{"t": 100, "c": 100.0, "dia": "2026-12-16"}, {"t": 101, "c": 103.0, "dia": "2026-12-16"}]
        out = radar.bandas_pre(rth, pre, 15, 2.0)
        self.assertTrue(all(b["pre"] for b in out))
        self.assertEqual(out[0]["bb"], [100.0, 100.0, 100.0])
        self.assertGreater(out[1]["bb"][1], out[1]["bb"][0])
        self.assertNotIn("bb", pre[0], "no muta la entrada")


if __name__ == "__main__":
    unittest.main()
