"""Lado barato (longshot) en ventanas BTC de Polymarket: ¿gana más seguido que su precio?
Corre en narrador: ssh narrador python3 - < longshot.py   (solo lectura)"""
import csv, gzip, glob, collections
D = "/opt/polymarket/datos"
UMBRALES = [0.03, 0.05, 0.10, 0.15, 0.20]
SEG_MIN = [0, 60, 120, 300]

def num(x):
    try: return float(x)
    except (TypeError, ValueError): return None

# liquidación: sombra.csv + grabador ml
liq = {}
for r in csv.DictReader(open(f"{D}/sombra.csv")):
    if r["settlement_pm"] in ("0.0", "1.0"):
        liq[r["slug"]] = float(r["settlement_pm"])
for f in glob.glob(f"{D}/ml/*.csv.gz"):
    for r in csv.DictReader(gzip.open(f, "rt")):
        if r["tipo"] != "libro" and r.get("settlement") not in ("", None):
            liq[r["slug"]] = float(r["settlement"])

def evaluar(filas, nombre):
    """filas: dict slug -> lista (seg_restantes, ventana, ask_up, ask_down) en orden de tiempo"""
    print(f"\n=== {nombre} ===")
    for v in ("5m", "15m"):
        print(f"-- {v} --  (umbral = precio máx. del lado barato; seg = mínimo de segundos restantes)")
        print(f"{'umbral':>6} {'seg':>4} {'n':>5} {'gana':>5} {'acierto':>8} {'precio':>7} {'EV/contrato':>11} {'PnL x $1':>9}")
        for u in UMBRALES:
            for sm in SEG_MIN:
                n = g = 0; costo = 0.0
                for slug, fs in filas.items():
                    if slug not in liq or fs[0][1] != v: continue
                    for seg, _, au, ad in fs:
                        if seg < sm: continue
                        lado = None
                        if au is not None and 0 < au <= u: lado, px = 1.0, au
                        elif ad is not None and 0 < ad <= u: lado, px = 0.0, ad
                        if lado is None: continue
                        n += 1; costo += px; g += liq[slug] == lado
                        break
                if n:
                    pm = costo / n; ac = g / n
                    print(f"{u:>6.2f} {sm:>4} {n:>5} {g:>5} {ac:>7.1%} {pm:>7.3f} {ac-pm:>+11.3f} {(g - costo)/pm:>+9.2f}")

# A) pm_precios 12-15 dic (bid/ask YES de la API, puede incluir polvo)
A = collections.defaultdict(list)
for r in csv.DictReader(open(f"{D}/pm_precios.csv")):
    seg = num(r["seg"]); b = num(r["bid"]); a = num(r["ask"])
    if seg is None: continue
    dur = 300 if r["ventana"] == "5m" else 900   # en pm_precios seg = segundos transcurridos
    A[r["slug"]].append((dur - seg, r["ventana"], a, (1 - b) if b else None))
evaluar(A, "A) pm_precios 12-15 dic (mejor precio, puede ser polvo)")

# B) grabador 15 dic: precio real para 2 contratos (ask2 = UP; DOWN = 1 - bid2)
B = collections.defaultdict(list)
for f in sorted(glob.glob(f"{D}/ml/*.csv.gz")):
    for r in csv.DictReader(gzip.open(f, "rt")):
        if r["tipo"] != "libro": continue
        seg = num(r["seg_restantes"]); a2 = num(r["ask2"]); b2 = num(r["bid2"])
        if seg is None: continue
        B[r["slug"]].append((seg, r["ventana"], a2, (1 - b2) if b2 else None))
evaluar(B, "B) grabador 15 dic (precio real para 2 contratos, sin polvo)")
print("\nventanas con liquidación:", len(liq))
