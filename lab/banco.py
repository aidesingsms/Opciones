#!/usr/bin/env python3
"""banco v1 — banco de pruebas de estrategias del Laboratorio (solo lectura).

Datos (se unen y se deduplican por minuto):
  - /app/datos/velas/<TK>.json        1 min sesión regular (Tradier, semilla de nov–dic)
  - /app/datos/velas/<TK>_5all.json   5 min con premercado (Tradier, semilla)
  - /fuentes/narrador/narrador_opciones.db, tabla barras_v: 1 min con premercado y volumen que el Narrador guarda cada día
Estrategias = recetas (dicts) con bloques fijos; la IA semanal solo podrá escribir recetas, nunca código.
Examen (igual para todas): n mínimo, R medio con costo, 1R/2R, las dos mitades del período, días nuevos (último 30 %)
y comparación contra el azar (misma entrada y stop, dirección al azar).

Uso: python banco.py --listar | --probar <nombre> | --todas
"""
import json, math, os, random, sqlite3, statistics as st, sys, datetime as D
from collections import defaultdict
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
VELAS = os.environ.get("LAB_VELAS", "/app/datos/velas")
NARR = os.environ.get("NARRADOR_DB", "/fuentes/narrador/narrador_opciones.db")
COSTO_R = float(os.environ.get("LAB_COSTO_R", "0.10"))
N_MIN = 30
TKS = ["SPY", "QQQ", "IWM", "TSLA", "NVDA", "SPCX", "AAPL", "AMZN", "GOOGL", "MSFT", "META", "AMD", "MRVL", "MSTR", "PLTR", "MU"]


# ---------------------------------------------------------------- datos
def _agregar(dst, t, o, h, l, c, v):
    d = D.datetime.fromtimestamp(t, ET)
    dst[d.date()][d.hour * 60 + d.minute] = (o, h, l, c, v)


def dias(tk, resol=1):
    """{fecha: {minuto_ET: (o,h,l,c,v)}} con premercado si existe. resol=1 usa 1 min; resol=5 agrega a 5 min."""
    M = defaultdict(dict)
    for nombre in (f"{tk}.json", f"{tk}_all.json"):
        p = os.path.join(VELAS, nombre)
        if os.path.exists(p):
            for r in json.load(open(p)): _agregar(M, *r)
    if os.path.exists(NARR):
        filas = []
        for uri in (f"file:{NARR}?mode=ro", f"file:{NARR}?mode=ro&immutable=1"):  # montaje de solo lectura: WAL necesita immutable
            try:
                c = sqlite3.connect(uri, uri=True)
                try:
                    filas = c.execute("SELECT t, o, h, l, c, v FROM barras_v WHERE tk=?", (tk,)).fetchall(); break
                finally:
                    c.close()
            except sqlite3.OperationalError:
                continue
        for t, o, h, l, cl, v in filas:
            _agregar(M, t / 1000, o, h, l, cl, v)
    if resol == 5:  # premercado de 5 min de la semilla, para días sin 1 min de premercado
        p = os.path.join(VELAS, f"{tk}_5all.json"); M5 = defaultdict(dict)
        if os.path.exists(p):
            for r in json.load(open(p)): _agregar(M5, *r)
        out = {}
        for dia in set(M) | set(M5):
            agg = {}
            for m, b in sorted(M.get(dia, {}).items()):
                k = m // 5 * 5
                agg[k] = (agg[k][0], max(agg[k][1], b[1]), min(agg[k][2], b[2]), b[3], agg[k][4] + b[4]) if k in agg else b
            for m, b in M5.get(dia, {}).items(): agg.setdefault(m, b)
            out[dia] = agg
        return dict(sorted(out.items()))
    return dict(sorted(M.items()))


# ---------------------------------------------------------------- simulación
def simular(M, m0, paso, up, ent, stop, k, fin=630):
    """Resultado en R: stop por toque, objetivo k R; si una vela toca los dos, cuenta stop; sale a 'fin' al precio."""
    R = abs(ent - stop)
    if R <= ent * 0.0003: return None
    obj = ent + k * R if up else ent - k * R; ult = ent
    for m in range(m0, fin, paso):
        b = M.get(m)
        if not b: continue
        if (b[2] <= stop) if up else (b[1] >= stop): return -1.0
        if (b[1] >= obj) if up else (b[2] <= obj): return float(k)
        ult = b[3]
    return ((ult - ent) if up else (ent - ult)) / R


# ---------------------------------------------------------------- recetas
def senales_ruptura_premercado(M, rec, tk=None):
    pre = [b for m, b in M.items() if 240 <= m < 570]
    if len(pre) < 20 or 570 not in M: return []
    pmh, pml = max(b[1] for b in pre), min(b[2] for b in pre)
    for m in range(570, rec.get("hasta", 585), 5):
        b = M.get(m)
        if not b: continue
        rng = [M[x] for x in range(570, m + 5, 5) if x in M]; hi, lo = max(x[1] for x in rng), min(x[2] for x in rng)
        nivel = (rec.get("stops") or {}).get(tk, rec.get("stop")) == "nivel"
        if b[3] > pmh: return [(m + 5, True, b[3], pmh if nivel else lo)]
        if b[3] < pml: return [(m + 5, False, b[3], pml if nivel else hi)]
    return []


def senales_orb5(M, rec, tk=None):
    b = M.get(570)
    if not b or b[1] == b[2] or abs(b[3] - b[0]) / (b[1] - b[2]) < 0.1: return []
    up = b[3] > b[0]; e = M.get(575, (b[3],))[0]
    return [(575, up, e, b[2] if up else b[1])]


TIPOS = {"ruptura_premercado": senales_ruptura_premercado, "orb5": senales_orb5}

