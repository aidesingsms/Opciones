"""Analisis POSTERIOR (ya vistos los resultados): la misma cartera con costos menores. No sirve como prueba, solo dice donde buscar."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cartera_tendencia import CLASES, correr, datos, fila, senal
sin_fx = {k: v for k, v in CLASES.items() if k != "divisas"}
for nom, cl in (("TODO", CLASES), ("sin divisas", sin_fx)):
    P, rf = datos(sys.argv[1], cl)
    for pz in ((20, 60, 120), (250,)):
        for et, m in (("tomando precio (15-18 pb)", 1), ("limite, ~5 pb", .33), ("ETF en broker, ~3 pb", .2)):
            fila(f"{nom} {pz} {et}", correr(P, rf, senal(P, pz), cl, mult_costo=m)[0].sum(axis=1))
