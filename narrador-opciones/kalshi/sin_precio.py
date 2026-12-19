import csv
from collections import Counter, defaultdict
B, T = Counter(), Counter()
por_ventana = defaultdict(Counter)
for r in csv.DictReader(open("/opt/polymarket/datos/revisiones.csv")):
    s = int(r["seg_restantes"]); b = "<60 s" if s < 60 else "60–180 s" if s < 180 else "180–300 s" if s < 300 else "≥300 s"
    T[b] += 1
    if "sin precio" in r["motivo"]:
        B[b] += 1; por_ventana[r["slug"][-5:]]["sin precio"] += 1
    por_ventana[r["slug"][-5:]]["total"] += 1
print("Polymarket (desde el reinicio, 23 contratos por operación): 'sin precio en el libro' según el tiempo que falta")
for b in ("≥300 s", "180–300 s", "60–180 s", "<60 s"):
    print(f"  {b:<10} {B[b]:4d} de {T[b]:4d} revisiones ({100 * B[b] / max(T[b], 1):.0f} %)")
print("\nÚltimo motivo 'sin precio en el libro' por día (bot.log):")
D = Counter()
for l in open("/opt/polymarket/datos/bot.log", errors="replace"):
    if "SIN OPERAR BTC 15m" in l and "sin precio en el libro" in l.split("última:")[-1]:
        D[l[:10]] += 1
for d in sorted(D)[-6:]:
    print(f"  {d}: {D[d]}")
