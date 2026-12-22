"""Genera la página /oficina/tarjeta/: marcador de la prueba del premercado (marcador.py) y tarjeta de gatillo de ejemplo.
Lee Registro y simulador en solo lectura. Uso: python3 generar.py [salida.html]  (por defecto oficina/tarjeta/index.html)"""
import datetime as D, json, os, sqlite3, statistics as st, sys
from zoneinfo import ZoneInfo

sys.dont_write_bytecode = True
import marcador

AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDA = "/opt/opciones/oficina/tarjeta/index.html"
REG = "file:/opt/opciones/registro/datos/registro.db?mode=ro"
COSTO_R, N_MIN, CUANTIL_VALIDEZ = 0.10, 30, 0.75
FRANJAS = ((630, "antes de las 10:30"), (840, "de 10:30 a 14:00"), (961, "después de las 14:00"))


def hora(iso): return D.datetime.fromisoformat(iso)
def minutos(a, b): return (hora(b) - hora(a)).total_seconds() / 60


def franja(iso):
    t = hora(iso); m = t.hour * 60 + t.minute
    return next(n for lim, n in FRANJAS if m < lim)


def acierto(R, g):
    """Solo gatillos cerrados ANTES de que se activara este: lo que el miembro habría visto en ese momento."""
    L = [r for r in R if r["ts_cierre"] < g["ts"] and r["direccion"] == g["direccion"] and franja(r["ts"]) == franja(g["ts"])]
    if len(L) < N_MIN: return {"n": len(L)}
    return {"n": len(L), "parcial": sum(bool(r["ts_parcial"]) for r in L), "por100": round(100 * (st.mean(r["r_final"] for r in L) - COSTO_R)),
            "desde": min(r["ts"] for r in L)[:10]}


def ficha(R, g, validez):
    riesgo = abs(g["entrada"] - g["stop"])
    return {"tk": g["ticker"], "lado": g["direccion"], "fecha": g["ts"][:10], "hora": g["ts"][11:16], "contrato": g["et_contrato"], "ask": g["et_ask"],
            "entrada": g["entrada"], "stop": g["stop"], "parcial": g["parcial"], "final": g["final"],
            "rbParcial": abs(g["parcial"] - g["entrada"]) / riesgo, "rbFinal": abs(g["final"] - g["entrada"]) / riesgo,
            "minParcial": minutos(g["ts"], g["ts_parcial"]) if g["ts_parcial"] else None, "minCierre": minutos(g["ts"], g["ts_cierre"]),
            "por100": round(100 * (g["r_final"] - COSTO_R)), "franja": franja(g["ts"]), "acierto": acierto(R, g), "validez": validez}


def main():
    c = sqlite3.connect(REG, uri=True); c.row_factory = sqlite3.Row
    R = [dict(r) for r in c.execute("select * from gatillos where estado='CERRADO' and r_final is not null and modo!='PREMERCADO' and ticker!='BTC' order by ts")]
    ms = sorted(minutos(r["ts"], r["ts_parcial"]) for r in R if r["ts_parcial"])
    validez = round(ms[int(len(ms) * CUANTIL_VALIDEZ)])
    rec = [r for r in R if r["ts"] >= "2026-12-14" and r["et_contrato"] and r["et_ask"]]
    gano = [r for r in rec if r["ts_parcial"] and r["resultado"] == "FINAL"]
    fallo = [r for r in rec if not r["ts_parcial"]]
    tarde = [r for r in rec if r["ts_parcial"] and minutos(r["ts"], r["ts_parcial"]) > validez]
    elegidos = []
    for grupo in (gano, fallo, tarde):
        g = next((x for x in reversed(grupo) if x not in elegidos), None)
        if g: elegidos.append(g)
    a_js = lambda d: json.dumps(d, ensure_ascii=False).replace("<", "\\u003c")
    marca = dict(marcador.evaluar(marcador.leer()), hora=D.datetime.now(ZoneInfo("America/New_York")).strftime("%d/%m %H:%M ET"))
    with open(os.path.join(AQUI, "plantilla.html"), encoding="utf-8") as f: html = f.read()
    html = html.replace("/*DATOS*/[]", a_js([ficha(R, g, validez) for g in elegidos])).replace("/*MARCADOR*/{}", a_js(marca))
    destino = sys.argv[1] if len(sys.argv) > 1 else SALIDA
    with open(destino + ".tmp", "w", encoding="utf-8") as f: f.write(html)
    os.replace(destino + ".tmp", destino)   # la oficina nunca ve una página a medias
    print(f"{destino}: {marca['n']}/{marca['meta']} {marca['estado']}")


if __name__ == "__main__":
    main()
