"""0DTE vs 1DTE con las mismas entradas y la misma salida (venta en la parcial; si no la toca, cuando cierra el motor), mismo día.
1DTE = contrato que vence el día hábil siguiente, strike en la entrada. Prima con Black-Scholes: IV y spread que guardó el
Registro cuando el contrato del motor era de ese mismo vencimiento; si no, la mediana del ticker para ese vencimiento.
Grupos: motor anterior (todos), regla nueva (filtro A+B + stop < 2.5 ATR) y regla nueva + nada después de las 15:30.
Uso: python3 backtest_1dte.py
"""
import contextlib, io, statistics as st, datetime as D

with contextlib.redirect_stdout(io.StringIO()):
    import backtest_0dte_corte as C
    import diagnostico_gatillos as Dg

B, ET = C.B, C.ET
med = lambda xs: st.median(xs) if xs else None
IV = {(tk, d): med([x["et_iv"] for x in B.G if x["ticker"] == tk and x["et_iv"] and x["et_dte"] == d]) for tk in {x["ticker"] for x in B.G} for d in (0, 1)}
SP = {(tk, d): med([x["et_spread_pct"] for x in B.G if x["ticker"] == tk and x["et_spread_pct"] and x["et_dte"] == d]) for tk in {x["ticker"] for x in B.G} for d in (0, 1)}


def vence(dia, dte):
    d = D.date.fromisoformat(dia)
    for _ in range(dte):
        d += D.timedelta(days=1)
        while d.weekday() >= 5:
            d += D.timedelta(days=1)
    return D.datetime(d.year, d.month, d.day, 16, tzinfo=ET)


def simular(x, dte):
    dia, tk, call = x["ts"][:10], x["ticker"], x["direccion"] == "CALL"
    M = C.B.VEL.get(tk, {}).get(dia) if tk in C.B.VEL else None
    if M is None:
        C.B.VEL[tk] = {str(k): v for k, v in B.banco.dias(tk, 1).items()}; M = C.B.VEL[tk].get(dia)
    iv = (x["et_iv"] if x["et_dte"] == dte else None) or IV.get((tk, dte)) or IV.get((tk, 0))
    sp = ((x["et_spread_pct"] if x["et_dte"] == dte else None) or SP.get((tk, dte)) or SP.get((tk, 0)) or 2.0) / 100
    if not M or len([m for m in M if 570 <= m < 960]) < 200 or not iv:
        return None
    K, fin, d0 = x["entrada"], vence(dia, dte), D.datetime.fromisoformat(dia).replace(tzinfo=ET)
    prima = lambda S, m: B.bs(S, K, max(0.0, (fin - (d0 + D.timedelta(minutes=m))).total_seconds()) / (365 * 86400), iv, call)
    t0 = D.datetime.fromisoformat(x["et_ts"] or x["ts"]).astimezone(ET); m0 = t0.hour * 60 + t0.minute + (0 if x["et_ts"] else 3)
    tc = D.datetime.fromisoformat(x["ts_cierre"]).astimezone(ET); mc = min(C.CIERRE, tc.hour * 60 + tc.minute)
    if prima(K, m0) < 0.05 or mc <= m0:
        return None
    paga = prima(K, m0) * (1 + sp / 2); vende = lambda S, m: prima(S, m) * (1 - sp / 2)
    bc = M.get(mc) or M[max(k for k in M if k <= mc)]
    r = (vende(bc[3], mc) - paga) * 100
    for m in range(m0, mc + 1):
        b = M.get(m)
        if not b:
            continue
        if (b[2] <= x["stop"]) if call else (b[1] >= x["stop"]):
            break
        if (b[1] >= x["parcial"]) if call else (b[2] <= x["parcial"]):
            r = (vende(x["parcial"], m) - paga) * 100; break
    return {"id": x["id"], "dia": dia, "m0": m0, "r": r, "costo": paga * 100}


feat = {o["id"]: o for o in Dg.OPS} if Dg.OPS and "id" in Dg.OPS[0] else {}
if not feat:   # diagnostico_gatillos no guarda el id: se empareja por orden
    ids = [x["id"] for x in B.G if C.simular(x)]
    feat = dict(zip(ids, Dg.OPS))
regla = lambda o: o["conv"] != "ALTA" and (o["volx"] or 0) < 1.5 and o["ruta"] != "ruptura-regimen" and (o["score"] or 0) < 75 \
    and o["parcial_atr"] is not None and o["parcial_atr"] < 1.5 and o["stop_atr"] is not None and o["stop_atr"] < 2.5
R = {d: {x["id"]: r for x in B.G if (r := simular(x, d))} for d in (0, 1)}
ids = sorted(set(R[0]) & set(R[1]) & set(feat))
dias = sorted({R[0][i]["dia"] for i in ids}); MITAD = dias[len(dias) // 2]
print(f"0DTE vs 1DTE · mismas {len(ids)} entradas · {len(dias)} días · venta en la parcial, mismo día · modelo Black-Scholes\n")
print(f"{'grupo':<44}{'n':>5} │ {'0DTE $/trade':>12}{'total':>9}{'mitades':>15} │ {'1DTE $/trade':>12}{'total':>9}{'mitades':>15}{'prima 1DTE':>12}")
for nom, f in (("Motor anterior (todos)", lambda i: True), ("Regla nueva (A+B + stop < 2.5 ATR)", lambda i: regla(feat[i])),
               ("Regla nueva + nada después de 15:30", lambda i: regla(feat[i]) and R[0][i]["m0"] < 930),
               ("Todos + nada después de 15:30", lambda i: R[0][i]["m0"] < 930)):
    L = [i for i in ids if f(i)]
    out = f"{nom:<44}{len(L):>5} │"
    for d in (0, 1):
        v = [R[d][i]["r"] for i in L]; a = [R[d][i]["r"] for i in L if R[d][i]["dia"] < MITAD]; b = [R[d][i]["r"] for i in L if R[d][i]["dia"] >= MITAD]
        out += f" {st.mean(v):>+12.1f}{sum(v):>+9,.0f}{st.mean(a):>+7.1f}/{st.mean(b):>+6.1f}" + (" │" if d == 0 else "")
    out += f"{st.mean(R[1][i]['costo'] for i in L):>11,.0f}$"
    print(out)
print("\nprima 1DTE = costo medio de 1 contrato (para comparar: 0DTE " + f"{st.mean(R[0][i]['costo'] for i in ids):,.0f}$)")
