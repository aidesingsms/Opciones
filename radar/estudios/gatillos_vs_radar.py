"""¿Rinden más los gatillos del motor o las señales del radar? Misma medida para los dos. Solo lectura.
A) % del movimiento de la acción por operación (13-nov a 24-dic). B) US$ por contrato: vencimiento más próximo, strike más cercano,
velas de 1 min de la opción (Webull) ± medio spread típico del ticker, comisión US$1.30. Se calibra contra las primas reales del simulador."""
import json
import math
import os
import random
import sqlite3
import subprocess
import time
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta

import entrada_filtros as E
import seis_meses as S
media, ET = E.media, E.R.ET
COMISION = 1.30
CACHE = "/root/analisis_radar/opciones_1m.json"
IP = subprocess.run(["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", "opciones-datos-1"], capture_output=True, text=True, check=True).stdout.strip()
VELAS = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
ro = lambda f: sqlite3.connect(f"file:/opt/opciones/{f}?mode=ro", uri=True)      # noqa: E731


def velas_opcion(sym):
    """{minuto Unix: cierre}; {} si el símbolo no existe o Webull ya no lo guarda."""
    if sym not in VELAS:
        cuerpo = json.dumps({"tool": "get_option_bars", "args": {"symbols": sym, "category": "US_OPTION", "timespan": "M1", "count": 1200}}).encode()
        for k in range(4):
            d = json.loads(urllib.request.urlopen(urllib.request.Request(f"http://{IP}:8000/tool", data=cuerpo, headers={"Content-Type": "application/json"}), timeout=40).read())
            if d.get("ok") or "Invalid Symbol" in str(d.get("message")):
                break
            time.sleep(2 + 2 * k)
        else:
            raise RuntimeError(f"{sym}: {d.get('code')} {d.get('message')}")
        x = (d.get("data") or []) if d.get("ok") else []
        x = x.get("result") if isinstance(x, dict) else x
        VELAS[sym] = {str(int(datetime.fromisoformat(b["time"].replace("+0000", "+00:00")).timestamp())): float(b["close"]) for b in (x[0].get("result") or [] if x else [])}
        time.sleep(.25)
    return VELAS[sym]


def precio(sym, t):
    """Último cierre de la opción hasta el instante t (máx. 6 min de antigüedad)."""
    v = velas_opcion(sym)
    m = int(t) // 60 * 60 - 60
    return next((v[str(m - 60 * k)] for k in range(6) if str(m - 60 * k) in v), None)


def contrato(tk, lado, px, dia, t, venc):
    dias = [venc[(tk, dia)]] if (tk, dia) in venc else [(date.fromisoformat(dia) + timedelta(days=k)).isoformat() for k in range(5)]
    for v in dias:
        if date.fromisoformat(v).weekday() >= 5:
            continue
        ks = sorted({round(p * f(px / p), 2) for p in (.5, 1, 2.5, 5) for f in (math.floor, math.ceil)}, key=lambda k: abs(k - px))
        for k in ks[:5]:
            sym = f"{tk}{v[2:4]}{v[5:7]}{v[8:]}{'C' if lado == 'CALL' else 'P'}{round(k * 1000):08d}"
            if precio(sym, t):
                return sym
    return None


def usd(sym, t0, t1, medio):
    a, b = precio(sym, t0), precio(sym, t1)
    return None if a is None or b is None else ((b * (1 - medio) - a * (1 + medio)) * 100 - COMISION, a * (1 + medio) * 100)


