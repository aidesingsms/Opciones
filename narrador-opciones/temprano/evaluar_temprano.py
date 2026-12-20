#!/usr/bin/env python3
"""temprano v1 (20-dic-2026) — evalúa EN SOMBRA la entrada temprana con lo que grabó grabador_temprano.py.
SOLO LEE y escribe un informe; no envía órdenes.

Variantes por plataforma (Polymarket y Kalshi, BTC 15m), una entrada máx. por contrato, 1 contrato, sin stop:
  REF          regla actual aprox.: desde 5:15, p del lado ≥ 0.80, luego compra si el precio está en 0.85–0.93
  A-modelo     3:00–5:14  · entrada_sombra con p calibrada del MODELO (Narrador / modelo de Kalshi)
  B-modelo     5:15–7:59  · ídem
  A-mercado    3:00–5:14  · solo el precio: lado favorito del mercado, p calibrada por precio
  B-mercado    5:15–7:59  · ídem
Calibración: solo días ET anteriores, por plataforma, variante, tramo y cubeta de 0.05; cota baja de Wilson (z 1.28),
mínimo 40 contratos. Precio ejecutable del lado para N contratos + comisión. Datos dudosos = «Sin entrada».
Uso: evaluar_temprano.py [carpeta]   → imprime el informe y lo guarda en <carpeta>/informe.txt y decisiones.csv
"""
import csv, collections, glob, gzip, math, os, statistics, sys
from datetime import datetime, timedelta, timezone

CARPETA = sys.argv[1] if len(sys.argv) > 1 else "/opt/polymarket/datos/temprano"
Z, NMIN, MARGEN, N = 1.28, 40, 0.0, 22
NARR_MAX_S, LIBRO_MAX_S, DIF_MAX = 10, 35, None   # temprano v2: el libro de PM se renueva cada ~30 s y solo coincide con el bbo ~30 %: se usa el peor de los dos
TRAMOS = {"A": (180, 315), "B": (315, 480), "C": (480, 870)}   # temprano v2: C = control 8:00–14:29
FIJA_P, STOP_P, STOP_ULT_S, VENTANA_S = 0.80, 0.40, 15, 900     # temprano v2: regla fija y stop por p del lado
REF_DESDE, REF_P, REF_MIN, REF_MAX, REF_HASTA = 315, 0.80, 0.85, 0.93, 870
VARIANTES = ["REF"] + [f"{t}-{v}" for v in ("fija", "modelo", "mercado") for t in TRAMOS]


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def costo(plat, px):
    """Costo por contrato con comisión: Polymarket 1.5 % (estimada en el bot); Kalshi 0.07·P·(1−P)."""
    return px * 1.015 if plat == "pm" else px + 0.07 * px * (1 - px)


def wilson(g, n, z=Z):
    if n == 0:
        return 0.0
    p = g / n
    d = 1 + z * z / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / d


def cubeta(x):
    return round(math.floor(x * 20 + 1e-9) / 20, 2)


def dia_et(inicio_ms):
    return (datetime.fromtimestamp(inicio_ms / 1000, timezone.utc) - timedelta(hours=5)).strftime("%Y-%m-%d")


def lectura(plat, r):
    """(motivo_sin_entrada | None, datos) de una fila. datos: p_up, precio ejecutable de UP y de DOWN para N."""
    p = f(r["p_up"])
    if f(r["narr_edad_s"]) is None or f(r["narr_edad_s"]) > NARR_MAX_S:
        return "Narrador viejo", None
    if f(r["objetivo"]) is None:
        return "sin referencia", None
    if p is None:
        return "sin p", None
    bid, ask = f(r["bid"]), f(r["ask"])
    if bid is None or ask is None:
        return "sin cotización", None
    if plat == "pm":
        lb, la, edad = f(r["libro_bid"]), f(r["libro_ask"]), f(r["libro_edad_s"])
        if edad is None or edad > LIBRO_MAX_S or la is None or lb is None:
            return "libro viejo", None
        if DIF_MAX is not None and (abs(la - ask) > DIF_MAX or abs(lb - bid) > DIF_MAX):
            return "bbo y libro no coinciden", None
        up, down = max(ask, la), 1 - min(bid, lb)       # prudente, como el bot v14
        qa, qb = f(r["ask_n"]), f(r["bid_n"])
        if qa is None or qb is None:
            return "sin liquidez", None
        up, down = max(up, qa), max(down, 1 - qb)
        v_up, v_down = min(bid, lb, qb), 1 - max(ask, la, qa)   # temprano v2: venta prudente para N
    else:
        an, bn = f(r["ask_n"]), f(r["bid_n"])
        if an is None or bn is None:
            return "sin liquidez", None
        up, down = an, 1 - bn
        v_up, v_down = bn, 1 - an
    return None, {"p": p, "up": round(up, 4), "down": round(down, 4), "mid": (bid + ask) / 2,
                  "v_up": round(v_up, 4), "v_down": round(v_down, 4)}


