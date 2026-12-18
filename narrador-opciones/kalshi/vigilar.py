"""Casos a vigilar del bot de Kalshi (pedido de Orlando, 17-dic). Solo lectura.
Uso: ssh narrador python3 - < /root/analisis_kalshi/vigilar.py
Marca cada operación real llenada que cumpla alguna de estas situaciones y dice cómo terminó:
  A) llenada por debajo de precio_min (0.85): el mercado se daba la vuelta al entrar (17-dic 15:57 a 0.78 y 19:58 a 0.82, las dos perdieron)
  B) stop dentro del último minuto (17-dic 15:14: vendió a 0.999 una ganadora por un tirón del precio; Kalshi liquida con promedio de 60 s)
  C) stop que vendió una ventana que al final ganaba (stop cortó ganadora)
  D) entrada con menos de 2 min para el cierre (señal tardía, precio zigzagueando cerca del objetivo)
  E) zigzag en modo sombra (desde el 17-dic): entradas que la regla "cruzó el objetivo en los últimos 3 min" habría filtrado
"""
import csv, json
from datetime import datetime, timedelta

K = "/opt/polymarket/kalshi"
PRECIO_MIN, ULTIMO_MIN_S, TARDE_MIN = 0.85, 60, 2.0
S = json.load(open(f"{K}/datos/kalshi_stop.json"))
F = [r for r in csv.DictReader(open(f"{K}/datos/kalshi_operaciones.csv"))
     if r["modo"] == "real" and float(r["llenado"] or 0) > 0 and r["pnl"] != ""]


def fin_ventana(r):
    t = datetime.strptime(r["ts_et"], "%Y-%m-%d %H:%M:%S")
    hhmm = r["ticker"].split("-")[1][-4:]
    fin = t.replace(hour=int(hhmm[:2]), minute=int(hhmm[2:]), second=0)
    return fin + timedelta(days=1) if fin < t else fin


casos = {"A": [], "B": [], "C": [], "D": [], "E": []}
for r in F:
    fin = fin_ventana(r)
    gano_lado = (float(r["settlement"]) == 1.0) == (r["lado"] == "UP")
    st = S.get(r["ticker"], {})
    vendio = bool(r.get("venta_q")) and not str(st.get("motivo", "")).startswith("cobro")
    linea = f'{r["ts_et"][5:16]} {r["lado"]:<4} a {r["precio_prom"]} · {"ganaba" if gano_lado else "PERDÍA"} el lado · PnL {float(r["pnl"]):+.2f}'
    if float(r["precio_prom"]) < PRECIO_MIN:
        casos["A"].append(linea)
    if vendio and st.get("motivo_ts"):
        t_stop = datetime.strptime(r["ts_et"][:10] + " " + st["motivo_ts"], "%Y-%m-%d %H:%M:%S")
        if t_stop < datetime.strptime(r["ts_et"], "%Y-%m-%d %H:%M:%S"):
            t_stop += timedelta(days=1)
        if (fin - t_stop).total_seconds() < ULTIMO_MIN_S:
            casos["B"].append(f'{linea} · stop a {st.get("motivo_px")} faltando {(fin - t_stop).total_seconds():.0f} s')
    if vendio and gano_lado:
        casos["C"].append(f'{linea} · {st.get("motivo", "")}')
    if (fin - datetime.strptime(r["ts_et"], "%Y-%m-%d %H:%M:%S")).total_seconds() / 60 < TARDE_MIN:
        casos["D"].append(linea)
    if "zigzag sombra" in (r.get("nota") or ""):
        casos["E"].append(linea)

titulos = {"A": f"Llenadas por debajo de {PRECIO_MIN}", "B": "Stops en el último minuto",
           "C": "Stops que vendieron una ganadora", "D": f"Entradas con menos de {TARDE_MIN:g} min al cierre",
           "E": "Zigzag (sombra): las habría filtrado"}
print(f"Operaciones reales revisadas: {len(F)} (del {F[0]['ts_et'][:16]} al {F[-1]['ts_et'][:16]})")
for k, L in casos.items():
    extra = ""
    if k == "E" and L:
        pn = [float(x.split("PnL ")[-1].split()[0]) for x in L]
        extra = f" · resultado de esas entradas {sum(pn):+.2f} (si es negativo, el filtro habría ahorrado eso)"
    print(f"\n{k}) {titulos[k]}: {len(L)}{extra}")
    for x in L:
        print("   ", x)
