"""26-dic: la regla por defecto de github.com/Jakeschincariol/day-trader-skill con nuestros datos (código propio, examen del Lab).
Rango 9:30–9:45; entra al primer cierre de vela de 5 min por encima (señal cerrada entre 9:50 y 15:30); stop en la mitad del rango;
objetivo 2R (su defecto) o 1R (su ejemplo); salida 15:55. La skill solo opera al alza; PUT es el espejo, para comparar."""
import os, random, sys
os.environ.setdefault("LAB_VELAS", "/opt/opciones/lab/datos/velas")
os.environ.setdefault("NARRADOR_DB", "/opt/opciones/narrador-opciones/datos/narrador_opciones.db")
sys.path.insert(0, "/opt/opciones/lab")
import banco as B

def senal(M, up):
    r = [M.get(m) for m in (570, 575, 580)]
    if not all(r): return None
    hi, lo = max(b[1] for b in r), min(b[2] for b in r)
    for m in range(585, 930, 5):
        b = M.get(m)
        if b and (b[3] > hi if up else b[3] < lo): return m + 5, b[3], (hi + lo) / 2
    return None

D = {tk: B.dias(tk, 5) for tk in B.TKS}
for nombre, lados in (("CALL (la skill)", (True,)), ("PUT (espejo)", (False,)), ("CALL y PUT", (True, False))):
    for k in (1, 2):
        ops = []
        for tk in B.TKS:
            for dia, M in D[tk].items():
                for up in lados:
                    s = senal(M, up)
                    if not s: continue
                    m0, ent, stop = s
                    r = B.simular(M, m0, 5, up, ent, stop, k, 955)
                    if r is None: continue
                    otro = random.Random(B.semilla(tk, dia, up)).random() < .5
                    ra = B.simular(M, m0, 5, up != otro, ent, 2 * ent - stop if otro else stop, k, 955)
                    ops.append({"tk": tk, "dia": str(dia), "r": r - B.COSTO_R, "azar": ra - B.COSTO_R if ra is not None else None})
        x = B.examen(nombre, {}, ops); d = sorted(o["dia"] for o in ops)
        print(f"{nombre:<16} objetivo {k}R · {x['veredicto']} · n={x['n']} · {x['dias']} días ({d[0]} a {d[-1]}) · gana {x['gana']:.0%} · R sin costo {x['r_medio']+B.COSTO_R:+.3f} · con costo {x['r_medio']:+.3f} · mitades {x['mitad1']:+.3f}/{x['mitad2']:+.3f} · nuevos {x['nuevos']:+.3f} · sin 3 mejores {x['sin_mejores']:+.3f} · azar {x['azar']:+.3f}")