def lado(d, por_mercado):
    sube = d["mid"] >= 0.5 if por_mercado else d["p"] >= 0.5
    return ("UP", d["up"], d["p"]) if sube else ("DOWN", d["down"], 1 - d["p"])


def comision_venta(plat, v):
    return v * 0.015 if plat == "pm" else 0.07 * v * (1 - v)


def resultado(plat, c, ld, px, seg_entrada):
    """temprano v2: (pnl sin stop, pnl con stop, ¿salió por stop?) por contrato. Stop si la p del lado baja de 40 %
    (no en los últimos 15 s); vende al precio prudente para N contratos en esa lectura."""
    gano = (c["s"] == 1) == (ld == "UP")
    sin = gano - costo(plat, px)
    for seg, motivo, d in c["filas"]:
        if seg <= seg_entrada or motivo or seg >= VENTANA_S - STOP_ULT_S:
            continue
        pl = d["p"] if ld == "UP" else 1 - d["p"]
        if pl < STOP_P:
            v = d["v_up"] if ld == "UP" else d["v_down"]
            return sin, v - comision_venta(plat, v) - costo(plat, px), True
    return sin, sin, False


def cargar(carpeta):
    lecturas, liq = collections.defaultdict(list), {}
    for ruta in sorted(glob.glob(os.path.join(carpeta, "*.csv.gz"))):
        with gzip.open(ruta, "rt") as fh:
            for r in csv.DictReader(fh):
                k = (r["plataforma"], r["mercado"])
                if r["tipo"] == "liquidacion" and f(r["settlement"]) is not None:
                    liq[k] = f(r["settlement"])
                elif r["tipo"] == "libro" and f(r["seg"]) is not None and f(r["inicio_ms"]) is not None:
                    lecturas[k].append(r)
    return lecturas, liq


def calibracion(contratos):
    """{(plat, variante, tramo, cubeta): [(día, ganó)]}: 1 muestra por contrato y cubeta, solo lecturas válidas."""
    cal = collections.defaultdict(list)
    for (plat, _), c in contratos.items():
        for var in ("modelo", "mercado"):
            for tr, (a, b) in TRAMOS.items():
                vistas = set()
                for seg, motivo, d in c["filas"]:
                    if motivo or not a <= seg < b:
                        continue
                    ld, px, pl = lado(d, var == "mercado")
                    k = cubeta(pl if var == "modelo" else px)
                    if k not in vistas:
                        vistas.add(k)
                        cal[(plat, var, tr, k)].append((c["dia"], (c["s"] == 1) == (ld == "UP")))
    return cal


def p_conservadora(cal, plat, var, tr, k, dia):
    m = [g for d, g in cal.get((plat, var, tr, k), []) if d < dia]
    return None if len(m) < NMIN else wilson(sum(m), len(m))


def entrada_sombra(seg, inicio, fin, p_cons, costo_total, margen, datos_ok, ya_registrada):
    """Solo simulación (la regla de Orlando, 20-dic). No envía órdenes."""
    if ya_registrada or not datos_ok or not inicio <= seg < fin:
        return False
    return p_cons is not None and p_cons - costo_total > margen


def decidir(plat, c, cal):
    """{variante: (lado, precio, pnl_sin_stop, seg, pnl_con_stop, stop) | motivo de «Sin entrada»}."""
    out = {}
    lock = None                                          # REF
    for seg, motivo, d in c["filas"]:
        if seg < REF_DESDE or seg >= REF_HASTA or motivo:
            continue
        ld, px, pl = lado(d, False)
        if lock is None and pl >= REF_P:
            lock = ld
        if lock and ld == lock and REF_MIN <= px <= REF_MAX:
            r = resultado(plat, c, ld, px, seg)
            out["REF"] = (ld, px, r[0], seg, r[1], r[2])
            break
    out.setdefault("REF", "sin bloqueo" if lock is None else "precio fuera de 0.85–0.93")
    for tr, (a, b) in TRAMOS.items():   # temprano v2: regla fija de Orlando dentro de cada tramo
        nombre, motivos = f"{tr}-fija", collections.Counter()
        for seg, motivo, d in c["filas"]:
            if not a <= seg < b:
                continue
            if motivo:
                motivos[motivo] += 1
                continue
            ld, px, pl = lado(d, False)
            if pl >= FIJA_P and REF_MIN <= px <= REF_MAX:
                r = resultado(plat, c, ld, px, seg)
                out[nombre] = (ld, px, r[0], seg, r[1], r[2])
                break
            motivos["p o precio fuera de rango"] += 1
        if nombre not in out:
            out[nombre] = motivos.most_common(1)[0][0] if motivos else "sin lecturas en el tramo"
    for var in ("modelo", "mercado"):
        for tr, (a, b) in TRAMOS.items():
            nombre, motivos = f"{tr}-{var}", collections.Counter()
            for seg, motivo, d in c["filas"]:
                if not a <= seg < b:
                    continue
                if motivo:
                    motivos[motivo] += 1
                    continue
                ld, px, pl = lado(d, var == "mercado")
                pc = p_conservadora(cal, plat, var, tr, cubeta(pl if var == "modelo" else px), c["dia"])
                if pc is None:
                    motivos["sin calibración"] += 1
                    continue
                if entrada_sombra(seg, a, b, pc, costo(plat, px), MARGEN, True, nombre in out):
                    r = resultado(plat, c, ld, px, seg)
                    out[nombre] = (ld, px, r[0], seg, r[1], r[2])
                    break
                motivos["sin ventaja"] += 1
            if nombre not in out:
                out[nombre] = motivos.most_common(1)[0][0] if motivos else "sin lecturas en el tramo"
    return out