RECETAS = {
    "premercado_rango": {"tipo": "ruptura_premercado", "stop": "rango", "objetivo": 1, "fin": 630,
                         "descripcion": "Ruptura del máx./mín. del premercado con vela de 5 min (9:30–9:45); stop al otro lado del rango desde 9:30"},
    "premercado_nivel": {"tipo": "ruptura_premercado", "stop": "nivel", "objetivo": 1, "fin": 630,
                         "descripcion": "Igual, con stop en el nivel del premercado"},
    "premercado_motor": {"tipo": "ruptura_premercado", "objetivo": 1, "fin": 630, "tks": ["SPY", "IWM", "MSFT", "AMD", "GOOGL", "QQQ", "PLTR"],
                         "stops": {"SPY": "rango", "IWM": "rango", "MSFT": "rango", "AMD": "rango", "GOOGL": "rango", "QQQ": "nivel", "PLTR": "nivel"},
                         "descripcion": "La regla del motor (pm-gatillo v1): 7 tickers, cada uno con su stop. OJO: los tickers se eligieron con estos mismos datos"},
    "orb5": {"tipo": "orb5", "objetivo": 1, "fin": 630,
             "descripcion": "Dirección de la vela 9:30–9:35; entra 9:35; stop al otro lado de esa vela (Zarattini y otros)"},
}


# ---------------------------------------------------------------- examen
def probar(nombre, rec=None, tks=None):
    rec = rec or RECETAS[nombre]; f = TIPOS[rec["tipo"]]; ops = []; tks = tks or rec.get("tks") or TKS
    for tk in tks:
        for dia, M in dias(tk, 5).items():
            for m0, up, ent, stop in f(M, rec, tk):
                r = simular(M, m0, 5, up, ent, stop, rec.get("objetivo", 1), rec.get("fin", 630))
                if r is None: continue
                rnd = random.Random(hash((tk, str(dia))) & 0xffff).random() < 0.5
                ra = simular(M, m0, 5, rnd, ent, ent + (ent - stop) * (1 if rnd != up else -1) if rnd != up else stop, rec.get("objetivo", 1), rec.get("fin", 630))
                ops.append({"tk": tk, "dia": str(dia), "r": r - COSTO_R, "azar": (ra - COSTO_R) if ra is not None else None})
    return examen(nombre, rec, ops)


def examen(nombre, rec, ops):
    out = {"nombre": nombre, "descripcion": rec.get("descripcion", ""), "n": len(ops), "costo_R": COSTO_R}
    if len(ops) < N_MIN:
        out.update(veredicto="POCOS DATOS", motivo=f"{len(ops)} casos (mínimo {N_MIN})"); return out
    dias_ = sorted({o["dia"] for o in ops}); mitad = dias_[len(dias_) // 2]; corte = dias_[int(len(dias_) * 0.7)]
    med = lambda L: round(st.mean(o["r"] for o in L), 3) if L else None
    a, b = [o for o in ops if o["dia"] < mitad], [o for o in ops if o["dia"] >= mitad]
    nuevos = [o for o in ops if o["dia"] >= corte]; az = [o["azar"] for o in ops if o["azar"] is not None]
    out.update(dias=len(dias_), r_medio=med(ops), gana=round(sum(o["r"] > 0 for o in ops) / len(ops), 3), mitad1=med(a), mitad2=med(b),
               nuevos=med(nuevos), azar=round(st.mean(az), 3) if az else None,
               por_ticker={tk: {"n": len(L), "r": med(L)} for tk in TKS if (L := [o for o in ops if o["tk"] == tk])})
    pasa = out["r_medio"] > 0 and out["mitad1"] > 0 and out["mitad2"] > 0 and (out["nuevos"] or 0) > 0 and (out["azar"] is None or out["r_medio"] > out["azar"])
    out["veredicto"] = "PASA" if pasa else "NO PASA"
    out["motivo"] = "positiva en las dos mitades, en días nuevos y mejor que el azar, con costo" if pasa else \
        "; ".join(x for x in ["R medio ≤ 0" if out["r_medio"] <= 0 else "", "1ª mitad ≤ 0" if out["mitad1"] <= 0 else "",
                              "2ª mitad ≤ 0" if out["mitad2"] <= 0 else "", "días nuevos ≤ 0" if (out["nuevos"] or 0) <= 0 else "",
                              "no le gana al azar" if out["azar"] is not None and out["r_medio"] <= out["azar"] else ""] if x)
    return out


def imprimir(r):
    print(f"\n=== {r['nombre']} · {r['veredicto']} ===\n  {r['descripcion']}\n  {r['motivo']}")
    if "r_medio" in r:
        print(f"  n={r['n']} · {r['dias']} días · R medio (con costo {r['costo_R']}R) {r['r_medio']:+.3f} · gana {r['gana']:.0%} · "
              f"mitades {r['mitad1']:+.3f} / {r['mitad2']:+.3f} · días nuevos {r['nuevos']:+.3f} · azar {r['azar']:+.3f}")
        for tk, v in sorted(r["por_ticker"].items(), key=lambda x: -x[1]["r"]):
            print(f"    {tk:<6} n={v['n']:>3} R {v['r']:+.3f}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] == "--listar":
        for k, v in RECETAS.items(): print(f"{k:<20} {v['descripcion']}")
    elif a[0] == "--probar" and len(a) > 1:
        imprimir(probar(a[1]))
    elif a[0] == "--todas":
        res = [probar(k) for k in RECETAS]
        for r in res: imprimir(r)
        if len(a) > 1: json.dump(res, open(a[1], "w"), ensure_ascii=False, indent=1)
