"""Estudio del modelo de probabilidad de Bitcoin Polymarket (sombra) con los precios OFICIALES de Polymarket.
Datos: mercados.jsonl (priceToBeat = BRTI oficial al inicio de cada ventana; bid/ask al verla), velas de 1 min de Coinbase y
Crypto.com (5–12 dic 2026), sombra.csv. Resultado exacto: el cierre de una ventana = priceToBeat de la ventana siguiente.
Partes: 1 fuente de precio vs BRTI · 2 resultados exactos vs sombra · 3 variantes del modelo (Brier/log loss) · 4 entrar antes:
valor de comprar al precio de Polymarket cuando el modelo calibrado da ventaja, en el momento en que se vio el mercado.
Uso: python3 estudio_modelo_btc.py (en /tmp/fase2/btc con los datos bajados)
"""
import csv, json, math, statistics as st, datetime as D
from collections import defaultdict

DIR = "/tmp/fase2/btc/"
CB = {t: v for t, v in json.load(open(DIR + "coinbase_1m.json"))}
CD = {t: v for t, v in json.load(open(DIR + "cryptocom_1m.json"))}
PTB = json.load(open(DIR + "ptb.json"))
SOM = {r["inicio_utc"] + r["ventana"]: r for r in csv.DictReader(open(DIR + "sombra.csv"))}
phi = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))


def slug_t(s):
    p = s.split("-"); d, hm = "-".join(p[-4:-1]), p[-1].rstrip("zZ")
    return int(D.datetime.strptime(d + hm, "%Y-%m-%d%H%M").replace(tzinfo=D.timezone.utc).timestamp() * 1000), int(p[3].rstrip("m"))


VEN = []
for s, v in PTB.items():
    if not s.startswith("cpc-btc-"):     # solo BTC (mercados.jsonl también trae ETH)
        continue
    t0, w = slug_t(s); VEN.append(dict(v, slug=s, t0=t0, w=w))
idx = {(v["t0"], v["w"]): v for v in VEN}
for v in VEN:
    nx = idx.get((v["t0"] + v["w"] * 60000, v["w"]))
    v["fin"] = nx["ptb"] if nx else None
    v["up"] = (v["fin"] >= v["ptb"]) if v["fin"] is not None else None
VEN = [v for v in VEN if v["up"] is not None]
prom = lambda V, t: (lambda b: (b[0] + b[1] + b[2] + b[3]) / 4 if b else None)(V.get(t - 60000))


def parte1():
    print("1) FUENTE DE PRECIO vs BRTI oficial (priceToBeat) · error del 'promedio del minuto anterior' en puntos básicos")
    for nom, V in (("Crypto.com", CD), ("Coinbase", CB)):
        e = [(prom(V, v["t0"]) / v["ptb"] - 1) * 1e4 for v in VEN if prom(V, v["t0"])]
        print(f"   {nom:<11} n={len(e)} · sesgo (mediana) {st.median(e):+.2f} pb · error típico {st.median(abs(x) for x in e):.2f} pb · |error|>2 pb en {sum(abs(x) > 2 for x in e) / len(e):.0%}")


def parte2():
    print("\n2) RESULTADO EXACTO (precios oficiales) vs el que anotó la sombra")
    n = dif = 0; ej = []
    for v in VEN:
        r = SOM.get(D.datetime.fromtimestamp(v["t0"] / 1000, D.timezone.utc).strftime("%Y-%m-%d %H:%M") + f"{v['w']}m")
        if not r or not r.get("llamada") or r["resultado"] not in ("W", "L"):
            continue
        real = "W" if (v["up"] == (r["llamada"] == "UP")) else "L"; n += 1
        if real != r["resultado"]:
            dif += 1
    print(f"   llamadas comparables {n} · la sombra anotó distinto en {dif} ({dif / max(1, n):.1%})")


def sigma(V, t, n=30, ew=None):
    c = [V[t - k * 60000][3] for k in range(n, 0, -1) if (t - k * 60000) in V]
    lr = [math.log(c[i + 1] / c[i]) for i in range(len(c) - 1) if c[i] > 0]
    if len(lr) < 5:
        return None
    if ew:
        s2, wt = 0.0, 0.0
        for i, x in enumerate(reversed(lr)):
            s2 += (ew ** i) * x * x; wt += ew ** i
        return max(math.sqrt(s2 / wt), 0.0004)
    m = st.mean(lr); return max(math.sqrt(sum((x - m) ** 2 for x in lr) / (len(lr) - 1)), 0.0004)


def p_up(v, t, var):
    """Probabilidad de UP en el instante t (cierre del minuto que empieza en t-60s) según la variante."""
    V = CB if var.get("fuente") == "cb" else CD
    b = V.get(t - 60000)
    if not b:
        return None
    px = b[3]
    obj = v["ptb"] if var.get("obj_oficial") else prom(CD, v["t0"])
    if obj is None:
        return None
    if var.get("base"):                       # corrige la diferencia de nivel entre la fuente y el BRTI al inicio
        pm = prom(V, v["t0"])
        if pm:
            px = px * v["ptb"] / pm
    s = sigma(V, t, var.get("n", 30), var.get("ew"))
    if not s:
        return None
    rem = (v["t0"] + v["w"] * 60000 - t) / 60000
    T = (rem - 1 + 1 / 3) if var.get("prom_fin") and rem >= 1 else rem    # el cierre es el promedio del último minuto
    return phi(math.log(px / obj) / (s * math.sqrt(max(0.05, T))))


