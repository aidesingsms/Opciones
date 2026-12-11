"""Vender TODO en la parcial y RE-ENTRAR si el precio se devuelve (gatillos reales del Registro, 1 contrato).
Contrato como opera Orlando: vence el día hábil SIGUIENTE (1 DTE), strike en la entrada; salida siempre el mismo día.
Prima con Black-Scholes (IV de la entrada que guardó el Registro, o la mediana del ticker) y precio real de la acción
(velas de 1 min del banco del Lab). Compra al ask y vende al bid (spread de la entrada, o mediana del ticker).

Por cada gatillo que toca la parcial:
  1.ª operación  compra en la entrada del motor, vende todo al tocar la parcial
  re-entrada X   después de la parcial sigue el máximo; si el precio devuelve X % de lo recorrido (entrada → máximo),
                 compra otra vez; objetivo = volver al máximo; stop = la entrada original; salida 15:57 como tarde.
                 Una sola re-entrada por gatillo, y solo hasta las 15:00.
Comparación: "solo parcial" (sin re-entrada) y "aguantar hasta que cierra el motor".
Si una vela de 1 min toca stop y objetivo, cuenta stop. Uso: python3 reentrada_parcial.py
"""
import math, os, sqlite3, statistics as st, sys, datetime as D
from zoneinfo import ZoneInfo

os.environ.setdefault("LAB_VELAS", "/opt/opciones/lab/datos/velas")
os.environ.setdefault("NARRADOR_DB", "/opt/opciones/narrador-opciones/datos/narrador_opciones.db")
sys.path.insert(0, "/opt/opciones/lab")
import banco  # noqa: E402

ET = ZoneInfo("America/New_York")
TASA, ULTIMA_REENTRADA, CIERRE = 0.04, 900, 957
XS = (0.25, 0.382, 0.5, 0.618)


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs(S, K, T, iv, call):
    if T <= 0:
        return max(0.0, S - K) if call else max(0.0, K - S)
    d1 = (math.log(S / K) + (TASA + iv * iv / 2) * T) / (iv * math.sqrt(T)); d2 = d1 - iv * math.sqrt(T)
    return S * ncdf(d1) - K * math.exp(-TASA * T) * ncdf(d2) if call else K * math.exp(-TASA * T) * ncdf(-d2) - S * ncdf(-d1)


def vence_1dte(dia):
    d = D.date.fromisoformat(dia) + D.timedelta(days=1)
    while d.weekday() >= 5:
        d += D.timedelta(days=1)
    return D.datetime(d.year, d.month, d.day, 16, tzinfo=ET)


g = sqlite3.connect("file:/opt/opciones/registro/datos/registro.db?mode=ro", uri=True); g.row_factory = sqlite3.Row
G = [dict(r) for r in g.execute("select * from gatillos where estado='CERRADO' and ts_cierre is not null and entrada is not null and parcial is not null order by ts")]
IVMED = {tk: st.median(v) for tk in {x["ticker"] for x in G} if (v := [x["et_iv"] for x in G if x["ticker"] == tk and x["et_iv"]])}
SPMED = {tk: st.median(v) for tk in {x["ticker"] for x in G} if (v := [x["et_spread_pct"] for x in G if x["ticker"] == tk and x["et_spread_pct"]])}
DIAS = {}


def velas(tk, dia):
    if tk not in DIAS:
        DIAS[tk] = {str(k): v for k, v in banco.dias(tk, 1).items()}
    return DIAS[tk].get(dia)


