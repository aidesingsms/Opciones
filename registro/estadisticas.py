#!/usr/bin/env python3
"""
Estadísticas de trades cerrados: qué condiciones ganan y cuáles pierden (R oficial del motor).

Uso:
  python estadisticas.py config.toml
  python estadisticas.py config.toml --desde 2026-11-17
  python estadisticas.py config.toml --json        # salida para el agente de aprendizaje
"""
import json
import sys
from datetime import datetime

from registro import abrir_db, cargar_config

MIN_MUESTRA = 30


def franja(ts):
    t = datetime.fromisoformat(ts).time()
    h = t.hour + t.minute / 60
    if h < 9.5 or h >= 16:
        return "fuera de horario"
    if h < 10.5:
        return "apertura 9:30-10:30"
    if h < 14:
        return "media 10:30-14:00"
    return "cierre 14:00-16:00"


def fuente(g, k):
    try:
        return (json.loads(g["fuentes"] or "{}").get(k)) or "—"
    except ValueError:
        return "—"


DIMENSIONES = {
    "ticker": lambda g: g["ticker"],
    "direccion": lambda g: g["direccion"],
    "ticker+direccion": lambda g: f'{g["ticker"]} {g["direccion"]}',
    "modo": lambda g: g["modo"] or "—",
    "ruta": lambda g: g["ruta"] or "—",
    "conviccion": lambda g: g["conviccion"] or "—",
    "regimen GEX": lambda g: g["regimen"] or "—",
    "squeeze": lambda g: {1: "sí", 0: "no"}.get(g["squeeze"], "—"),
    "GEX desactualizado": lambda g: "sí" if g["gex_viejo"] else "no",
    "fuente de entrada": lambda g: fuente(g, "entrada"),
    "fuente del stop": lambda g: fuente(g, "stop"),
    "tocó parcial": lambda g: "sí" if g["ts_parcial"] else "no",
    "franja": lambda g: franja(g["ts"]),
    "resultado motor": lambda g: g["resultado"] or "—",
    "version_reglas": lambda g: g["version_reglas"] or "—",
}


def media(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 2) if xs else None


def resumir(grupo):
    rs = [x["r_final"] for x in grupo if x["r_final"] is not None]
    pos = sum(1 for r in rs if r > 0)
    return {
        "n": len(grupo), "positivos": pos, "negativos": sum(1 for r in rs if r < 0),
        "acierto_pct": round(pos / len(rs) * 100, 1) if rs else None,
        "r_medio": media(rs), "r_total": round(sum(rs), 2) if rs else None,
        "mfe_r_medio": media([x["mfe_r"] for x in grupo]),
        "muestra_suficiente": len(grupo) >= MIN_MUESTRA,
    }


def calcular(con, desde=None):
    q, args = "SELECT * FROM gatillos WHERE estado='CERRADO'", ()
    if desde:
        q, args = q + " AND ts >= ?", (desde,)
    filas = [dict(r) for r in con.execute(q, args)]
    out = {"total": resumir(filas), "por": {}}
    for nombre, fn in DIMENSIONES.items():
        grupos = {}
        for f in filas:
            grupos.setdefault(fn(f), []).append(f)
        out["por"][nombre] = {k: resumir(v) for k, v in sorted(grupos.items(), key=lambda kv: str(kv[0]))}
    return out


def fmt(v):
    return "—" if v is None else str(v)


def imprimir(est):
    t = est["total"]
    print(f"\nTOTAL cerrados: {t['n']} · acierto {fmt(t['acierto_pct'])}% · "
          f"R medio {fmt(t['r_medio'])} · R total {fmt(t['r_total'])}")
    for nombre, grupos in est["por"].items():
        print(f"\n== por {nombre} ==")
        print(f"{'grupo':26} {'n':>4} {'+':>4} {'-':>4} {'acierto%':>9} {'R medio':>8} {'R total':>8} {'MFE_R':>6}")
        for k, r in grupos.items():
            aviso = "" if r["muestra_suficiente"] else "  (muestra < 30)"
            print(f"{str(k)[:26]:26} {r['n']:>4} {r['positivos']:>4} {r['negativos']:>4} "
                  f"{fmt(r['acierto_pct']):>9} {fmt(r['r_medio']):>8} {fmt(r['r_total']):>8} "
                  f"{fmt(r['mfe_r_medio']):>6}{aviso}")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cfg = cargar_config(sys.argv[1])
    desde = sys.argv[sys.argv.index("--desde") + 1] if "--desde" in sys.argv else None
    est = calcular(abrir_db(cfg), desde)
    print(json.dumps(est, ensure_ascii=False, indent=2) if "--json" in sys.argv else "", end="")
    if "--json" not in sys.argv:
        imprimir(est)


if __name__ == "__main__":
    main()
