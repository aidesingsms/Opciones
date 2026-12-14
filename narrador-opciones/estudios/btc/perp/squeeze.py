"""Estrategia 2: ruptura tras compresión de volatilidad (definida antes de probar, sin ajustar):
ancho de Bollinger (20, 2) en el 20 % más bajo de las últimas 120 velas de 4 h en alguna de las 6 velas previas, y cierre
fuera de la banda; a favor del filtro macro EMA 200 D. Salidas y costos iguales a la confluencia auditada.
Uso: python squeeze.py velas_1h.csv ETIQUETA"""
import random
import sys
import numpy as np
import confluencia_v2 as V

def agregar(df):
    bw = (df["bb_upper"] - df["bb_lower"]) / df["sma20"]
    df["sq"] = (bw <= bw.rolling(120).quantile(0.2)).shift(1).rolling(6).max().fillna(0) > 0
    return df

def senal_sq(row, p):
    if not row["sq"]:
        return None
    s = "LONG" if row["close"] > row["bb_upper"] else "SHORT" if row["close"] < row["bb_lower"] else None
    if s and p["macro"] and (s == "LONG") != bool(row["macro_bull"]):
        return None
    return s

h1 = V.cargar_1h(sys.argv[1]); et = sys.argv[2]
res = []
for off in range(4):
    df = agregar(V.preparar(h1, off))
    m = V.metricas(*V.correr(df, h1, senal_fn=senal_sq)); res.append(m)
    print(V.linea(f"{et} squeeze, desfase {off} h", m))
df = agregar(V.preparar(h1, 0))
az = sorted(V.metricas(*V.correr(df, h1, senal_fn=senal_sq, azar=random.Random(s)))["total"] for s in range(20))
print(f"{et} squeeze media anual {np.mean([r['anual'] for r in res]):+.1f}% · azar mediana {az[10]:+.1f}% · azar ≥ base en {sum(x >= res[0]['total'] for x in az) * 5}%")
print(V.linea(f"{et} squeeze sin filtro macro", V.metricas(*V.correr(df, h1, senal_fn=senal_sq, macro=False))))