def ic(L, n=4000):
    rnd, d = random.Random(11), defaultdict(list)
    for dia, v in L:
        d[dia].append(v)
    D = list(d.values())
    z = sorted(media([x for q in rnd.choices(D, k=len(D)) for x in q]) for _ in range(n))
    return z[n // 20], z[-n // 20]


def fila(nom, L, u="", dec=3):
    """L: [(día, valor)]"""
    if not L:
        return print(f"{nom:<46} sin datos")
    v, d = [x for _, x in L], defaultdict(float)
    for dia, x in L:
        d[dia] += x
    top = sorted(d, key=lambda k: -d[k])[:3]
    a, b = ic(L)
    print(f"{nom:<46}{len(v):5}{media([x > 0 for x in v]):6.0%}{media(v):+9.{dec}f}{u} [{a:+.{dec}f}, {b:+.{dec}f}] sin3d {media([x for q, x in L if q not in top]):+.{dec}f}  total {sum(v):+.{min(dec, 1)}f}")


def main():
    ts = lambda s: datetime.fromisoformat(s).timestamp()                          # noqa: E731
    reg = ro("registro/datos/registro.db")
    G = [dict(zip(("tk", "lado", "modo", "ts", "ent", "stop", "r", "tp", "tc", "vence", "spread"), r)) for r in reg.execute(
        "SELECT ticker,direccion,modo,ts,entrada,stop,r_final,ts_parcial,ts_cierre,et_vence,et_spread_pct FROM gatillos WHERE r_final IS NOT NULL AND stop IS NOT NULL")]
    fuera = [g["tk"] for g in G if g["tk"] not in E.R.CFG_DEF["tickers"]]
    G = [g for g in G if g["tk"] in E.R.CFG_DEF["tickers"]]                       # solo los 16 tickers que vigila el radar
    print("Gatillos de otros tickers, fuera de la comparación:", {k: fuera.count(k) for k in set(fuera)})
    for g in G:
        g["dia"], g["pct"] = g["ts"][:10], g["r"] * abs(g["ent"] - g["stop"]) / g["ent"] * 100
    F, X, conf = S.preparar()
    ini = min(g["dia"] for g in G)
    base = [r for r in E.elegir(F, list(E.BASE.values())) if r["dia"] >= ini]
    nueva = [r for r in base if (r["f"].get("usado") or 0) >= .5]
    # datos de precio y tiempos del radar
    datos = {tk: {x[0]: x for x in v} for tk, v in S.cargar().items()}
    import sys
    sys.path.insert(0, "/opt/opciones/radar/app")
    import papel
    T = {}
    for tk, x in X.items():
        m1 = sorted(datos[tk].values())
        for s in E.R.calcular(x["B"], conf, 9e9)[0]:
            if s["estado"] == "CONFIRMADA" and s["tipo"] == "SEÑAL" and s["dia"] >= ini:
                s["tk"] = tk
                E.R.seguir(s, x["B"], m1, conf, 9e9)
                T[(tk, s["t_ign"])] = (s, papel.salida(s, [q for q in m1 if s["t_conf"] <= q[0] < s["t_conf"] + 2400], 9e9))
    R = []
    for r in base:
        s, p = T[(r["tk"], r["t"])]
        R.append({"tk": r["tk"], "dia": r["dia"], "lado": r["lado"], "px": s["px_conf"], "t0": s["t_conf"] + 180, "t_hoy": s["t_fin"], "t_nueva": p["t"],
                  "pct_hoy": s["r"] * s["atr"] / s["px_conf"] * 100, "pct_nueva": p["r"] * s["atr"] / s["px_conf"] * 100, "pasa": r in nueva})
    print(f"Gatillos {len(G)} · radar {len(R)} · {ini} a {max(g['dia'] for g in G)}")
    print("\nA) % DE LA ACCIÓN POR OPERACIÓN (sin costo)\n" + " " * 48 + "n  gana    medio     IC90")
    for t, a, b in (("TODO el período", ini, "2027"), ("Desde el 14-dic (motor con filtro A+B)", "2026-12-14", "2027")):
        print(t)
        g = [x for x in G if a <= x["dia"] < b]
        fila("  Gatillos: todos", [(x["dia"], x["pct"]) for x in g], "%")
        for m in ("PREMERCADO", "RETESTEO", "RUPTURA"):
            fila("    " + m, [(x["dia"], x["pct"]) for x in g if x["modo"] == m], "%")
        r = [x for x in R if a <= x["dia"] < b]
        fila("  Radar de hoy", [(x["dia"], x["pct_hoy"]) for x in r], "%")
        fila("  Radar versión nueva (en papel)", [(x["dia"], x["pct_nueva"]) for x in r if x["pasa"]], "%")
    # B) dólares
    venc = {(g["tk"], g["dia"]): g["vence"] for g in G if g["vence"]}
    sp = defaultdict(list)
    for g in G:
        if g["spread"] is not None:
            sp[g["tk"]].append(g["spread"])
    medio = {k: sorted(v)[len(v) // 2] / 200 for k, v in sp.items()}
    sim = [dict(zip(("dia", "tk", "lado", "modo", "sym", "ent", "parc", "cie", "t0", "tp", "tc", "aprox"), r)) for r in ro("simulador/datos/simulador.db").execute(
        "SELECT dia,tk,lado,modo,contrato,entrada,parcial_prima,cierre_prima,abierta_ts,parcial_ts,cierre_ts,aproximada FROM posiciones WHERE estado='CERRADA'")]
    for x in sim:
        venc.setdefault((x["tk"], x["dia"]), "20" + "-".join((x["sym"][-15:-13], x["sym"][-13:-11], x["sym"][-11:-9])))
    cal = []
    for x in sim:
        x["real"] = (x["cie"] - x["ent"]) * 100 - COMISION
        x["real_p"] = ((x["parc"] if x["parc"] is not None else x["cie"]) - x["ent"]) * 100 - COMISION
        u = usd(x["sym"], ts(x["t0"]), ts(x["tc"]), medio.get(x["tk"], .03)) if not x["aprox"] else None
        if u:
            cal.append((x["real"], u[0]))
    falla = 0
    for x in R:
        x["sym"] = contrato(x["tk"], x["lado"], x["px"], x["dia"], x["t0"], venc)
        for k in ("hoy", "nueva"):
            x["usd_" + k] = usd(x["sym"], x["t0"], x["t_" + k], medio.get(x["tk"], .03)) if x["sym"] else None
        falla += x["usd_hoy"] is None or x["usd_nueva"] is None
    json.dump(VELAS, open(CACHE, "w"))
    print(f"\nB) US$ POR CONTRATO (comisión {COMISION} incluida)")
    print(f"Calibración con {len(cal)} operaciones reales del simulador: real {media([a for a, _ in cal]):+.1f} vs reconstruido {media([b for _, b in cal]):+.1f}; diferencia típica {sorted(abs(a - b) for a, b in cal)[len(cal) // 2]:.0f}")
    con = [x for x in R if x["usd_hoy"] and x["usd_nueva"]]
    print(f"Radar: {len(con)} de {len(R)} con precio de opción, desde {min(x['dia'] for x in con)}; sin precio {falla}")
    d0 = min(x["dia"] for x in sim)
    for t, desde in ((f"Mismos días que el simulador (desde {d0})", d0), ("Desde el 14-dic", "2026-12-14")):
        print(t)
        s = [x for x in sim if x["dia"] >= desde]
        r = [x for x in con if x["dia"] >= desde]
        fila("  Gatillos, salida del motor (primas reales)", [(x["dia"], x["real"]) for x in s], "", 1)
        fila("  Gatillos, venta en la parcial (reales)", [(x["dia"], x["real_p"]) for x in s], "", 1)
        for m in ("PREMERCADO", "RETESTEO", "RE-ENTRADA"):
            fila(f"    {m} motor", [(x["dia"], x["real"]) for x in s if x["modo"] == m], "", 1)
            fila(f"    {m} parcial", [(x["dia"], x["real_p"]) for x in s if x["modo"] == m], "", 1)
        i = ("SPY", "QQQ", "IWM")
        fila("    PREMERCADO SPY/QQQ/IWM motor", [(x["dia"], x["real"]) for x in s if x["modo"] == "PREMERCADO" and x["tk"] in i], "", 1)
        fila("    PREMERCADO SPY/QQQ/IWM parcial", [(x["dia"], x["real_p"]) for x in s if x["modo"] == "PREMERCADO" and x["tk"] in i], "", 1)
        fila("  Radar de hoy (reconstruido)", [(x["dia"], x["usd_hoy"][0]) for x in r], "", 1)
        fila("  Radar nueva (reconstruido)", [(x["dia"], x["usd_nueva"][0]) for x in r if x["pasa"]], "", 1)
        print(f"  Prima media: gatillos US${media([x['ent'] * 100 for x in s]):.0f}, radar US${media([x['usd_hoy'][1] for x in r]):.0f}")
        fila("  % de la prima: gatillos motor", [(x["dia"], x["real"] / x["ent"]) for x in s], "%", 1)
        fila("  % de la prima: gatillos parcial", [(x["dia"], x["real_p"] / x["ent"]) for x in s], "%", 1)
        fila("  % de la prima: radar de hoy", [(x["dia"], x["usd_hoy"][0] / x["usd_hoy"][1] * 100) for x in r], "%", 1)
        fila("  % de la prima: radar nueva", [(x["dia"], x["usd_nueva"][0] / x["usd_nueva"][1] * 100) for x in r if x["pasa"]], "%", 1)
    print("\nTodo lo que hay del radar con precio de opción")
    fila("  Radar de hoy", [(x["dia"], x["usd_hoy"][0]) for x in con], "", 1)
    fila("  Radar nueva", [(x["dia"], x["usd_nueva"][0]) for x in con if x["pasa"]], "", 1)
    print("\nMayores operaciones del radar nueva:", sorted(((round(x["usd_nueva"][0]), x["dia"], x["tk"], x["sym"]) for x in con if x["pasa"]), reverse=True)[:4])


if __name__ == "__main__":
    main()
