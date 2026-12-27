"""Complemento de gatillos_vs_radar.py: US$ por contrato con Black-Scholes para los DOS sistemas (misma volatilidad y spread típicos del ticker,
strike más cercano, vencimiento más próximo). Se mide el error del modelo contra las primas reales del simulador. Es una estimación."""
import bisect
import math
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta

import gatillos_vs_radar as V
sys.path.insert(0, "/opt/opciones/radar/app")
import papel  # noqa: E402
E, S, media, ET = V.E, V.S, V.media, V.ET
N = lambda x: .5 * (1 + math.erf(x / math.sqrt(2)))                       # noqa: E731
PASO = {"SPY": 1, "QQQ": 1, "IWM": 1}
ANIO = 365 * 86400


def bs(px, k, seg, iv, call):
    v = iv * math.sqrt(max(seg, 60) / ANIO)
    d1 = math.log(px / k) / v + v / 2
    return px * N(d1) - k * N(d1 - v) if call else k * N(v - d1) - px * N(-d1)


def main():
    ts = lambda s: datetime.fromisoformat(s).timestamp()                  # noqa: E731
    datos = S.cargar()
    TS = {tk: [x[0] for x in v] for tk, v in datos.items()}
    px = lambda tk, t: datos[tk][max(bisect.bisect_right(TS[tk], t - 60) - 1, 0)][4]     # noqa: E731  cierre del último minuto terminado
    reg = V.ro("registro/datos/registro.db")
    iv, sp, venc = defaultdict(list), defaultdict(list), {}
    for tk, dia, i, s, v in reg.execute("SELECT ticker,substr(ts,1,10),et_iv,et_spread_pct,et_vence FROM gatillos WHERE et_iv>0"):
        iv[tk].append(i)
        sp[tk].append(s or 0)
        venc[(tk, dia)] = v
    med = lambda L: sorted(L)[len(L) // 2]                                # noqa: E731
    sim = V.ro("simulador/datos/simulador.db").execute(
        "SELECT dia,tk,lado,modo,contrato,entrada,parcial_prima,cierre_prima,abierta_ts,parcial_ts,cierre_ts,vence,strike FROM posiciones WHERE estado='CERRADA'").fetchall()
    for r in sim:
        venc[(r[1], r[0])] = r[11]
    dias_v = defaultdict(set)
    for (tk, d), v in venc.items():
        dias_v[tk].add(v)

    def usd(tk, lado, t0, t1, dia, k=None, v=None):
        p0, p1 = px(tk, t0), px(tk, t1)
        v = v or venc.get((tk, dia)) or next(((date.fromisoformat(dia) + timedelta(days=q)).isoformat() for q in range(5) if tk in PASO or (date.fromisoformat(dia) + timedelta(days=q)).isoformat() in dias_v[tk]
                                              or (date.fromisoformat(dia) + timedelta(days=q)).weekday() == 4))
        k = k or round(p0 / PASO.get(tk, 2.5)) * PASO.get(tk, 2.5)
        fin = datetime.fromisoformat(v + "T16:00").replace(tzinfo=ET).timestamp()
        m, call = med(sp[tk]) / 200, lado == "CALL"
        a, b = bs(p0, k, fin - t0, med(iv[tk]), call) * (1 + m), bs(p1, k, fin - t1, med(iv[tk]), call) * (1 - m)
        return (b - a) * 100 - V.COMISION, a * 100

    Gm, Gp, cal = [], [], []
    for dia, tk, lado, modo, _, ent, parc, cie, a, p, c, v, k in sim:
        u, up = usd(tk, lado, ts(a), ts(c), dia, k, v), usd(tk, lado, ts(a), ts(p or c), dia, k, v)
        cal.append(((cie - ent) * 100 - V.COMISION, u[0], ((parc if parc is not None else cie) - ent) * 100 - V.COMISION, up[0], ent * 100, u[1]))
        Gm.append((dia, u[0]))
        Gp.append((dia, up[0]))
    c = [media([x[i] for x in cal]) for i in range(6)]
    print(f"Error del modelo en {len(cal)} gatillos: salida motor real {c[0]:+.1f} / modelo {c[1]:+.1f} · parcial real {c[2]:+.1f} / modelo {c[3]:+.1f} · prima real {c[4]:.0f} / modelo {c[5]:.0f}")
    F, X, conf = S.preparar()
    base = {(r["tk"], r["t"]): r for r in E.elegir(F, list(E.BASE.values()))}
    R = []
    for tk, x in X.items():
        for s in E.R.calcular(x["B"], conf, 9e9)[0]:
            r = base.get((tk, s["t_ign"]))
            if not r or s["estado"] != "CONFIRMADA" or s["dia"] < "2026-11-13":
                continue
            m1 = [q for q in datos[tk][bisect.bisect_left(TS[tk], s["t_conf"]):][:60]]
            s["tk"] = tk
            E.R.seguir(s, x["B"], m1, conf, 9e9)
            p, t0 = papel.salida(s, m1, 9e9), s["t_conf"] + 180
            R.append((s["dia"], tk, s["lado"], usd(tk, s["lado"], t0, s["t_fin"], s["dia"]), usd(tk, s["lado"], t0, p["t"], s["dia"]), (r["f"].get("usado") or 0) >= .5))
    G = [r for r in reg.execute("SELECT substr(ts,1,10),ticker,direccion,ts,ts_parcial,ts_cierre FROM gatillos WHERE r_final IS NOT NULL AND ts_cierre IS NOT NULL") if r[1] in datos]
    g_m, g_p = [], []
    for dia, tk, lado, a, p, c_ in G:
        t0, t1 = ts(a) + 180, ts(c_)
        fin = datetime.fromisoformat(dia + "T16:00").replace(tzinfo=ET).timestamp()
        g_m.append((dia, usd(tk, lado, t0, max(min(t1, fin), t0 + 60), dia)[0]))
        g_p.append((dia, usd(tk, lado, t0, max(min(ts(p) if p else t1, fin), t0 + 60), dia)[0]))
    for t, d in (("Desde el 13-nov", "2026-11-13"), ("Desde el 14-dic (motor actual)", "2026-12-14")):
        print("\n" + t + " · US$ por contrato, MODELO para los dos")
        q = lambda L: [x for x in L if x[0] >= d]                         # noqa: E731
        V.fila("  Gatillos, salida del motor", q(g_m), "", 1)
        V.fila("  Gatillos, venta en la parcial", q(g_p), "", 1)
        V.fila("  Radar de hoy", q([(x[0], x[3][0]) for x in R]), "", 1)
        V.fila("  Radar versión nueva", q([(x[0], x[4][0]) for x in R if x[5]]), "", 1)
        print(f"  Prima media del radar: US${media([x[3][1] for x in R if x[0] >= d]):.0f}")


if __name__ == "__main__":
    main()
