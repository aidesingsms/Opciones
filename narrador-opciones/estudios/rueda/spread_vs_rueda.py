"""Spread de crédito de PUT contra la rueda en TQQQ, mismos años y mismos costos. Reglas fijadas antes de ver resultados (23-dic-2026).

Vende PUT delta 0.25 y toma otro PUT `ancho` (% del precio) más abajo. Cierra al 50 % de lo cobrado; si no, al vencer.
La IV sube al bajar el strike (medido en la cadena real de TQQQ, 22-dic-2026: 45 -> 71 %, 40 -> 77 %).
Primas estimadas; sin asignación anticipada. Solo lectura."""
from __future__ import annotations

import sys

import rueda2 as m
import rueda_2026 as q
from rueda_tendencia import PLAZOS, tqqq_reconstruido

SESGO, CENTRO, ANCHO = 0.70, 0.146, 0.10


def iv_k(iv: float, s: float, k: float) -> float:
    return iv * max(.6, 1 + SESGO * (m.math.log(s / k) - CENTRO))


def put(s: float, k: float, t: float, iv: float) -> float:
    return m.bs("P", s, k, t, iv_k(iv, s, k))


def delta_put(s: float, k: float, t: float, iv: float) -> float:
    """Delta absoluto con la IV propia de ese strike, sin moverla (como lo muestra el broker)."""
    v = iv_k(iv, s, k)
    return (m.bs("P", s - .01, k, t, v) - m.bs("P", s + .01, k, t, v)) / .02


def spread(datos: tuple, dias: int, ancho: float = ANCHO, riesgo: float | None = None, tope: float | None = None,
           desliz: float = m.DESLIZ) -> tuple[list, dict]:
    """riesgo=None: mismos contratos que la rueda (efectivo / strike). riesgo=x: pérdida máxima = x de la cuenta por operación."""
    fechas, c, _, iv = datos
    ini = next(i for i in range(m.CALENTAMIENTO, len(c)) if iv[i])
    ef, op, curva, info = m.CAPITAL, None, [], dict(n=0, gana=0, maximas=0, cobro=[])
    com = lambda s: 2 * m.COMISION_PCT * s
    for i in range(ini, len(c)):
        s = c[i]
        if op:
            t = max(0, op["v"] - i) / 252
            a, b = put(s, op["k"], t, iv[i]), put(s, op["kl"], t, iv[i])
            cerrar = (a + b) * desliz + com(s) if t else 0.0
            val, fin = a - b, t == 0
            if fin or val <= op["cr"] * .5 or (tope and val >= op["cr"] * (1 + tope)):
                ef -= (val + cerrar) * op["n"]
                res = op["neto"] - val - cerrar
                info["n"] += 1; info["gana"] += res > 0; info["maximas"] += fin and s <= op["kl"]
                op = None
        if not op:
            t = dias / 252
            k = m.strike("P", s, t, iv[i], .25); kl = k - ancho * s
            a, b = put(s, k, t, iv[i]), put(s, kl, t, iv[i])
            neto = a - b - (a + b) * desliz - com(s)
            perdida = k - kl - neto
            if neto > .0005 * s and ef > 0:
                n = ef / k if riesgo is None else riesgo * ef / perdida
                ef += neto * n
                info["cobro"].append(neto / (k - kl))
                op = dict(k=k, kl=kl, v=i + dias, cr=a - b, neto=neto, n=n)
        corto = (put(s, op["k"], (op["v"] - i) / 252, iv[i]) - put(s, op["kl"], (op["v"] - i) / 252, iv[i])) * op["n"] if op else 0.0
        curva.append((fechas[i], ef - corto))
    return curva, info


def parcial(curva: list, w: float) -> list:
    """La misma curva usando solo una fracción w de la cuenta (el resto quieto en efectivo)."""
    out, v = [(curva[0][0], m.CAPITAL)], m.CAPITAL
    for (_, a), (f, b) in zip(curva, curva[1:]):
        v *= 1 + w * (b / a - 1)
        out.append((f, v))
    return out


def igualar(curva: list, dd: float) -> tuple[float, list]:
    """Fracción de la rueda con la misma peor caída que `dd`."""
    lo, hi = 0.0, 1.0
    for _ in range(30):
        w = (lo + hi) / 2
        lo, hi = (w, hi) if m.metricas(parcial(curva, w))["dd"] > dd else (lo, w)
    return lo, parcial(curva, lo)


