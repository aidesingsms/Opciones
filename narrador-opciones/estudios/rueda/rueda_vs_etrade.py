"""Operaciones reales de E*TRADE contra la rueda, mismas fechas (31-mar a 18-dic-2026). Solo lectura, sin datos de cuenta en la salida."""
import collections
import datetime as D
import glob
import json
from zoneinfo import ZoneInfo

import rueda_2026 as q
from rueda2 import caida

REPORTE = q.AQUI.parents[2] / "reporte" / "datos"
ET = ZoneInfo("America/New_York")
DESDE, HASTA = "2026-03-31", "2026-12-18"


def real() -> None:
    a = json.loads((REPORTE / "anual.json").read_text())
    pnl = {x["dia"]: x["pnl"] for x in a["curva"]}
    vistos, dep, ret = set(), collections.Counter(), collections.Counter()
    for f in glob.glob(str(REPORTE / "anual-cache" / "*.json")):
        for t in json.load(open(f)):
            if t["transactionId"] in vistos or t["transactionType"] not in ("Transfer", "Online Transfer", "Debit Card"):
                continue
            vistos.add(t["transactionId"])
            dia, m = D.datetime.fromtimestamp(t["transactionDate"] / 1000, ET).date().isoformat(), float(t["amount"])
            (dep if m > 0 else ret)[dia] += m
    dias = sorted(set(pnl) | set(dep) | set(ret))
    e, base, x, fin = 0.0, [], D.date.fromisoformat(dias[0]), D.date.fromisoformat(HASTA)
    while x <= fin:
        k = x.isoformat()
        neto = dep[k] + ret[k]
        disp = e + max(0.0, neto)
        if DESDE <= k and x.weekday() < 5:
            base.append(disp)
        e += neto + pnl.get(k, 0)
        x += D.timedelta(days=1)
    g = a["total"]["neto"]
    ac = [0.0]
    for k in sorted(pnl):
        ac.append(ac[-1] + pnl[k])
    prom = sum(base) / len(base)
    print(f"REAL: ganancia {g:+,.0f} · comisiones {a['comisiones']:,.0f} · {a['total']['n']} operaciones · peor caída {a['caida_max']:,.0f}")
    print(f"  saldo reconstruido final {e:,.0f} (reporte {a['valor_cuentas']:,.0f}) · capital medio {prom:,.0f}, mediana {sorted(base)[len(base) // 2]:,.0f}, máximo {max(base):,.0f}")
    print(f"  ganancia / capital medio {g / prom:+.0%} · sobre 5,000 {g / 5000:+.1%} · sobre 9,000 {g / 9000:+.1%}")
    for c in (5000, 9000):
        print(f"  con {c:,} fijos: mínimo {c + min(ac):,.0f}, caída {caida([c + v for v in ac]):.0%}")
    m = {k: round(v["neto"]) for k, v in a["mes"].items()}
    print("  por mes", m, "· sin noviembre", round(g - m["2026-11"]))
    dd = sorted(pnl.values(), reverse=True)
    print("  sin los 3 mejores días", round(g - sum(dd[:3])), "· mejores 3", [round(v) for v in dd[:3]])


def rueda() -> None:
    q.INICIO = DESDE
    for mult in (1.0, .9, 1.1):
        for plazo in q.PLAZOS:
            for nombre, tks, cap, n in (("SOFI+F", ("SOFI", "F"), 5000, None), ("TQQQ", ("TQQQ",), 5000, 1), ("TQQQ", ("TQQQ",), 9000, 1)):
                R = [q.simular(t, plazo, mult, cap / len(tks), n) for t in tks]
                c = [sum(v for _, v in z) for z in zip(*(x["curva"] for x in R)) if z[0][0] <= HASTA]
                sin = " · sin efectivo %d días" % R[0]["corto"] if nombre == "TQQQ" else ""
                print(f"RUEDA {nombre} {plazo} con {cap:,} x{mult}: {c[-1] - cap:+,.0f} ({c[-1] / cap - 1:+.1%}) · peor caída {min(v - max(c[:i + 1]) for i, v in enumerate(c)):,.0f}{sin}")


if __name__ == "__main__":
    real()
    rueda()
