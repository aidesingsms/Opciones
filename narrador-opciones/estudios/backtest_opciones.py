"""Backtest del simulador: 1 contrato de opciones por cada gatillo cerrado del motor (Registro), dos formas de salir:
  MOTOR    vende cuando el motor cerró el gatillo (ts_cierre)
  PARCIAL  vende todo cuando el motor marcó la parcial (ts_parcial); si no la tocó, igual que MOTOR
Contrato: el que eligió el motor al entrar (et_contrato, desde el 2-dic); antes, 0DTE con el strike más cercano.

Capa 1 · PRECIOS REALES: SPY y QQQ desde el 25-nov, con la cinta de opciones (cadena.db: cada operación del contrato).
         Precio en un momento = mediana de las operaciones del contrato en los 2 minutos siguientes (o anteriores).
Capa 2 · PRECIOS ESTIMADOS: todos los tickers desde el 2-dic. Prima de entrada = bid/ask reales que guardó el Registro;
         después, Black-Scholes con la IV de la entrada y el precio real de la acción (Vigía, cada 15 s), escalado para
         coincidir con la prima real de entrada. Se valida contra la capa 1.
Costo: se compra al ask y se vende al bid (spread de la entrada). Resultados en US$ por contrato (×100).
Todo en solo lectura. Uso: python3 backtest_opciones.py
"""
import math, sqlite3, statistics as st, datetime as D
from bisect import bisect_left
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
RO = lambda p: sqlite3.connect(f"file:{p}?mode=ro&immutable=1", uri=True)
REG, CAD, BOT = "/opt/opciones/registro/datos/registro.db", "/opt/opciones/cadena/datos/cadena.db", "/opt/opciones/bot/datos/bot.db"
TASA, SPREAD_DEF = 0.04, 1.5      # tasa libre de riesgo; spread % si el gatillo no guardó bid/ask (SPY/QQQ antes del 2-dic)


def t_et(s):
    return D.datetime.fromisoformat(s).astimezone(ET) if s else None


def simbolo(tk, lado, vence, k):
    return f"{tk}{vence[2:4]}{vence[5:7]}{vence[8:10]}{'C' if lado == 'CALL' else 'P'}{int(round(k * 1000)):08d}"


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs(S, K, T, iv, call):
    if T <= 0 or iv <= 0:
        return max(0.0, S - K) if call else max(0.0, K - S)
    d1 = (math.log(S / K) + (TASA + iv * iv / 2) * T) / (iv * math.sqrt(T)); d2 = d1 - iv * math.sqrt(T)
    return S * ncdf(d1) - K * math.exp(-TASA * T) * ncdf(d2) if call else K * math.exp(-TASA * T) * ncdf(-d2) - S * ncdf(-d1)


def anos(t, vence):
    fin = D.datetime.fromisoformat(vence + "T16:00:00").replace(tzinfo=ET)
    return max(0.0, (fin - t).total_seconds()) / (365 * 86400)


# ---------------------------------------------------------------- gatillos
g = RO(REG); g.row_factory = sqlite3.Row
G = [dict(r) for r in g.execute("""select id, ts, ticker, direccion, entrada, ts_parcial, ts_cierre, r_final, et_ts, et_strike, et_vence,
                                     et_bid, et_ask, et_mid, et_iv, et_spread_pct from gatillos
                                     where estado='CERRADO' and ts_cierre is not null and entrada is not null order by ts""")]
for x in G:
    x["t_ent"] = t_et(x["et_ts"]) or (t_et(x["ts"]) + D.timedelta(minutes=3))
    x["t_par"], x["t_fin"] = t_et(x["ts_parcial"]), t_et(x["ts_cierre"])
    x["dia"] = x["ts"][:10]
    if x["et_strike"] and x["et_vence"]:
        x["sym"] = simbolo(x["ticker"], x["direccion"], x["et_vence"], x["et_strike"])
    elif x["ticker"] in ("SPY", "QQQ"):
        x["sym"] = simbolo(x["ticker"], x["direccion"], x["dia"], round(x["entrada"]))
    else:
        x["sym"] = None


# ---------------------------------------------------------------- capa 1: cinta real
def capa1():
    c = RO(CAD); out = []
    L = [x for x in G if x["ticker"] in ("SPY", "QQQ") and x["dia"] >= "2026-11-25" and x["sym"]]
    for x in L:
        a = int((x["t_ent"] - D.timedelta(minutes=3)).timestamp() * 1000); b = int((x["t_fin"] + D.timedelta(minutes=3)).timestamp() * 1000)
        T = [(ts, p) for ts, p in c.execute("select ts, precio from cinta where ticker=? and ts between ? and ? and symbol=? order by ts",
                                              (x["ticker"], a, b, x["sym"])) if p and p > 0]
        if len(T) < 5:
            continue
        tss = [t for t, _ in T]

        def px(t):
            ms = int(t.timestamp() * 1000); i = bisect_left(tss, ms)
            sig = [p for ts, p in T[i:i + 40] if ts - ms <= 120000]
            ant = [p for ts, p in T[max(0, i - 40):i] if ms - ts <= 120000]
            v = sig or ant
            return st.median(v[:8] if sig else v[-8:]) if v else None
        e = px(x["t_ent"]); f = px(x["t_fin"]); p = px(x["t_par"]) if x["t_par"] else f
        if not e or f is None or p is None:
            continue
        sp = (x["et_ask"] - x["et_bid"]) if x["et_ask"] and x["et_bid"] else e * SPREAD_DEF / 100
        out.append(dict(x, e=e, f=f, p=p, sp=sp, motor=(f - e - sp) * 100, parcial=(p - e - sp) * 100))
    return out