def historico() -> None:
    for nombre, d in {"TQQQ 2010-2026": m.preparar("TQQQ"), "TQQQ reconstruido 2007-2010": tqqq_reconstruido()}.items():
        for plazo, dias in PLAZOS.items():
            print(f"\n== {nombre} · {plazo}")
            rueda, _ = m.simular(d, .25, dias, .5)
            print(m.linea("RUEDA", m.metricas(rueda)))
            casos = {"spread mismos contr.": {}, "  arriesga 5 %": dict(riesgo=.05), "  arriesga 10 %": dict(riesgo=.10), "  arriesga 20 %": dict(riesgo=.20),
                     "  mc, stop 2x": dict(tope=2.0), "  mc, ancho 5 %": dict(ancho=.05), "  mc, ancho 20 %": dict(ancho=.20), "  mc, costo doble": dict(desliz=.08)}
            for n, kw in casos.items():
                cu, x = spread(d, dias, **kw)
                h = len(cu) // 2
                mt = m.metricas(cu)
                print(m.linea(n, mt) + f" · mitades {m.metricas(cu[:h])['cagr']:+.0%}/{m.metricas(cu[h:])['cagr']:+.0%} · {x['n']} ops, gana {x['gana'] / x['n']:.0%}, "
                      f"pérdida máx {x['maximas']}x, cobra {sum(x['cobro']) / len(x['cobro']):.0%} del ancho")
                if n in ("spread mismos contr.", "  arriesga 10 %"):
                    w, cp = igualar(rueda, mt["dd"])
                    print(m.linea(f"  rueda al {w:.0%}", m.metricas(cp)) + "  <- misma peor caída")


def anio_2026(capital: float = 9000.0, ancho: int = 5) -> None:
    todo = q.json.loads((q.AQUI.parents[2] / "rueda" / "historia" / "TQQQ.json").read_text())["cierres"]
    ivs, habiles = q.vol_real("TQQQ", todo), [d for d in sorted(todo) if d >= q.INICIO]
    print(f"\n== 2026 con US${capital:,.0f}, 1 spread de ${ancho} de ancho (volatilidad de primas reales)")
    for plazo, p in q.PLAZOS.items():
        for mult in (1.0, .9, 1.1):
            ef, op, log, curva, iv = capital, None, [], [], None
            for hoy in habiles:
                s, iv = todo[hoy], ivs.get(hoy, iv)
                def lados(k: float, dd: int) -> tuple[float, float]:   # (cobrar vendiendo, pagar recomprando)
                    a, b = (put(s, x, dd / 365, iv * mult) for x in (k, k - ancho))
                    h = (a + b) * q.MEDIO_SPREAD["TQQQ"] / 2
                    return a - b - h, a - b + h
                if op:
                    dd = max(0, q.dias(hoy, op[1]))
                    paga = lados(op[0], dd)[1] if dd else min(ancho, max(0, op[0] - s))
                    if dd == 0 or paga <= op[2] * .5:
                        ef -= paga * 100 + (.1 if dd else 0); log.append((op, hoy, (op[2] - paga) * 100)); op = None
                if not op:
                    v = q.r.vencimiento_meta(q.vencimientos(hoy, habiles), *p)
                    dd = q.dias(hoy, v)
                    k = min(range(int(s * .6), int(s) + 1), key=lambda x: abs(delta_put(s, x, dd / 365, iv * mult) - .25))
                    cr = lados(k, dd)[0]
                    if cr >= .05:
                        ef += cr * 100 - .1; op = (k, v, cr, hoy)
                curva.append(ef - (lados(op[0], max(0, q.dias(hoy, op[1])))[1] * 100 if op else 0))
            g = [x[2] for x in log]
            print(f"  {plazo} x{mult}: {curva[-1]:,.0f} ({curva[-1] - capital:+,.0f}, {curva[-1] / capital - 1:+.1%}) · mínimo {min(curva):,.0f} · caída {m.caida(curva):.1%} · "
                  f"{len(g)} ops, gana {sum(x > 0 for x in g) / len(g):.0%} · media ganadora {sum(x for x in g if x > 0) / max(1, sum(x > 0 for x in g)):+.0f}, "
                  f"perdedora {sum(x for x in g if x <= 0) / max(1, sum(x <= 0 for x in g)):+.0f}, peor {min(g):+.0f} · cobra {sum(x[0][2] for x in log) / len(log) * 100:.0f}")
            if mult == 1 and "detalle" in sys.argv:
                print("    pérdidas:", [(x[0][3], x[1], x[0][0], round(x[2])) for x in log if x[2] < -50])


if __name__ == "__main__":
    historico()
    anio_2026()