VAR = {"V0 actual (Crypto.com, objetivo estimado, σ 30 min)": {},
       "V1 objetivo oficial": {"obj_oficial": 1},
       "V2 + precio Coinbase con ajuste de nivel": {"obj_oficial": 1, "fuente": "cb", "base": 1},
       "V3 + cierre = promedio del último minuto": {"obj_oficial": 1, "fuente": "cb", "base": 1, "prom_fin": 1},
       "V4 + σ de 60 min": {"obj_oficial": 1, "fuente": "cb", "base": 1, "prom_fin": 1, "n": 60},
       "V5 + σ ponderada (reciente pesa más)": {"obj_oficial": 1, "fuente": "cb", "base": 1, "prom_fin": 1, "n": 60, "ew": 0.94},
       "V6 V3 con Crypto.com + ajuste de nivel": {"obj_oficial": 1, "base": 1, "prom_fin": 1}}


def puntos(var):
    out = []
    for v in VEN:
        for k in range(2 if v["w"] == 5 else 5, v["w"]):        # minutos con la ventana ya avanzada (≥ 35 %)
            p = p_up(v, v["t0"] + k * 60000, var)
            if p is not None:
                out.append((p, 1.0 if v["up"] else 0.0, v["w"], k, v))
    return out


def parte3():
    print("\n3) VARIANTES DEL MODELO · todas las ventanas, cada minuto desde el 35 % de la ventana · más bajo = mejor")
    mejor = None
    for nom, var in VAR.items():
        P = puntos(var)
        for w in (5, 15):
            Q = [x for x in P if x[2] == w]
            br = st.mean((p - y) ** 2 for p, y, *_ in Q); ll = -st.mean(math.log(min(1 - 1e-6, max(1e-6, p if y else 1 - p))) for p, y, *_ in Q)
            alta = [(max(p, 1 - p), (y == 1) == (p >= 0.5)) for p, y, *_ in Q if max(p, 1 - p) >= 0.8]
            cal = f"dice {st.mean(a for a, _ in alta):.1%} → pasa {sum(b for _, b in alta) / len(alta):.1%}" if alta else ""
            print(f"   {nom:<52} {w:>2}m n={len(Q):>5} · Brier {br:.4f} · log loss {ll:.4f} · cuando dice ≥80 %: {cal}")
        sc = st.mean((p - y) ** 2 for p, y, *_ in P)
        if mejor is None or sc < mejor[0]:
            mejor = (sc, nom, var)
    print(f"   → mejor variante: {mejor[1]}")
    return mejor[2]


def calibrar(P):
    """Tabla de calibración: probabilidad del lado favorito (en tramos) → acierto real, por ventana."""
    T = defaultdict(list)
    for p, y, w, k, v in P:
        f = max(p, 1 - p); T[(w, min(19, int(f * 20)))].append((y == 1) == (p >= 0.5))
    return {k: (sum(x) + 1) / (len(x) + 2) for k, x in T.items() if len(x) >= 20}


def parte4(var):
    print("\n4) ENTRAR ANTES: comprar al precio de Polymarket del momento en que se vio el mercado (antes del bloqueo)")
    P = puntos(var); cal = calibrar(P); FEE = 0.015
    filas = []
    for v in VEN:
        if not v.get("ask") or not v.get("bid"):
            continue
        tv = int(D.datetime.fromisoformat(v["visto"]).timestamp() * 1000); k = (tv - v["t0"]) // 60000
        if k < 1 or k >= v["w"]:
            continue
        p = p_up(v, v["t0"] + k * 60000, var)
        if p is None:
            continue
        lado_up = p >= 0.5; f = max(p, 1 - p); pc = cal.get((v["w"], min(19, int(f * 20))))
        if pc is None:
            continue
        precio = v["ask"] if lado_up else round(1 - v["bid"], 4)          # costo de comprar el lado (UP = ask, DOWN = 1 - bid de UP)
        gana = v["up"] == lado_up
        filas.append(dict(w=v["w"], k=k, f=f, pc=pc, precio=precio, gana=gana, edge=pc - precio * (1 + FEE), dia=v["slug"][-15:-5]))
    print(f"   ventanas con precio al verlas: {len(filas)} · minuto típico al verlas: {st.median(x['k'] for x in filas):.0f}")
    for w in (5, 15):
        for umbral in (0.0, 0.03, 0.05, 0.08):
            L = [x for x in filas if x["w"] == w and x["edge"] >= umbral and 0.30 <= x["precio"] <= 0.95]
            if len(L) < 10:
                continue
            pnl = sum((1 - x["precio"]) - FEE * x["precio"] if x["gana"] else -x["precio"] * (1 + FEE) for x in L); inv = sum(x["precio"] for x in L)
            dias = sorted({x["dia"] for x in L}); m = dias[len(dias) // 2]
            h = lambda M: sum((1 - x["precio"]) - FEE * x["precio"] if x["gana"] else -x["precio"] * (1 + FEE) for x in M) / max(1e-9, sum(x["precio"] for x in M))
            print(f"   {w:>2}m ventaja ≥{umbral:.2f}: n={len(L):>4} · precio medio {st.mean(x['precio'] for x in L):.2f} · acierto {sum(x['gana'] for x in L) / len(L):.1%} · "
                  f"ganancia por $1 {pnl / inv:+.1%} · mitades {h([x for x in L if x['dia'] < m]):+.1%} / {h([x for x in L if x['dia'] >= m]):+.1%}")
    print("\n   Para comparar, el bloqueo actual (sombra, ≥80 %, precio real al bloquear): ver resultado del bot v5")


if __name__ == "__main__":
    print(f"{len(VEN)} ventanas con resultado exacto (precios oficiales) · {min(v['slug'][-15:-5] for v in VEN)} a {max(v['slug'][-15:-5] for v in VEN)}\n")
    parte1(); parte2(); mejor = parte3()
    print("\n4) Entrar antes: NO se puede medir todavía (el precio de Polymarket solo se guarda al inicio de la ventana).")