# ---------------------------------------------------------------- capa 2: modelo (Black-Scholes) con precios reales de la acción
def capa2():
    b = RO(BOT); out = []; cache = {}
    for x in G:
        if not (x["et_iv"] and x["et_mid"] and x["et_bid"] is not None and x["et_ask"] and x["et_strike"] and x["et_vence"]):
            continue
        tk = x["ticker"]
        if (tk, x["dia"]) not in cache:
            d0 = D.datetime.fromisoformat(x["dia"] + "T09:00:00").replace(tzinfo=ET)
            R = b.execute("select ts, precio from precios where ticker=? and ts between ? and ? order by ts",
                          (tk, int(d0.timestamp() * 1000), int((d0 + D.timedelta(hours=8)).timestamp() * 1000))).fetchall()
            cache[(tk, x["dia"])] = R
        R = cache[(tk, x["dia"])]
        if len(R) < 50:
            continue
        tss = [t for t, _ in R]

        def S(t):
            i = bisect_left(tss, int(t.timestamp() * 1000)); i = min(max(i, 1), len(R)) - 1
            return R[i][1] if abs(R[i][0] - t.timestamp() * 1000) < 120000 else None
        call, K, iv = x["direccion"] == "CALL", x["et_strike"], x["et_iv"]
        s0 = S(x["t_ent"]) or x["entrada"]
        base = bs(s0, K, anos(x["t_ent"], x["et_vence"]), iv, call)
        if base < 0.02:
            continue
        esc = x["et_mid"] / base
        mid = lambda t: (bs(S(t), K, anos(t, x["et_vence"]), iv, call) * esc) if S(t) else None
        mf = mid(x["t_fin"]); mp = mid(x["t_par"]) if x["t_par"] else mf
        if mf is None or mp is None:
            continue
        half = lambda v: v * (x["et_spread_pct"] or SPREAD_DEF) / 200        # se vende al bid ≈ medio − medio spread
        out.append(dict(x, e=x["et_ask"], mf=mf, mp=mp, motor=(mf - half(mf) - x["et_ask"]) * 100, parcial=(mp - half(mp) - x["et_ask"]) * 100))
    return out


# ---------------------------------------------------------------- informe
def tabla(nombre, L):
    if not L:
        print(f"\n{nombre}: sin datos"); return
    dias = sorted({x["dia"] for x in L}); mitad = dias[len(dias) // 2]
    toc = [x for x in L if x["t_par"]]
    print(f"\n=== {nombre} · {len(L)} gatillos · {len(dias)} días ({dias[0]} a {dias[-1]}) · {len(toc)} tocaron la parcial ===")
    print(f"  {'salida':<26}{'total US$':>11}{'por gatillo':>13}{'ganadoras':>11}{'1ª mitad':>10}{'2ª mitad':>10}")
    for k, txt in (("motor", "vende cuando cierra motor"), ("parcial", "vende todo en la parcial")):
        v = [x[k] for x in L]
        m1 = [x[k] for x in L if x["dia"] < mitad]; m2 = [x[k] for x in L if x["dia"] >= mitad]
        print(f"  {txt:<26}{sum(v):>+11.0f}{st.mean(v):>+13.1f}{sum(1 for a in v if a > 0) / len(v):>11.0%}{st.mean(m1) if m1 else 0:>+10.1f}{st.mean(m2) if m2 else 0:>+10.1f}")
    if toc:
        a, p = sum(x["motor"] for x in toc), sum(x["parcial"] for x in toc)
        mejor = sum(1 for x in toc if x["parcial"] > x["motor"])
        print(f"  solo los que tocaron la parcial: aguantar {a:+.0f} US$ · salir en la parcial {p:+.0f} US$ · "
              f"la parcial fue mejor en {mejor} de {len(toc)}")
    por = {}
    for x in L:
        por.setdefault(x["ticker"], []).append(x)
    print("  por ticker (motor / parcial, US$):", " · ".join(f"{tk} {sum(x['motor'] for x in v):+.0f}/{sum(x['parcial'] for x in v):+.0f} (n={len(v)})"
                                                  for tk, v in sorted(por.items(), key=lambda kv: -len(kv[1]))))


if __name__ == "__main__":
    c1, c2 = capa1(), capa2()
    tabla("CAPA 1 · PRECIOS REALES DE LA CINTA (SPY, QQQ)", c1)
    tabla("CAPA 2 · PRECIOS ESTIMADOS (Black-Scholes + acción real), todos los tickers", c2)
    # validación del modelo contra la cinta
    m2 = {x["id"]: x for x in c2}; V = [(x, m2[x["id"]]) for x in c1 if x["id"] in m2]
    if V:
        err = [abs(b["mf"] - a["f"]) / a["f"] for a, b in V if a["f"] > 0.05]
        print(f"\nValidación del modelo con {len(V)} gatillos de SPY/QQQ: error medio en la prima de salida {st.mean(err):.0%} · "
              f"motor real {sum(a['motor'] for a, _ in V):+.0f} vs modelo {sum(b['motor'] for _, b in V):+.0f} US$ · "
              f"parcial real {sum(a['parcial'] for a, _ in V):+.0f} vs modelo {sum(b['parcial'] for _, b in V):+.0f} US$")
