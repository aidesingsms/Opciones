"""¿Y si la rueda se hubiera hecho en 2026 con US$5,000? Contratos enteros y las mismas reglas del servicio `rueda`.

Precio de la acción: real. Volatilidad de cada día: sacada de primas reales de Webull (PUT dic-2026 y ene-2027).
La prima de cada contrato a 8 o 30 días se calcula con esa volatilidad (no hay histórico de esos vencimientos).
Solo lectura. Uso: python3 rueda_2026.py [detalle]"""
from __future__ import annotations

import datetime as D
import json
import sys
from pathlib import Path
from statistics import median

AQUI = Path(__file__).parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(AQUI), str(AQUI.parents[2] / "rueda" / "app")]
import reglas as r  # noqa: E402
import rueda2 as m  # noqa: E402

REALES = json.loads((AQUI / "datos" / "primas-reales-2026.json").read_text())
INICIO = "2026-01-02"
CAPITAL = {"SOFI": 2500.0, "F": 2500.0, "TQQQ": 5000.0}
PLAZOS = {"8 días": (8, 5, 12), "30 días": (30, 21, 45)}
# Días de reporte 2026. Ene–abr: notas de prensa; jul–oct: Webull.
EARNINGS = {"SOFI": ["2026-01-30", "2026-04-29", "2026-07-29", "2026-10-27", "2027-01-19"],
            "F": ["2026-02-10", "2026-04-29", "2026-07-28", "2026-10-28", "2027-01-20"], "TQQQ": []}
MEDIO_SPREAD = {"SOFI": 0.05, "F": 0.05, "TQQQ": 0.08}   # del precio medio, por lado


def implicita(precio: float, s: float, k: float, t: float) -> float | None:
    lo, hi = 0.05, 4.0
    if not m.bs("P", s, k, t, lo) < precio < m.bs("P", s, k, t, hi):
        return None
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if m.bs("P", s, k, t, mid) < precio else (lo, mid)
    return mid


def dias(a: str, b: str) -> int:
    return (D.date.fromisoformat(b) - D.date.fromisoformat(a)).days


def vol_real(tk: str, cierres: dict[str, float]) -> dict[str, float]:
    """IV mediana diaria de PUT con volumen y strike entre 80 % y 100 % del precio; se suaviza con 3 días previos."""
    crudo: dict[str, list[float]] = {}
    for sym, barras in REALES.items():
        if not sym.startswith(tk + "2"):
            continue
        f, k = sym[len(tk):len(tk) + 6], int(sym[-8:]) / 1000
        vence = f"20{f[:2]}-{f[2:4]}-{f[4:]}"
        for dia, (c, v) in barras.items():
            s, q = cierres.get(dia), dias(dia, vence)
            if s and v > 0 and q >= 14 and .8 <= k / s <= 1 and (iv := implicita(c, s, k, q / 365)):
                crudo.setdefault(dia, []).append(iv)
    med, out = {d: median(v) for d, v in crudo.items()}, {}
    orden = sorted(med)
    for i, d in enumerate(orden):
        out[d] = median(med[x] for x in orden[max(0, i - 2):i + 1])
    return out


def cotiza(tk: str, tipo: str, s: float, k: float, q: int, iv: float) -> dict[str, float]:
    p, h = m.bs(tipo[0], s, k, q / 365, iv), 0.01
    delta = (m.bs(tipo[0], s + h, k, q / 365, iv) - m.bs(tipo[0], s - h, k, q / 365, iv)) / (2 * h)
    medio = max(0.01, p * MEDIO_SPREAD[tk])
    return dict(simbolo="", strike=k, bid=max(0.0, int((p - medio) * 100) / 100), ask=int((p + medio) * 100 + .999) / 100, delta=delta)


def vencimientos(hoy: str, habiles: list[str]) -> dict[str, int]:
    """Viernes (o jueves si es feriado) después de `hoy`."""
    out, d = {}, D.date.fromisoformat(hoy)
    for i in range(1, 46):
        x = d + D.timedelta(days=i)
        if x.weekday() == 4:
            v = x.isoformat()
            if v <= habiles[-1] and v not in habiles:
                v = max(h for h in habiles if h < v)
            out[v] = dias(hoy, v)
    return out


