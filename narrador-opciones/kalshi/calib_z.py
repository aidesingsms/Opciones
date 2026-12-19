"""¿Cuántas entradas habría habido desde las 13:30 ET del 18-dic con una calibración menos exigente? (solo lectura)
Para cada revisión de Polymarket con 'ventaja negativa' se recalcula la cota de Wilson con otro z a partir del acierto
y el n que anota el bot, y se mira si la ventaja habría salido ≥ 0. Resultado de la ventana: el de la sombra."""
import csv, math, re
from collections import defaultdict

def wilson(p, n, z):
    if z == 0: return p
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return c - m

res = {r["slug"]: r["resultado"] for r in csv.DictReader(open("/opt/polymarket/datos/sombra.csv")) if r.get("slug")}
V = defaultdict(list)
for r in csv.DictReader(open("/opt/polymarket/datos/revisiones.csv")):
    if r["ts_et"] < "2026-12-18 13:30" or not r["motivo"].startswith("ventaja"):
        continue
    m = re.search(r"\(n=(\d+), precio ([0-9.]+)±[0-9.]+, acierto (\d+)%\) vs precio ([0-9.]+)", r["motivo"])
    if m:
        V[r["slug"]].append((int(m.group(1)), int(m.group(3)) / 100, float(m.group(4))))
print(f"Ventanas con al menos una revisión de 'ventaja negativa': {len(V)}")
for z in (1.28, 1.0, 0.8, 0.5, 0.0):
    entra = [s for s, L in V.items() if any(wilson(a, n, z) - px * 1.015 >= 0 for n, a, px in L)]
    g = sum(1 for s in entra if res.get(s) == "W"); p_ = sum(1 for s in entra if res.get(s) == "L")
    print(f"  z = {z:<4} → habría entrado en {len(entra):2d} ventanas · ganaron {g} · perdieron {p_}")
print("\nDetalle por ventana (acierto y precio que vio el bot):")
for s, L in V.items():
    n, a, px = max(L, key=lambda x: x[1] - x[2])
    print(f"  {s[-16:]} · acierto {a:.0%} (n={n}) vs precio {px:.2f} · necesita z ≤ "
          + next((f"{z}" for z in (1.28, 1.0, 0.8, 0.5, 0.0) if wilson(a, n, z) - px * 1.015 >= 0), "— (ni con el acierto bruto)")
          + f" · resultado {res.get(s, '?')}")