def evaluar(carpeta):
    lecturas, liq = cargar(carpeta)
    contratos = {}
    for k, filas in lecturas.items():
        if k not in liq:
            continue
        filas.sort(key=lambda r: f(r["seg"]))
        contratos[k] = {"dia": dia_et(f(filas[0]["inicio_ms"])), "s": liq[k],
                        "filas": [(f(r["seg"]),) + lectura(k[0], r) for r in filas]}
    cal = calibracion(contratos)
    return contratos, {k: decidir(k[0], c, cal) for k, c in contratos.items()}


def informe(contratos, dec):
    L = [f"Entrada temprana EN SOMBRA · generado {datetime.now(timezone.utc) - timedelta(hours=5):%Y-%m-%d %H:%M} ET",
         "1 contrato por entrada, precio para 22 contratos + comisión. ¢ = centavos netos por contrato.",
         "Grupos: A 3:00–5:14 · B 5:15–7:59 · C 8:00–14:29 (control). fija = p ≥ 80 % y precio 0.85–0.93; modelo/mercado = calibradas.",
         "Stop: p del lado < 40 % (no en los últimos 15 s), venta al bid para 22."]
    for plat, nom in (("pm", "Polymarket"), ("kalshi", "Kalshi")):
        ks = [k for k in contratos if k[0] == plat]
        dias = sorted({contratos[k]["dia"] for k in ks})
        L.append(f"\n== {nom}: {len(ks)} contratos liquidados" + (f" · {dias[0]} a {dias[-1]}" if dias else ""))
        L.append(f"{'variante':10} {'ops':>4} {'acierto':>8} {'precio':>7} {'¢ sin stop':>10} {'¢ con stop':>10} {'stops':>5} {'peor día ¢':>10}  sin entrada (motivo principal)")
        for v in VARIANTES:
            ops = [dec[k][v] for k in ks if isinstance(dec[k][v], tuple)]
            sin = collections.Counter(dec[k][v] for k in ks if isinstance(dec[k][v], str))
            motivo = ", ".join(f"{m} {n}" for m, n in sin.most_common(2))
            if not ops:
                L.append(f"{v:10} {0:4}  {'':>57} {motivo}")
                continue
            por_dia = collections.defaultdict(float)
            for k in ks:
                if isinstance(dec[k][v], tuple):
                    por_dia[contratos[k]["dia"]] += dec[k][v][4]   # peor día con stop
            L.append(f"{v:10} {len(ops):4} {sum(o[2] > 0 for o in ops) / len(ops):8.1%} {statistics.mean(o[1] for o in ops):7.3f} "
                     f"{100 * statistics.mean(o[2] for o in ops):+10.1f} {100 * statistics.mean(o[4] for o in ops):+10.1f} {sum(o[5] for o in ops):5} "
                     f"{100 * min(por_dia.values()):+10.0f}  {motivo}")
    L.append("\nCriterio (Orlando, 20-dic): elegir por ¢/contrato neto y peor día; el modelo debe superar a «mercado» en días nuevos.")
    return "\n".join(L)


def guardar(carpeta, contratos, dec, texto):
    with open(os.path.join(carpeta, "informe.txt"), "w") as fh:
        fh.write(texto + "\n")
    with open(os.path.join(carpeta, "decisiones.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["dia_et", "plataforma", "mercado", "settlement", "variante", "entra", "lado", "precio", "pnl_contrato", "seg", "pnl_con_stop", "stop", "motivo"])
        for (plat, mid), c in sorted(contratos.items(), key=lambda t: (t[1]["dia"], t[0])):
            for v in VARIANTES:
                x = dec[(plat, mid)][v]
                fila = ([1, x[0], x[1], round(x[2], 4), x[3], round(x[4], 4), int(x[5]), ""] if isinstance(x, tuple)
                        else [0, "", "", "", "", "", "", x])
                w.writerow([c["dia"], plat, mid, c["s"], v] + fila)


if __name__ == "__main__":
    contratos, dec = evaluar(CARPETA)
    texto = informe(contratos, dec)
    print(texto)
    guardar(CARPETA, contratos, dec, texto)