def simular(tk: str, plazo: str, mult: float = 1.0, capital: float | None = None, max_n: int | None = None) -> dict:
    todo = json.loads((AQUI.parents[2] / "rueda" / "historia" / f"{tk}.json").read_text())["cierres"]
    ivs = vol_real(tk, todo)
    habiles = [d for d in sorted(todo) if d >= INICIO]
    capital = capital or CAPITAL[tk]
    b = dict(clave=tk, tk=tk, efectivo=capital, acciones=0, costo=0.0, primas=0.0)
    op, log, curva, iv, sin_op, corto = None, [], [], None, 0, 0
    for hoy in habiles:
        s = todo[hoy]
        iv = ivs.get(hoy, iv / mult if iv else ivs[min(ivs)]) * mult   # sin dato aún: la primera IV real
        q = None
        if op:
            q = cotiza(tk, op["tipo"], s, op["strike"], max(0, dias(hoy, op["vence"])), iv)
            if hoy >= op["vence"]:
                b, motivo, res = r.vencer(b, op, s)
                log.append((op, hoy, motivo, res)); op = None
            elif r.toca_cierre(op, q["ask"]):
                b, res = r.recomprar(b, op, q["ask"])
                log.append((op, hoy, "CERRADA AL 50 %", res)); op = None
        if not op:
            tipo = "CALL" if b["acciones"] else "PUT"
            vs = vencimientos(hoy, habiles)
            if tipo == "PUT" and EARNINGS[tk]:
                lim = min(e for e in EARNINGS[tk] if e >= hoy)
                vs = {v: d for v, d in vs.items() if v < lim}
            v = r.vencimiento_meta(vs, *PLAZOS[plazo])
            paso = .5 if s < 25 or tk == "SOFI" else 1
            ks = [i * paso for i in range(int(s * .6 / paso), int(s * 1.8 / paso))]
            o = r.elegir([cotiza(tk, tipo, s, k, vs[v], iv) for k in ks], b["costo"] if tipo == "CALL" else 0) if v else None
            n = 0 if not o else b["acciones"] // 100 if tipo == "CALL" else r.contratos_put(b["efectivo"], o["strike"])
            n = min(n, max_n) if max_n else n
            corto += bool(o) and n == 0
            if n:
                b, op = r.vender(b, tipo, o, v, n)
                op["abierta"], q = hoy, o
        sin_op += op is None
        curva.append((hoy, r.valor(b, s, op, q["ask"] if op else None)))
    s0, s1 = todo[habiles[0]], todo[habiles[-1]]
    return dict(b=b, op=op, log=log, curva=curva, precio=s1, corto=corto, mant=capital * s1 / s0, sin_op=sin_op, dias=len(habiles),
                curva_mant=[(d, capital * todo[d] / s0) for d in habiles], iv=(min(ivs.values()), median(ivs.values()), max(ivs.values())), ivs=ivs)


def usd(x: float) -> str:
    return f"{x:+,.0f}"


def comprobar() -> None:
    """Compara el modelo con primas reales de dic-2026 cuando les quedaban 5–45 días (con la IV de los demás contratos)."""
    for tk in CAPITAL:
        todo = json.loads((AQUI.parents[2] / "rueda" / "historia" / f"{tk}.json").read_text())["cierres"]
        ivs, raz = vol_real(tk, todo), []
        for sym, barras in REALES.items():
            if sym.startswith(tk + "261218"):
                k = int(sym[-8:]) / 1000
                for dia, (c, v) in barras.items():
                    q = dias(dia, "2026-12-18")
                    if 5 <= q <= 45 and v >= 20 and c >= .1 and dia in ivs and dia in todo and .85 <= k / todo[dia] <= 1:
                        raz.append(m.bs("P", todo[dia], k, q / 365, ivs[dia]) / c)
        print(f"  {tk}: modelo / prima real = {median(raz):.2f} (mediana de {len(raz)} precios)")


def main() -> None:
    print("Comprobación contra primas reales de contratos de dic-2026 con 5–45 días:"); comprobar()
    for tk in CAPITAL:
        x = simular(tk, "8 días")
        print(f"  {tk}: IV real desde {min(x['ivs'])}; mín/mediana/máx {x['iv'][0]:.0%}/{x['iv'][1]:.0%}/{x['iv'][2]:.0%}")
    for plazo in PLAZOS:
        for mult in (1.0, .9, 1.1):
            R = {tk: simular(tk, plazo, mult) for tk in CAPITAL}
            print(f"\n=== {plazo} · volatilidad real x{mult}")
            for tk, x in R.items():
                c = [v for _, v in x["curva"]]
                nput = sum(o["tipo"] == "PUT" for o, *_ in x["log"])
                mot = {k: sum(z[2] == k for z in x["log"]) for k in ("CERRADA AL 50 %", "VENCIÓ SIN VALOR", "ASIGNADO", "ACCIONES ENTREGADAS")}
                print(f"{tk:5s} total {c[-1]:7,.0f} ({usd(c[-1] - CAPITAL[tk])}, {c[-1] / CAPITAL[tk] - 1:+.1%}) · mantener {usd(x['mant'] - CAPITAL[tk])} · "
                      f"primas {usd(x['b']['primas'])} · caída máx {m.caida(c):.0%} (mantener {m.caida([v for _, v in x['curva_mant']]):.0%}) · "
                      f"PUT {nput} CALL {len(x['log']) - nput} {mot} · acciones {x['b']['acciones']} costo {x['b']['costo']:.2f} precio {x['precio']:.2f} · sin opción {x['sin_op']}/{x['dias']} días")
            for g in (("SOFI", "F"), ("TQQQ",)):
                c = [sum(v) for v in zip(*([y for _, y in R[t]["curva"]] for t in g))]
                h = sum(R[t]["mant"] for t in g)
                print(f"  >> {'+'.join(g)}: {c[-1]:,.0f} ({c[-1] / 5000 - 1:+.1%}) · mínimo {min(c):,.0f} · caída máx {m.caida(c):.0%} · mantener {h:,.0f} ({h / 5000 - 1:+.1%})")
                if mult == 1:
                    fechas = [d for d, _ in R[g[0]]["curva"]]
                    fin = {d[:7]: v for d, v in zip(fechas, c)}
                    print("     fin de mes:", " ".join(f"{k[5:]}:{v:,.0f}" for k, v in fin.items()))
            if mult == 1 and "detalle" in sys.argv:
                for tk, x in R.items():
                    for o, f, mo, res in x["log"]:
                        print(f"   {tk} {o['abierta'][5:]}→{f[5:]} {o['n']}×{o['tipo']} {o['strike']:g} cobra {o['credito']:.0f} {mo} {usd(res)}")


if __name__ == "__main__":
    main()
