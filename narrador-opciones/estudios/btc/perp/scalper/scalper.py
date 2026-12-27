"""Aidesing Momentum Scalper (propuesta de Orlando, 27-dic-2026). Solo lectura, sin ordenes.
Reglas fijadas ANTES de ver resultados. Datos: velas 1m de BTCUSDT (futuros Binance) con volumen comprador agresivo.
Uso: python scalper.py CARPETA_ZIPS SALIDA_SENALES.csv"""
import glob, sys, zipfile
import numpy as np, pandas as pd

SEG15, SEG5 = 900, 300
N_NIVEL, VOL_X, ESPERA, EXT_ATR, MARGEN_ATR = 20, 1.5, 5, 0.5, 0.25
MIN_SIN_CONT, MIN_MAX = 30, 240
COSTO_KALSHI, COSTO_ORLANDO = 25.0, 12.5     # pb ida y vuelta: 12+12 tomando +1 spread/deslizamiento; ejemplo de Orlando
COLS = ["t", "o", "h", "l", "c", "v", "tc", "qv", "n", "vb", "vbq", "x"]


def cargar(carpeta):
    partes = []
    for z in sorted(glob.glob(f"{carpeta}/*.zip")):
        with zipfile.ZipFile(z) as zf, zf.open(zf.namelist()[0]) as f:
            partes.append(pd.read_csv(f, header=None, names=COLS, low_memory=False))
    d = pd.concat(partes)
    d = d[pd.to_numeric(d.t, errors="coerce").notna()][["t", "o", "h", "l", "c", "v", "vb"]].astype(float)
    d["t"] = np.where(d.t > 1e14, d.t / 1e6, d.t / 1e3).astype("int64")
    d = d.drop_duplicates("t").set_index("t").sort_index()
    return d.reindex(np.arange(d.index[0], d.index[-1] + 60, 60))


