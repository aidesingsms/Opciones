"""Backtest 0DTE por ticker: 1 contrato que vence EL MISMO DÍA por cada gatillo cerrado del motor (Registro).
Salidas: PARCIAL (vende todo al tocar la parcial; si no la toca, sale cuando cierra el motor o por stop) y AGUANTAR
(vende cuando cierra el motor). Prima con Black-Scholes: IV y spread que guardó el Registro al entrar (o mediana del
ticker), precio real de la acción en velas de 1 min (banco del Lab), strike en la entrada, vence 16:00 del mismo día.
Compra al ask y vende al bid. Supone que hay 0DTE todos los días en todos los tickers (en acciones no siempre es así).
Selección honesta: los tickers se eligen con la 1.ª mitad de los días y se evalúan en la 2.ª (que no se usó para elegir).
Validación: SPY/QQQ contra la cinta real de opciones (backtest_opciones.py, capa 1).
Uso: python3 backtest_0dte.py
"""
import math, os, sqlite3, statistics as st, sys, datetime as D
from zoneinfo import ZoneInfo

os.environ.setdefault("LAB_VELAS", "/opt/opciones/lab/datos/velas")
os.environ.setdefault("NARRADOR_DB", "/opt/opciones/narrador-opciones/datos/narrador_opciones.db")
sys.path.insert(0, "/opt/opciones/lab")
import banco  # noqa: E402

ET = ZoneInfo("America/New_York")
TASA, CIERRE, N_MIN_MITAD = 0.04, 957, 8


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs(S, K, T, iv, call):
    if T <= 0:
        return max(0.0, S - K) if call else max(0.0, K - S)
    d1 = (math.log(S / K) + (TASA + iv * iv / 2) * T) / (iv * math.sqrt(T)); d2 = d1 - iv * math.sqrt(T)
    return S * ncdf(d1) - K * math.exp(-TASA * T) * ncdf(d2) if call else K * math.exp(-TASA * T) * ncdf(-d2) - S * ncdf(-d1)


g = sqlite3.connect("file:/opt/opciones/registro/datos/registro.db?mode=ro", uri=True); g.row_factory = sqlite3.Row
G = [dict(r) for r in g.execute("select * from gatillos where estado='CERRADO' and ts_cierre is not null and entrada is not null "
                                 "and parcial is not null and stop is not null order by ts")]
IVMED = {tk: st.median(v) for tk in {x["ticker"] for x in G} if (v := [x["et_iv"] for x in G if x["ticker"] == tk and x["et_iv"] and x["et_dte"] == 0])}
SPMED = {tk: st.median(v) for tk in {x["ticker"] for x in G} if (v := [x["et_spread_pct"] for x in G if x["ticker"] == tk and x["et_spread_pct"] and x["et_dte"] == 0])}
VEL = {}


def simular(x):
    dia, tk, call = x["ts"][:10], x["ticker"], x["direccion"] == "CALL"
    if tk not in VEL:
        VEL[tk] = {str(k): v for k, v in banco.dias(tk, 1).items()}
    M = VEL[tk].get(dia)
    iv = (x["et_iv"] if x["et_dte"] == 0 else None) or IVMED.get(tk)
    sp = ((x["et_spread_pct"] if x["et_dte"] == 0 else None) or SPMED.get(tk) or 2.0) / 100
    if not M or len([m for m in M if 570 <= m < 960]) < 200 or not iv:
        return None
    K, fin = x["entrada"], D.datetime.fromisoformat(dia + "T16:00:00").replace(tzinfo=ET)
    T = lambda m: max(0.0, (fin - (D.datetime.fromisoformat(dia).replace(tzinfo=ET) + D.timedelta(minutes=m))).total_seconds()) / (365 * 86400)
    prima = lambda S, m: bs(S, K, T(m), iv, call)
    t0 = D.datetime.fromisoformat(x["et_ts"] or x["ts"]).astimezone(ET); m0 = t0.hour * 60 + t0.minute + (0 if x["et_ts"] else 3)
    tc = D.datetime.fromisoformat(x["ts_cierre"]).astimezone(ET); mc = min(CIERRE, tc.hour * 60 + tc.minute)
    if prima(K, m0) < 0.05:
        return None
    paga = prima(K, m0) * (1 + sp / 2)
    vende = lambda S, m: prima(S, m) * (1 - sp / 2)
    bc = M.get(mc) or M[max(k for k in M if k <= mc)]
    hold = (vende(bc[3], mc) - paga) * 100
    par = hold
    for m in range(m0, mc + 1):
        b = M.get(m)
        if not b:
            continue
        if (b[2] <= x["stop"]) if call else (b[1] >= x["stop"]):
            break
        if (b[1] >= x["parcial"]) if call else (b[2] <= x["parcial"]):
            par = (vende(x["parcial"], m) - paga) * 100; break
    return {"id": x["id"], "tk": tk, "dia": dia, "hold": hold, "par": par}


