"""Filtro del libro (profundidad de futuros BTC de Binance, foto cada ~30 s), stop minimo 25 pb y control con trampa.
Uso: python libro_y_controles.py CARPETA_ZIPS SENALES.csv CARPETA_LIBRO"""
import os, sys, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from scalper import COSTO_KALSHI, COSTO_ORLANDO, cargar, linea, operar


def desequilibrios(base, carpeta):
    dia = pd.to_datetime(base.t_ent, unit="s").dt.strftime("%Y-%m-%d")
    out = pd.DataFrame(index=base.index, columns=["des", "pers", "banda"], dtype=float)
    for d, g in base.groupby(dia):
        ruta = f"{carpeta}/BTCUSDT-bookDepth-{d}.zip"
        if not os.path.exists(ruta):
            continue
        with zipfile.ZipFile(ruta) as z, z.open(z.namelist()[0]) as f:
            b = pd.read_csv(f)
        b["t"] = (pd.to_datetime(b.timestamp) - pd.Timestamp(0)) // pd.Timedelta(seconds=1)
        p = b.pivot_table(index="t", columns="percentage", values="depth")
        banda = 0.2 if 0.2 in p.columns else 1.0
        x = ((p[-banda] - p[banda]) / (p[-banda] + p[banda])).dropna()
        for i, f in g.iterrows():
            w = x[(x.index > f.t_ent - 150) & (x.index < f.t_ent)] * f.lado      # solo fotos ANTES de entrar
            if len(w) >= 3:
                out.loc[i] = [w.mean(), float((w > 0).all()), banda]
    return out


def main():
    d = cargar(sys.argv[1])
    s = pd.read_csv(sys.argv[2])
    base = s[s.j_ent.notna() & s.vol & s.est].copy()
    base = base.join(desequilibrios(base, sys.argv[3]))
    con = base[base.des.notna()]
    print(f"senales {len(base)}, con libro {len(con)}, banda 0.2%: {(con.banda==.2).sum()}, banda 1%: {(con.banda==1).sum()}")
    print("desequilibrio a favor, cuantiles 10/50/90:", con.des.quantile([.1, .5, .9]).round(2).tolist())
    G = {"SIN libro (mismos dias)": con, "libro a favor persistente": con[con.pers == 1], "libro medio >= +0.30": con[con.des >= .3],
         "libro EN CONTRA (medio<0)": con[con.des < 0], "libro persistente + agresor a favor": con[(con.pers == 1) & (con.agr > 0)],
         "TODO: + 28d": con[(con.pers == 1) & (con.agr > 0) & con.m28],
         "libro persistente, solo banda 0.2%": con[(con.pers == 1) & (con.banda == .2)]}
    ancho = base.copy()                                                          # stop de al menos 0.25 %, como el ejemplo
    ancho["stop"] = np.where(ancho.lado > 0, np.minimum(ancho.stop, ancho.ent * .9975), np.maximum(ancho.stop, ancho.ent * 1.0025))
    c = d.c.values
    j = base.j_ent.values.astype(int)
    trampa = base[(c[np.minimum(j + 30, len(c) - 1)] / base.ent - 1) * base.lado > .003]   # mira el futuro: DEBE ganar
    for costo, et in ((COSTO_KALSHI, "KALSHI REAL 25 pb"), (COSTO_ORLANDO, "EJEMPLO DE ORLANDO 12.5 pb")):
        print(f"\n=== {et}")
        for n, g in G.items():
            print(linea(n, operar(d, g, costo), operar(d, g, costo, espejo=True)))
        a = ancho.assign(pers=con.pers)
        for n, g in {"stop minimo 0.25%": a, "stop min 0.25% + libro + agresor": a[(a.pers == 1) & (a.agr > 0)]}.items():
            print(linea(n, operar(d, g, costo), operar(d, g, costo, espejo=True)))
            print(linea(n + ", sin salidas antic.", operar(d, g, costo, vence=False), operar(d, g, costo, espejo=True, vence=False)))
        print(linea("CONTROL con trampa (mira 30 min)", operar(d, trampa, costo), operar(d, trampa, costo, espejo=True)))
    print("\nMOVIMIENTO BRUTO a favor (pb), sin stop ni objetivo:")
    for n, g in G.items():
        j = g.j_ent.values.astype(int)
        r = [(c[np.minimum(j + h - 1, len(c) - 1)] / g.ent.values - 1) * g.lado.values * 1e4 for h in (5, 15, 30, 60, 240)]
        print(f"{n:38s} n={len(g):5d} " + " ".join(f"{h}m={x.mean():+5.1f}±{x.std()/len(x)**.5:3.1f}" for h, x in zip((5, 15, 30, 60, 240), r)))


if __name__ == "__main__":
    main()