def agrupar(d, seg):
    g = d.groupby(d.index // seg * seg)
    return pd.DataFrame({"o": g.o.first(), "h": g.h.max(), "l": g.l.min(), "c": g.c.last(), "v": g.v.sum()})


def tendencia(d):
    """Lado 15m (+1/-1/0) indexado por la hora en que la vela YA cerro. Devuelve (con estructura, solo medias)."""
    q = agrupar(d, SEG15)
    e20, e50 = q.c.ewm(span=20, adjust=False).mean(), q.c.ewm(span=50, adjust=False).mean()
    mx, mn = q.h.rolling(10).max(), q.l.rolling(10).min()
    al = (q.c > e20) & (q.c > e50) & (e20 > e50)
    ba = (q.c < e20) & (q.c < e50) & (e20 < e50)
    est_al, est_ba = (mx > mx.shift(10)) & (mn > mn.shift(10)), (mx < mx.shift(10)) & (mn < mn.shift(10))
    piv_h = q.h.where((q.h == q.h.rolling(5, center=True).max())).shift(2)   # pivote conocido 2 velas despues
    piv_l = q.l.where((q.l == q.l.rolling(5, center=True).min())).shift(2)
    idx = q.index + SEG15
    f = lambda s: pd.Series(s.values, index=idx)
    return f((al & est_al).astype(int) - (ba & est_ba).astype(int)), f(al.astype(int) - ba.astype(int)), f(piv_h), f(piv_l)


def senales(d):
    """Toda ruptura 5m con y sin cada filtro; cada fila dice que condiciones cumple."""
    t0 = d.index[0]
    A = {k: d[k].values for k in "ohlcv"}
    vb = d.vb.values
    m = agrupar(d, SEG5)
    pc = m.c.shift(1)
    atr = pd.concat([m.h - m.l, (m.h - pc).abs(), (m.l - pc).abs()], axis=1).max(axis=1).rolling(14).mean().values
    res, sop = m.h.rolling(N_NIVEL).max().shift(1).values, m.l.rolling(N_NIVEL).min().shift(1).values
    vmed = m.v.rolling(N_NIVEL).median().shift(1).values
    c, v, T = m.c.values, m.v.values, m.index.values + SEG5
    est, med, ph, pl = tendencia(d)
    dia = agrupar(d, 86400).c
    m28 = pd.Series(np.sign(dia / dia.shift(28) - 1).values, index=dia.index + 86400)
    filas = []
    for i in range(N_NIVEL + 60, len(c)):
        L = 1 if c[i] > res[i] else (-1 if c[i] < sop[i] else 0)
        if not L or not atr[i] > 0:
            continue
        nivel, j = (res[i] if L > 0 else sop[i]), (T[i] - t0) // 60
        if j + ESPERA + MIN_MAX + 2 >= len(d):
            break
        fila = dict(t_rup=T[i], lado=L, nivel=nivel, atr=atr[i], vol=v[i] > VOL_X * vmed[i], j_rup=j)
        toque = False
        for k in range(j, j + ESPERA):                       # retesteo en los 5 min siguientes
            ext = A["l"][k] if L > 0 else A["h"][k]
            toque = toque or (ext - nivel) * L <= 0
            dist = (A["c"][k] - nivel) * L
            if toque and dist > 0:
                if dist <= EXT_ATR * atr[i]:
                    e = k + 1
                    peor = A["l"][j:e].min() if L > 0 else A["h"][j:e].max()
                    te = t0 + e * 60
                    ent = A["o"][e]
                    b = max(e - 3, 0)
                    fila.update(j_ent=e, t_ent=te, ent=ent, stop=peor - L * MARGEN_ATR * atr[i],
                                agr=((2 * vb[b:e].sum() / max(A["v"][b:e].sum(), 1e-9)) - 1) * L)
                    piv = (ph if L > 0 else pl).loc[te - 86400:te].dropna()
                    piv = piv[(piv - ent) * L > 0]
                    fila["espacio_pb"] = ((piv - ent) * L).min() / ent * 1e4 if len(piv) else np.inf
                break
        r15 = T[i] // SEG15 * SEG15
        fila.update(est=est.get(r15, 0) == L, med=med.get(r15, 0) == L, m28=m28.get(T[i] // 86400 * 86400, 0) == L)
        filas.append(fila)
    return pd.DataFrame(filas)


def simular(A, j, L, ent, S, obj, nivel, vence=True):
    """Sale por stop (primero), objetivo, cierre 5m detras del nivel, 30 min sin llegar a 1x stop, o 4 h. pb brutos."""
    fin = min(j + MIN_MAX, len(A["c"]) - 1)
    for k in range(j, fin):
        o, lo, hi = A["o"][k], A["l"][k], A["h"][k]
        adv, fav = ((lo, hi) if L > 0 else (hi, lo))
        if (ent - adv) * L >= S:
            return min((o - ent) * L, -S) / ent * 1e4, k, "stop"
        if (fav - ent) * L >= obj:
            return obj / ent * 1e4, k, "objetivo"
        if not vence:
            continue
        g = (A["c"][k] - ent) * L
        if (k + 1) % 5 == 0 and (A["c"][k] - nivel) * L < 0:
            return g / ent * 1e4, k, "estructura"
        if k - j + 1 == MIN_SIN_CONT and g < S:
            return g / ent * 1e4, k, "30min"
    return (A["c"][fin] - ent) * L / ent * 1e4, fin, "4h"


def operar(d, s, costo, espejo=False, vence=True, limites=True, espacio=False):
    A = {k: d[k].values for k in "ohlc"}
    ops, libre, dia, n, perd = [], -1, None, 0, 0
    for f in s.itertuples():
        j = int(f.j_ent)
        if j <= libre:
            continue
        if limites:
            if f.t_ent // 86400 != dia:
                dia, n, perd = f.t_ent // 86400, 0, 0
            if n >= 3 or perd >= 2:
                continue
        S = (f.ent - f.stop) * f.lado
        if not S > 0:
            continue
        spb = S / f.ent * 1e4
        objpb = 2 * (spb + costo) + costo                   # 2:1 NETO
        if espacio and f.espacio_pb < objpb:
            continue
        L = -f.lado if espejo else f.lado
        nivel = 2 * f.ent - f.nivel if espejo else f.nivel
        b, k, motivo = simular(A, j, L, f.ent, S, objpb * f.ent / 1e4, nivel, vence)
        neto = b - costo
        n, perd, libre = n + 1, (perd + 1 if neto < 0 else 0), k
        ops.append((f.t_ent, L, spb, objpb, b, neto, neto / (spb + costo), motivo, k - j + 1))
    return pd.DataFrame(ops, columns="t lado stop_pb obj_pb bruto neto R motivo min".split())


def linea(nombre, o, esp=None):
    if len(o) < 5:
        return f"{nombre:44s} n={len(o)}"
    ee = o.bruto.std() / len(o) ** .5
    an = pd.to_datetime(o.t, unit="s").dt.year
    por = " ".join(f"{x:+.0f}" for x in o.neto.groupby(an).mean())
    e = f"{esp.bruto.mean():+6.1f}" if esp is not None and len(esp) else "   -  "
    return (f"{nombre:44s} n={len(o):5d} gana={100*(o.neto>0).mean():3.0f}% bruto={o.bruto.mean():+6.1f}±{ee:3.1f} espejo={e} "
            f"neto={o.neto.mean():+6.1f}pb R={o.R.mean():+.2f} | neto/año {por}")


def main():
    d = cargar(sys.argv[1])
    print("minutos", len(d), "vacios", int(d.c.isna().sum()), pd.to_datetime(d.index[[0, -1]], unit="s").tolist())
    d["c"] = d.c.ffill()
    for k in "ohl":
        d[k] = d[k].fillna(d.c)
    d[["v", "vb"]] = d[["v", "vb"]].fillna(0)
    s = senales(d)
    s.to_csv(sys.argv[2], index=False)
    con = s[s.j_ent.notna()]
    print(f"\nEMBUDO: rupturas 5m {len(s)} | +volumen {s.vol.sum()} | +tendencia {(s.vol&s.est).sum()} | +retesteo {(con.vol&con.est).sum()}"
          f" | +agresor a favor {(con.vol&con.est&(con.agr>0)).sum()}")
    base = con[con.vol & con.est]
    print("stop mediano pb", round(((base.ent - base.stop) * base.lado / base.ent * 1e4).median(), 1))
    grupos = {"0 ruptura+retesteo, sin filtros": con, "1 +volumen": con[con.vol], "2 +volumen +medias 15m": con[con.vol & con.med],
              "3 REGLA (vol+medias+estructura)": base, "4 REGLA + momentum 28d": base[base.m28],
              "5 REGLA + agresor a favor (>0)": base[base.agr > 0], "6 REGLA + agresor fuerte (>0.10)": base[base.agr > .1],
              "7 REGLA + agresor EN CONTRA (<0)": base[base.agr < 0],
              "8 REGLA + 28d + agresor": base[base.m28 & (base.agr > 0)],
              "3L REGLA solo LONG": base[base.lado > 0], "3S REGLA solo SHORT": base[base.lado < 0]}
    for costo, et in ((COSTO_KALSHI, "KALSHI REAL 25 pb"), (COSTO_ORLANDO, "EJEMPLO DE ORLANDO 12.5 pb")):
        print(f"\n=== Costo {et}, objetivo 2:1 neto, todas las salidas y limites diarios")
        for n, g in grupos.items():
            print(linea(n, operar(d, g, costo), operar(d, g, costo, espejo=True)))
        print(linea("3e REGLA + espacio hasta pivote 24h", operar(d, base, costo, espacio=True), operar(d, base, costo, espejo=True, espacio=True)))
        print(linea("3v REGLA sin salidas 30min/estructura", operar(d, base, costo, vence=False), operar(d, base, costo, espejo=True, vence=False)))
        print(linea("3n REGLA sin limites diarios", operar(d, base, costo, limites=False), operar(d, base, costo, espejo=True, limites=False)))
        o = operar(d, base, costo)
        print("salidas:", o.groupby("motivo").neto.agg(["size", "mean"]).round(1).to_dict("index"))
        print("objetivo mediano pb", round(o.obj_pb.median(), 1), "| ops/dia", round(len(o) / (len(d) / 1440), 2))
    c = d.c.values
    print("\nMOVIMIENTO BRUTO a favor (pb) tras la entrada, sin stop ni objetivo:")
    for n, g in grupos.items():
        j = g.j_ent.values.astype(int)
        r = [(c[np.minimum(j + h - 1, len(c) - 1)] / g.ent.values - 1) * g.lado.values * 1e4 for h in (5, 15, 30, 60, 240)]
        print(f"{n:44s} n={len(g):5d} " + " ".join(f"{h}m={x.mean():+5.1f}±{x.std()/len(x)**.5:3.1f}" for h, x in zip((5, 15, 30, 60, 240), r)))


if __name__ == "__main__":
    main()