R = [r for x in G if (r := simular(x))]
dias = sorted({r["dia"] for r in R}); mitad = dias[len(dias) // 2]
A, B = [r for r in R if r["dia"] < mitad], [r for r in R if r["dia"] >= mitad]
TKS = sorted({r["tk"] for r in R})
print(f"0DTE · {len(R)} gatillos · {len(dias)} días ({dias[0]} a {dias[-1]}) · 1.ª mitad hasta {mitad} · vender en la parcial vs aguantar\n")
print(f"{'ticker':<7}{'n':>4}{'parcial US$':>13}{'por op.':>9}{'gana':>6}{'1ª mitad':>10}{'2ª mitad':>10}{'aguantar US$':>14}{'IV':>6}{'spread':>8}")
filas = []
for tk in TKS:
    L = [r for r in R if r["tk"] == tk]; a = [r["par"] for r in L if r["dia"] < mitad]; b = [r["par"] for r in L if r["dia"] >= mitad]
    filas.append((sum(r["par"] for r in L), tk, L, a, b))
for tot, tk, L, a, b in sorted(filas, reverse=True):
    print(f"{tk:<7}{len(L):>4}{tot:>+13.0f}{tot / len(L):>+9.1f}{sum(r['par'] > 0 for r in L) / len(L):>6.0%}"
          f"{(st.mean(a) if a else float('nan')):>+10.1f}{(st.mean(b) if b else float('nan')):>+10.1f}{sum(r['hold'] for r in L):>+14.0f}"
          f"{IVMED.get(tk, 0):>6.0%}{SPMED.get(tk, 0):>7.1f}%")
# selección honesta
sel = [tk for tk in TKS if len(v := [r["par"] for r in A if r["tk"] == tk]) >= N_MIN_MITAD and st.mean(v) > 0]
sB = [r["par"] for r in B if r["tk"] in sel]; tB = [r["par"] for r in B]
print(f"\nPrueba hacia adelante: con la 1.ª mitad se eligen los tickers con vender-en-parcial positivo (n ≥ {N_MIN_MITAD}): {', '.join(sel) or 'ninguno'}")
if sel:
    print(f"  en la 2.ª mitad (días no usados para elegir): elegidos {sum(sB):+.0f} US$ en {len(sB)} op. ({st.mean(sB):+.1f} por op.) · "
          f"todos {sum(tB):+.0f} US$ en {len(tB)} op. ({st.mean(tB):+.1f} por op.)")
IDX = {"SPY", "QQQ", "IWM"}
for nom, f in (("índices SPY/QQQ/IWM", lambda r: r["tk"] in IDX), ("acciones", lambda r: r["tk"] not in IDX)):
    L = [r for r in R if f(r)]
    print(f"{nom}: parcial {sum(r['par'] for r in L):+.0f} US$ · aguantar {sum(r['hold'] for r in L):+.0f} US$ · {len(L)} op. · "
          f"mitades parcial {st.mean([r['par'] for r in L if r['dia'] < mitad]):+.1f} / {st.mean([r['par'] for r in L if r['dia'] >= mitad]):+.1f}")