def simular(x, OBJ="pico", STOP="entrada"):
    dia, tk, call = x["ts"][:10], x["ticker"], x["direccion"] == "CALL"
    M = velas(tk, dia)
    if not M or len([m for m in M if 570 <= m < 960]) < 200:
        return None
    iv = x["et_iv"] or IVMED.get(tk); sp = (x["et_spread_pct"] or SPMED.get(tk) or 1.5) / 100
    if not iv:
        return None
    K, venc, sgn = x["entrada"], vence_1dte(dia), 1 if call else -1
    t_de = lambda m: D.datetime.fromisoformat(dia).replace(tzinfo=ET) + D.timedelta(minutes=m)
    prima = lambda S, m: bs(S, K, max(0.0, (venc - t_de(m)).total_seconds()) / (365 * 86400), iv, call)
    compra = lambda S, m: prima(S, m) * (1 + sp / 2); vende = lambda S, m: prima(S, m) * (1 - sp / 2)
    t_act = D.datetime.fromisoformat(x["et_ts"] or x["ts"]).astimezone(ET)
    m0 = t_act.hour * 60 + t_act.minute + (0 if x["et_ts"] else 3)
    tc = D.datetime.fromisoformat(x["ts_cierre"]).astimezone(ET); mc = min(CIERRE, tc.hour * 60 + tc.minute)
    e, P, S0 = x["entrada"], x["parcial"], x["stop"]
    if prima(e, m0) < 0.05:
        return None
    paga = compra(e, m0)
    # aguantar: vende cuando cierra el motor (precio de cierre de ese minuto)
    bc = M.get(mc) or M.get(max(k for k in M if k <= mc), (0, 0, 0, e))
    hold = (vende(bc[3], mc) - paga) * 100
    # 1.ª operación: ¿toca la parcial antes del stop y antes de que cierre el motor?
    mp = None
    for m in range(m0, mc + 1):
        b = M.get(m)
        if not b:
            continue
        if (b[2] <= S0) if call else (b[1] >= S0):
            break
        if (b[1] >= P) if call else (b[2] <= P):
            mp = m; break
    if mp is None:
        return {"tk": tk, "dia": dia, "toca": False, "hold": hold, "parcial": hold, **{X: hold for X in XS}, "reent": {}}
    leg1 = (vende(P, mp) - paga) * 100
    out = {"tk": tk, "dia": dia, "toca": True, "hold": hold, "parcial": leg1, "reent": {}}
    for X in XS:
        pico, total, dentro = P, leg1, None
        for m in range(mp + 1, CIERRE + 1):
            b = M.get(m)
            if not b:
                continue
            if dentro is None:
                pico = max(pico, b[1]) if call else min(pico, b[2])
                nivel = pico - sgn * X * abs(pico - e)
                if m <= ULTIMA_REENTRADA and ((b[2] <= nivel) if call else (b[1] >= nivel)):
                    if (b[2] <= e) if call else (b[1] >= e):        # en la misma vela ya cayó a la entrada: no re-entra
                        break
                    obj_ = pico if OBJ == "pico" else (x["final"] if x["final"] and sgn * (x["final"] - pico) > 0 else pico)
                    stp = e if STOP == "entrada" else (nivel + e) / 2
                    dentro = (m, nivel, obj_, compra(nivel, m), stp)
                continue
            _, niv, obj, costo, stp = dentro
            if (b[2] <= stp) if call else (b[1] >= stp):
                total += (vende(stp, m) - costo) * 100; out["reent"][X] = "stop"; dentro = "fin"; break
            if (b[1] >= obj) if call else (b[2] <= obj):
                total += (vende(obj, m) - costo) * 100; out["reent"][X] = "objetivo"; dentro = "fin"; break
        if isinstance(dentro, tuple):                                # sigue abierta a las 15:57
            ult = M.get(CIERRE) or M[max(k for k in M if k <= CIERRE)]
            total += (vende(ult[3], CIERRE) - dentro[3]) * 100; out["reent"][X] = "tiempo"
        out[X] = total
    return out


VAR = os.environ.get("VAR", "pico,entrada").split(",")
R = [r for x in G if (r := simular(x, *VAR))]
T = [r for r in R if r["toca"]]
dias = sorted({r["dia"] for r in R}); mitad = dias[len(dias) // 2]
print(f"Re-entrada: objetivo = {'máximo anterior' if VAR[0] == 'pico' else 'final del motor'} · stop = {'entrada original' if VAR[1] == 'entrada' else 'mitad entre re-entrada y entrada'}")
print(f"{len(R)} gatillos con velas ({dias[0]} a {dias[-1]}, {len(dias)} días) · {len(T)} tocaron la parcial · contrato 1 DTE, strike en la entrada\n")
print(f"{'estrategia (1 contrato)':<40}{'total US$':>11}{'por gatillo':>13}{'1ª mitad':>10}{'2ª mitad':>10}{'re-entradas':>13}")
filas = [("aguantar hasta que cierra el motor", "hold"), ("vender todo en la parcial (sin volver)", "parcial")] + \
        [(f"parcial + re-entrada si devuelve {X:.0%}", X) for X in XS]
for txt, k in filas:
    v = [r[k] for r in R]; a = [r[k] for r in R if r["dia"] < mitad]; b = [r[k] for r in R if r["dia"] >= mitad]
    re = [r["reent"][k] for r in T if k in r["reent"]] if isinstance(k, float) else []
    rtxt = f"{len(re)} ({sum(1 for z in re if z == 'objetivo')} ✓ {sum(1 for z in re if z == 'stop')} ✗ {sum(1 for z in re if z == 'tiempo')} ⏱)" if re else ""
    print(f"{txt:<40}{sum(v):>+11.0f}{st.mean(v):>+13.1f}{st.mean(a):>+10.1f}{st.mean(b):>+10.1f}{rtxt:>13}")
print("\nSolo los que tocaron la parcial:")
for txt, k in filas:
    print(f"  {txt:<40}{sum(r[k] for r in T):>+9.0f} US$")
