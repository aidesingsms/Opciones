"""20-dic: la estrategia "confluencia" 4 h (versión auditada) con las comisiones reales de Kalshi perps nivel 0:
maker 0.02 % (entrada y TP1 con orden límite), taker 0.12 % (stop y salida por tiempo) + deslizamiento 0.03 %,
funding 0.01 %/8 h. Datos de 1 h de Coinbase hasta hoy. También: todo taker (si la orden límite no se llena),
dirección al azar con las mismas salidas, por año, y los últimos 6 días que la auditoría del 14-dic no vio."""
import random, sys
import pandas as pd
import confluencia_v2 as V
KALSHI = dict(maker=0.0002, taker=0.0012, slip=0.0003, funding_8h=0.0001)
for nombre, ruta in (("BTC", "velas_1h_26dic.csv"), ("ETH", "velas_1h_eth_26dic.csv")):
    h1 = V.cargar_1h(ruta)
    df = V.preparar(h1, 0)
    print(f"\n== {nombre} · {h1.index[0]:%Y-%m-%d} a {h1.index[-1]:%Y-%m-%d %H:%M} UTC")
    print(V.linea("costos del estudio (taker 0.05 %)", V.metricas(*V.correr(df, h1))))
    t, c = V.correr(df, h1, **KALSHI); m = V.metricas(t, c)
    print(V.linea("costos Kalshi (maker 0.02 / taker 0.12)", m))
    print(V.linea("Kalshi todo taker (peor caso)", V.metricas(*V.correr(df, h1, **{**KALSHI, "maker": 0.0012}))))
    for off in (1, 2, 3):
        print(V.linea(f"Kalshi, vela de 4 h desfasada {off} h", V.metricas(*V.correr(V.preparar(h1, off), h1, **KALSHI))))
    az = sorted(V.metricas(*V.correr(df, h1, azar=random.Random(s), **KALSHI))["total"] for s in range(30))
    print(f"  dirección al azar (30 sorteos, mismas salidas): mediana {az[15]:+.1f}% · la estrategia le gana al {sum(a < m['total'] for a in az)/30:.0%}")
    eq = pd.Series([v for _, v in c], index=[t_ for t_, _ in c])
    anual = eq.resample("YE").last().pct_change().dropna() * 100
    print("  por año: " + " · ".join(f"{i.year} {v:+.1f}%" for i, v in anual.items()))
    T = pd.DataFrame(t)
    if len(T):
        ult = T.tail(5)[[k for k in ("side", "entry_time", "exit_time", "entry", "exit", "pnl", "motivo", "r") if k in T.columns]]
        print("  últimas operaciones:\n" + ult.to_string(index=False))
