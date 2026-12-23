"""¿Ayuda exigir tendencia a favor antes de vender el PUT? Filtros fijados ANTES de ver resultados (23-dic-2026).

A  Diaria y semanal: EMA20 > EMA50 diaria y EMA10 > EMA20 semanal (última semana cerrada). Es la prueba principal.
B  Precio sobre la media de 200 días.
C  A, y además el precio no está más de 15 % por encima de su EMA50 (no vender tras una gran subida).
Contraste: el mismo filtro corrido en el tiempo (misma cantidad de días frenados, sin información)."""
from __future__ import annotations

import datetime as D
import sys

import rueda2 as m

PLAZOS = {"8 días": 6, "30 días": 21}
ESTIRADO, CORRIMIENTOS = 0.15, 40


def ema(x: list[float], n: int) -> list[float]:
    out, k = [x[0]], 2 / (n + 1)
    for v in x[1:]:
        out.append(out[-1] + k * (v - out[-1]))
    return out


def filtros(fechas: list[str], c: list[float]) -> dict[str, list[bool]]:
    e20, e50 = ema(c, 20), ema(c, 50)
    sem = [D.date.fromisoformat(f).isocalendar()[:2] for f in fechas]
    fines = [i for i in range(len(c)) if i + 1 == len(c) or sem[i + 1] != sem[i]]
    w = [c[i] for i in fines]
    verde = [a > b for a, b in zip(ema(w, 10), ema(w, 20))]
    semanal, j = [], -1
    for i in range(len(c)):
        semanal.append(verde[j] if j >= 0 else False)
        if j + 1 < len(fines) and fines[j + 1] == i:
            j += 1          # la semana que cierra hoy se usa desde mañana
    a = [x > y and z for x, y, z in zip(e20, e50, semanal)]
    b = [i >= 199 and c[i] > sum(c[i - 199:i + 1]) / 200 for i in range(len(c))]
    return {"A diaria+semanal": a, "B media 200": b, "C = A sin estirar": [x and p <= y * (1 + ESTIRADO) for x, p, y in zip(a, c, e50)]}


def tqqq_reconstruido() -> tuple:
    """QQQ x3 diario menos 1 % anual de costos, hasta que nace TQQQ. Sin dividendos."""
    f, c, _, iv = m.preparar("QQQ")
    fin = min(m.leer("TQQQ")["cierres"])
    p, out = 100.0, []
    for i in range(len(c)):
        p *= 1 + 3 * (c[i] / c[i - 1] - 1) - .01 / 252 if i else 1
        out.append(p)
    n = sum(x < fin for x in f)
    return f[:n], out[:n], [0.0] * n, [v * 3 if v else v for v in iv[:n]]


def main() -> None:
    casos = {"TQQQ 2010-2026": m.preparar("TQQQ"), "TQQQ reconstruido 2007-2010": tqqq_reconstruido(),
             "QQQ 2007-2026": m.preparar("QQQ"), "SPY 2007-2026": m.preparar("SPY")}
    for nombre, d in casos.items():
        F = filtros(d[0], d[1])
        for plazo, dias in PLAZOS.items():
            print(f"\n== {nombre} · {plazo}")
            base = dict(delta=.25, dias=dias, cierre=.5)
            for fn, permite in {"sin filtro": None, **F}.items():
                cu, info = m.simular(d, **base, permite=permite)
                x, h = m.metricas(cu), len(cu) // 2
                azar = ""
                if permite and nombre.startswith("TQQQ 2010"):
                    n, rs = len(permite), []
                    for q in range(1, CORRIMIENTOS + 1):
                        s = q * n // (CORRIMIENTOS + 1)
                        y = m.metricas(m.simular(d, **base, permite=permite[s:] + permite[:s])[0])
                        rs.append((y["cagr"], y["dd"]))
                    azar = (f" · mejor que el azar en ganancia {sum(x['cagr'] > a for a, _ in rs) / len(rs):.0%}, en caída {sum(x['dd'] > b for _, b in rs) / len(rs):.0%}")
                print(m.linea(fn, x) + f" · mitades {m.metricas(cu[:h])['cagr']:+.0%}/{m.metricas(cu[h:])['cagr']:+.0%} · asignado {info['asign']}"
                      + (f" · permite {sum(permite) / len(permite):.0%}" if permite else "") + azar)
        if "detalle" in sys.argv and nombre.startswith("TQQQ 2010"):
            print({k: {f: v[d[0].index(f)] for f in ("2022-01-03", "2020-02-20", "2026-01-02", "2026-06-01", "2026-10-05", "2026-11-11")} for k, v in F.items()})


if __name__ == "__main__":
    main()
