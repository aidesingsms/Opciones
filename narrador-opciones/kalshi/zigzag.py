"""Detector de zigzag dentro de la ventana (pedido de Orlando 17-dic): ¿pierden más las señales que llegan cuando BTC
viene cruzando el objetivo de un lado a otro? Solo lectura, sin llamadas a Kalshi.
Uso: ssh narrador python3 - < zigzag.py   (requiere /tmp/regimen_datos.json, que deja regimen.py)
Medidas en el momento de la señal, con el precio de BTC del Narrador (pm_precios.csv, cada pocos segundos):
  · cruces del objetivo en los 3 min y en los 6 min previos, y desde que abrió la ventana
  · segundos desde el último cruce
  · distancia al objetivo a favor del lado, en USD
Dos grupos: A) señales del Narrador con precio de Kalshi 0.85–0.93 (simuladas, sin stop) y B) operaciones reales del bot."""
import bisect, csv, json, statistics as st
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
T, PX = [], []
for r in csv.DictReader(open("/opt/polymarket/datos/pm_precios.csv")):
    if r["px"]:
        T.append(datetime.strptime(r["ts_utc"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()); PX.append(float(r["px"]))
o = sorted(range(len(T)), key=T.__getitem__); T = [T[i] for i in o]; PX = [PX[i] for i in o]


def medidas(t, obj, up, ini):
    """cruces del objetivo antes de t, segundos desde el último cruce y distancia a favor (USD)."""
    i0, i1 = bisect.bisect_left(T, ini), bisect.bisect_right(T, t)
    seq = [(T[i], PX[i] > obj) for i in range(i0, i1)]
    if len(seq) < 3:
        return None
    cruces = [seq[k][0] for k in range(1, len(seq)) if seq[k][1] != seq[k - 1][1]]
    px = PX[i1 - 1]
    return {"c3": sum(1 for c in cruces if c >= t - 180), "c6": sum(1 for c in cruces if c >= t - 360), "cv": len(cruces),
            "ult": (t - cruces[-1]) if cruces else (t - ini), "dist": (px - obj) if up else (obj - px)}


def pnl_sim(x):
    return (1 if x["gano"] else 0) - x["pk"] - 0.07 * x["pk"] * (1 - x["pk"])


def ver(xs, nom, f_pnl):
    if not xs:
        print(f"  {nom:<40} n=  0"); return
    print(f"  {nom:<40} n={len(xs):3d}  acierto {100 * sum(x['gano'] for x in xs) / len(xs):5.1f}%  PnL {sum(map(f_pnl, xs)):+7.2f}  por op {st.mean(map(f_pnl, xs)):+.3f}")


def reporte(X, titulo, f_pnl):
    print(f"\n===== {titulo} =====")
    ver(X, "todas", f_pnl)
    for k, cortes, nom in (("c3", (0, 1, 2), "cruces en los 3 min previos"), ("c6", (0, 1, 3), "cruces en los 6 min previos"),
                           ("cv", (0, 2, 5), "cruces desde que abrió la ventana")):
        print(f" {nom}:")
        a, b, c = cortes
        ver([x for x in X if x["m"][k] <= a], f"   {a}", f_pnl)
        ver([x for x in X if a < x["m"][k] <= b], f"   {a + 1}–{b}", f_pnl)
        ver([x for x in X if x["m"][k] > b], f"   más de {b}", f_pnl)
    print(" segundos desde el último cruce:")
    for lo, hi in ((0, 60), (60, 180), (180, 1e9)):
        ver([x for x in X if lo <= x["m"]["ult"] < hi], f"   {lo:.0f}–{'∞' if hi > 1e8 else int(hi)} s", f_pnl)
    print(" distancia al objetivo a favor (USD):")
    for lo, hi in ((-1e9, 20), (20, 50), (50, 1e9)):
        ver([x for x in X if lo <= x["m"]["dist"] < hi], f"   {'<' + str(hi) if lo < -1e8 else str(lo) + '–' + ('∞' if hi > 1e8 else str(hi))} USD", f_pnl)


# A) señales simuladas (las mismas 124 de regimen.py), objetivo oficial de la sombra
R = json.load(open("/tmp/regimen_datos.json"))
obj_por_ini = {}
for r in csv.DictReader(open("/opt/polymarket/datos/sombra.csv")):
    if r["ventana"] == "15m" and r["llamada"] in ("UP", "DOWN"):
        ini = datetime.strptime(r["inicio_utc"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        obj_por_ini[ini.astimezone(ET).isoformat()] = float(r["objetivo_oficial"] or r["objetivo"])
A = []
for x in R:
    obj = obj_por_ini.get(x["ini"])
    if obj is None:
        continue
    ini = datetime.fromisoformat(x["ini"]).timestamp()
    m = medidas(ini + 900 - x["quedan"] * 60, obj, x["lado"] == "UP", ini)
    if m:
        A.append({**x, "m": m})
reporte(A, f"A) Señales del Narrador con Kalshi 0.85–0.93, sin stop ({len(A)})", lambda x: 2 * pnl_sim(x))

# B) operaciones reales del bot de Kalshi (PnL escalado a 20 USD)
Bx = []
for r in csv.DictReader(open("/opt/polymarket/kalshi/datos/kalshi_operaciones.csv")):
    if r["modo"] != "real" or float(r["llenado"] or 0) <= 0 or r["pnl"] == "":
        continue
    t = datetime.strptime(r["ts_et"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET)
    hhmm = r["ticker"].split("-")[1][-4:]
    fin = t.replace(hour=int(hhmm[:2]), minute=int(hhmm[2:]), second=0)
    fin = fin + timedelta(days=1) if fin < t else fin
    m = medidas(t.timestamp(), float(r["objetivo_kalshi"]), r["lado"] == "UP", fin.timestamp() - 900)
    if m:
        Bx.append({"gano": (float(r["settlement"]) == 1.0) == (r["lado"] == "UP"), "pnl": float(r["pnl"]) * 20 / float(r["costo"]),
                   "m": m, "ts": r["ts_et"], "dia": r["ts_et"][:10]})
reporte(Bx, f"B) Operaciones reales de Kalshi, PnL real ×20 USD ({len(Bx)})", lambda x: x["pnl"])

print("\nPérdidas reales y sus medidas:")
for x in Bx:
    if not x["gano"]:
        m = x["m"]
        print(f"  {x['ts'][5:16]} · cruces 3 min {m['c3']} · 6 min {m['c6']} · ventana {m['cv']} · último cruce hace {m['ult']:.0f} s · a favor {m['dist']:+.0f} USD")

print("\nEstabilidad (señales A) — regla candidata 'no entrar si cruzó el objetivo en los 3 min previos', por mitades:")
dias = sorted({datetime.fromisoformat(x["ini"]).strftime("%m-%d") for x in A})
for nom, D in (("primeros días", dias[:len(dias) // 2]), ("últimos días", dias[len(dias) // 2:])):
    X = [x for x in A if datetime.fromisoformat(x["ini"]).strftime("%m-%d") in D]
    ver([x for x in X if x["m"]["c3"] == 0], f"{nom} {D[0]}…{D[-1]} sin cruce", lambda x: 2 * pnl_sim(x))
    ver([x for x in X if x["m"]["c3"] > 0], f"{nom} {D[0]}…{D[-1]} con cruce", lambda x: 2 * pnl_sim(x))
