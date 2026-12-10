"""Test: gatillos reales del motor (registro, solo lectura) con y sin confirmación de apertura de Bollinger (20, 2) en 3 min.
Para cada gatillo cerrado se miran las bandas en la vela de 3 min de la activación (y de la ruptura, en los retesteos)
y se compara el resultado oficial del motor (r_final) entre los que tenían las bandas abriéndose y los que no.
Velas: 1 min de Tradier en /tmp/tvtest/bt/<TK>.json (19 días). Uso: python3 bt_gatillos_bollinger.py"""
import json, math, sqlite3, statistics as st, datetime as D
from collections import defaultdict
from zoneinfo import ZoneInfo
ET = ZoneInfo("America/New_York")
BT = "/tmp/tvtest/bt/"
REG = "file:/opt/opciones/registro/datos/registro.db?mode=ro"

def b3_de(tk):
    """Velas de 3 min (alineadas a 9:30) por día, con índice global para tener historia entre días."""
    try:
        rows = json.load(open(BT + tk + ".json"))
    except OSError:
        return None
    out = {}
    for t, o, h, l, c, v in rows:
        d = D.datetime.fromtimestamp(t, ET); m = d.hour * 60 + d.minute
        if not 570 <= m < 960: continue
        k = (d.date(), 570 + (m - 570) // 3 * 3)
        if k in out: a = out[k]; out[k] = [a[0], max(a[1], h), min(a[2], l), c, a[4] + v]
        else: out[k] = [o, h, l, c, v]
    keys = sorted(out); serie = [(k, *out[k]) for k in keys]
    idx = {k: i for i, k in enumerate(keys)}
    cl = [x[4] for x in serie]; up, lo, w = [], [], []
    for i in range(len(serie)):
        win = cl[max(0, i - 19): i + 1]; mu = sum(win) / len(win); sd = math.sqrt(sum((x - mu) ** 2 for x in win) / len(win))
        up.append(mu + 2 * sd); lo.append(mu - 2 * sd); w.append(4 * sd / mu if mu else 0)
    return {"serie": serie, "idx": idx, "up": up, "lo": lo, "w": w}

def rasgos(B, i, call):
    if i is None or i < 22: return None
    up, lo, w, c = B["up"], B["lo"], B["w"], B["serie"][i][4]
    hist = w[max(0, i - 100): i]
    return {
        "diverge": up[i] > up[i - 1] and lo[i] < lo[i - 1],                     # las dos bandas se separan en esa vela
        "diverge2": any(up[j] > up[j - 1] and lo[j] < lo[j - 1] for j in (i - 1, i)),
        "abre10": w[i] >= 1.10 * w[i - 1],                                       # ancho +10% vs la vela anterior
        "abre3v": w[i] >= 1.25 * w[i - 3],                                       # ancho +25% vs 3 velas antes
        "fuera": (c > up[i]) if call else (c < lo[i]),                           # cierra fuera de la banda a favor
        "squeeze": min(w[i - 5: i + 1]) <= sorted(hist)[int(len(hist) * 0.2)] if len(hist) >= 40 else False,
    }

def idx_de(B, iso):
    if not iso: return None
    t = D.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ET); m = t.hour * 60 + t.minute
    return B["idx"].get((t.date(), 570 + (m - 570) // 3 * 3))

c = sqlite3.connect(REG, uri=True)
filas = c.execute("SELECT ticker, direccion, modo, r_final, mfe_r, resultado, snapshot, ts FROM gatillos WHERE r_final IS NOT NULL AND ticker != 'BTC'").fetchall()
cache, ev, sin_velas = {}, [], 0
for tk, lado, modo, r, mfe, res, snap, ts in filas:
    if tk not in cache: cache[tk] = b3_de(tk)
    B = cache[tk]
    try: s = json.loads(snap or "{}")
    except ValueError: s = {}
    if B is None: sin_velas += 1; continue
    call = lado == "CALL"
    fa = rasgos(B, idx_de(B, s.get("at")), call)
    if fa is None: sin_velas += 1; continue
    fb = rasgos(B, idx_de(B, s.get("brk")), call) if modo == "RETESTEO" else fa
    ev.append({"tk": tk, "lado": lado, "modo": modo, "r": r, "mfe": mfe or 0, "res": res, "a": fa, "b": fb or fa, "dia": ts[:10]})

def linea(nom, L):
    if not L: return f"  {nom:<52} n=   0"
    n = len(L); g = sum(1 for e in L if e["r"] > 0); tot = sum(e["r"] for e in L); fal = sum(1 for e in L if e["res"] == "FALLIDA")
    return f"  {nom:<52} n={n:>4}  ganadas {g/n:4.0%}  R medio {tot/n:+.3f}  R total {tot:+7.1f}  fallidas {fal/n:4.0%}  MFE med {st.median(e['mfe'] for e in L):.2f}R"

print(f"Gatillos cerrados con velas: {len(ev)} (sin velas o sin historia: {sin_velas}) · días {len({e['dia'] for e in ev})}\n")
print("=== TODOS los gatillos del motor ===")
print(linea("Motor tal cual (sin filtro)", ev))
F = {"Bandas se separan en la vela de activación": lambda e: e["a"]["diverge"],
     "Bandas se separan en la activación o la anterior": lambda e: e["a"]["diverge2"],
     "Ancho +10% vs vela anterior (activación)": lambda e: e["a"]["abre10"],
     "Ancho +25% vs 3 velas antes (activación)": lambda e: e["a"]["abre3v"],
     "Cierra fuera de la banda a favor (activación)": lambda e: e["a"]["fuera"],
     "Venía de compresión (squeeze)": lambda e: e["a"]["squeeze"],
     "Bandas se separan en la RUPTURA (retesteos)": lambda e: e["b"]["diverge2"],
     "Ancho +25% en la RUPTURA (retesteos)": lambda e: e["b"]["abre3v"],
     "Separan en ruptura O en activación": lambda e: e["b"]["diverge2"] or e["a"]["diverge2"]}
for k, f in F.items():
    print(linea("CON  " + k, [e for e in ev if f(e)]))
    print(linea("SIN  " + k, [e for e in ev if not f(e)]))
for modo in ("RETESTEO", "RUPTURA"):
    L = [e for e in ev if e["modo"] == modo]; print(f"\n=== Solo {modo} ===")
    print(linea("Motor tal cual", L))
    for k in ("Bandas se separan en la activación o la anterior", "Ancho +25% vs 3 velas antes (activación)", "Separan en ruptura O en activación"):
        print(linea("CON  " + k, [e for e in L if F[k](e)])); print(linea("SIN  " + k, [e for e in L if not F[k](e)]))
for lado in ("CALL", "PUT"):
    L = [e for e in ev if e["lado"] == lado]; print(f"\n=== Solo {lado} ===")
    print(linea("Motor tal cual", L))
    k = "Separan en ruptura O en activación"; print(linea("CON  " + k, [e for e in L if F[k](e)])); print(linea("SIN  " + k, [e for e in L if not F[k](e)]))
# estabilidad: primera mitad vs segunda mitad de los días
dias = sorted({e["dia"] for e in ev}); mitad = dias[len(dias) // 2]
print("\n=== Estabilidad (¿se repite en las dos mitades del período?) ===")
for nom, L in (("1ª mitad", [e for e in ev if e["dia"] < mitad]), ("2ª mitad", [e for e in ev if e["dia"] >= mitad])):
    k = "Separan en ruptura O en activación"; print(f" {nom}:"); print(linea("todos", L)); print(linea("CON  " + k, [e for e in L if F[k](e)])); print(linea("SIN  " + k, [e for e in L if not F[k](e)]))
