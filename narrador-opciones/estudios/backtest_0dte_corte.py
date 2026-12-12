"""0DTE con salida en la PARCIAL y hora límite de entrada (1 contrato por gatillo, todos los tickers).
Mismo modelo que backtest_0dte.py (Black-Scholes con IV/spread del Registro, acción real en velas de 1 min, compra ask /
vende bid, vence 16:00 del mismo día). Salida: al tocar la parcial; si no la toca, cuando cierra el motor (stop/tiempo).
Capital: prima pagada × 100 mientras la posición está abierta; por día se mide el máximo comprometido a la vez y cuántas
posiciones simultáneas hubo (suponiendo que el dinero de una venta se reusa el mismo día) y el total de primas del día
(lo que pediría una cuenta de efectivo, sin reusar).
Uso: python3 backtest_0dte_corte.py
"""
import contextlib, io, statistics as st, datetime as D

with contextlib.redirect_stdout(io.StringIO()):
    import backtest_0dte as B          # reutiliza datos, modelo y velas (no imprime)

ET, CIERRE = B.ET, B.CIERRE


def simular(x):
    dia, tk, call = x["ts"][:10], x["ticker"], x["direccion"] == "CALL"
    if tk not in B.VEL:
        B.VEL[tk] = {str(k): v for k, v in B.banco.dias(tk, 1).items()}
    M = B.VEL[tk].get(dia)
    iv = (x["et_iv"] if x["et_dte"] == 0 else None) or B.IVMED.get(tk)
    sp = ((x["et_spread_pct"] if x["et_dte"] == 0 else None) or B.SPMED.get(tk) or 2.0) / 100
    if not M or len([m for m in M if 570 <= m < 960]) < 200 or not iv:
        return None
    K, fin = x["entrada"], D.datetime.fromisoformat(dia + "T16:00:00").replace(tzinfo=ET)
    T = lambda m: max(0.0, (fin - (D.datetime.fromisoformat(dia).replace(tzinfo=ET) + D.timedelta(minutes=m))).total_seconds()) / (365 * 86400)
    prima = lambda S, m: B.bs(S, K, T(m), iv, call)
    t0 = D.datetime.fromisoformat(x["et_ts"] or x["ts"]).astimezone(ET); m0 = t0.hour * 60 + t0.minute + (0 if x["et_ts"] else 3)
    tc = D.datetime.fromisoformat(x["ts_cierre"]).astimezone(ET); mc = min(CIERRE, tc.hour * 60 + tc.minute)
    if prima(K, m0) < 0.05 or mc <= m0:
        return None
    paga = prima(K, m0) * (1 + sp / 2)
    vende = lambda S, m: prima(S, m) * (1 - sp / 2)
    bc = M.get(mc) or M[max(k for k in M if k <= mc)]
    r, msal, toca = (vende(bc[3], mc) - paga) * 100, mc, False
    for m in range(m0, mc + 1):
        b = M.get(m)
        if not b:
            continue
        if (b[2] <= x["stop"]) if call else (b[1] >= x["stop"]):
            break
        if (b[1] >= x["parcial"]) if call else (b[2] <= x["parcial"]):
            r, msal, toca = (vende(x["parcial"], m) - paga) * 100, m, True; break
    return {"tk": tk, "dia": dia, "m0": m0, "msal": msal, "costo": paga * 100, "r": r, "toca": toca}


R = [r for x in B.G if (r := simular(x))]
hm = lambda m: f"{m // 60}:{m % 60:02d}"


def capital_dia(L):
    ev = sorted([(o["m0"], 1, o["costo"]) for o in L] + [(o["msal"], -1, o["costo"]) for o in L], key=lambda e: (e[0], e[1]))
    n = c = mn = mc = 0
    for _, k, v in ev:
        n += k; c += k * v; mn = max(mn, n); mc = max(mc, c)
    return mc, mn


def informe(nombre, L):
    dias = sorted({o["dia"] for o in L}); mitad = dias[len(dias) // 2]
    por = {d: [o for o in L if o["dia"] == d] for d in dias}
    cap = {d: capital_dia(v) for d, v in por.items()}
    gan = {d: sum(o["r"] for o in v) for d, v in por.items()}
    tot = sum(gan.values()); pico = max(c for c, _ in cap.values()); pico_med = st.median(c for c, _ in cap.values())
    a = [o["r"] for o in L if o["dia"] < mitad]; b = [o["r"] for o in L if o["dia"] >= mitad]
    print(f"\n=== {nombre} · {len(L)} trades en {len(dias)} días · tocan parcial {sum(o['toca'] for o in L) / len(L):.0%} ===")
    print(f"  ganancia total {tot:+,.0f} US$ · por trade {tot / len(L):+.1f} · por día {tot / len(dias):+,.0f} · días positivos {sum(g > 0 for g in gan.values())} de {len(dias)}")
    print(f"  1ª mitad {st.mean(a):+.1f} por trade · 2ª mitad {st.mean(b):+.1f} por trade")
    print(f"  capital a la vez: máximo {pico:,.0f} US$ · mediana por día {pico_med:,.0f} · posiciones a la vez: máx {max(n for _, n in cap.values())}"
          f" · mediana {st.median(n for _, n in cap.values()):.0f}")
    print(f"  primas pagadas por día (cuenta de efectivo, sin reusar): mediana {st.median(sum(o['costo'] for o in v) for v in por.values()):,.0f} · "
          f"máximo {max(sum(o['costo'] for o in v) for v in por.values()):,.0f} US$ · trades por día: mediana {st.median(len(v) for v in por.values()):.0f}")
    print(f"  rendimiento sobre el capital máximo: {tot / pico:+.0%} en {len(dias)} días · peor día {min(gan.values()):+,.0f} · mejor día {max(gan.values()):+,.0f}")
    return gan, cap


if __name__ == "__main__":
    print("0DTE · salida en la PARCIAL · 1 contrato por gatillo · modelo Black-Scholes validado con la cinta real de SPY/QQQ")
    g12, c12 = informe("Entradas hasta las 12:30", [o for o in R if o["m0"] <= 750])
    informe("Entradas hasta las 15:30", [o for o in R if o["m0"] <= 930])
    informe("Todo el día", R)
    informe("Entradas desde las 12:31 (lo que se deja fuera)", [o for o in R if o["m0"] > 750])
    IDX = {"SPY", "QQQ", "IWM"}
    informe("Hasta las 12:30 · solo SPY, QQQ, IWM", [o for o in R if o["m0"] <= 750 and o["tk"] in IDX])
    print("\nDía por día (entradas hasta las 12:30): ganancia · capital máximo a la vez · posiciones a la vez")
    for d in sorted(g12):
        print(f"  {d}  {g12[d]:>+8,.0f} US$ · {c12[d][0]:>6,.0f} US$ · {c12[d][1]}")
    print("\nPor ticker (hasta las 12:30):")
    L = [o for o in R if o["m0"] <= 750]
    for tk in sorted({o["tk"] for o in L}, key=lambda t: -sum(o["r"] for o in L if o["tk"] == t)):
        v = [o["r"] for o in L if o["tk"] == tk]
        print(f"  {tk:<6} n={len(v):>3} {sum(v):>+8,.0f} US$ · gana {sum(x > 0 for x in v) / len(v):.0%}")
