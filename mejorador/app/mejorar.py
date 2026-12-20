"""Mejorador v1 — ciclo semanal al estilo Harness²: proponer, probar, componer y guardar lecciones.
Solo propone: nunca toca el servicio de Noticias."""
import json
import re
from datetime import datetime, timedelta, timezone

from acierto import acierta
from ia import TopeAlcanzado

LOTE = 25
MAX_FALLOS = 30
MAX_DIFERENCIAS = 20
MEJORA_MINIMA = 0.02
DIAS = 7

SIS_MEJORADOR = """Mejoras las instrucciones de un juez de titulares para un trader intradía de opciones (CALL/PUT).
El juez marca cada titular CALL, PUT o NEUTRAL según cómo crees que se moverá el ticker en los próximos 60 min.
Reglas: conserva el formato de salida JSON del juez y el marcador {tickers}. Responde SOLO el JSON pedido."""


def instrucciones_actuales(ruta_noticias_py: str) -> str:
    with open(ruta_noticias_py, encoding="utf-8") as f:
        m = re.search(r'SIS_JUEZ\s*=\s*"""(.*?)"""', f.read(), re.S)
    if not m:
        raise ValueError("no encontré SIS_JUEZ en " + ruta_noticias_py)
    return m.group(1)


def _json(texto, tipo):
    m = re.search(r"\[.*\]" if tipo is list else r"\{.*\}", texto or "", re.S)
    try:
        v = json.loads(m.group(0)) if m else None
    except ValueError:
        return None
    return v if isinstance(v, tipo) else None


def juzgar(ia, instrucciones: str, casos: list) -> dict:
    """Corre unas instrucciones sobre los titulares de `casos`. Devuelve id_noticia -> sesgo."""
    unicos = list({c["id_noticia"]: c for c in casos}.values())
    tks = ", ".join(sorted({c.get("ticker", "SPY") for c in casos} | {"SPY", "QQQ"}))
    system = instrucciones.replace("{tickers}", tks)
    out = {}
    for k in range(0, len(unicos), LOTE):
        lote = unicos[k:k + LOTE]
        user = json.dumps([{"i": j, "titulo": c["titulo"], "resumen": (c.get("resumen") or "")[:300],
                            "fuente": c.get("fuente"), "relacionados": c.get("relacionados")}
                           for j, c in enumerate(lote)], ensure_ascii=False)
        texto, _ = ia.llamar(system, user)
        for o in _json(texto, list) or []:
            if isinstance(o, dict) and isinstance(o.get("i"), int) and 0 <= o["i"] < len(lote) \
                    and o.get("sesgo") in ("CALL", "PUT", "NEUTRAL"):
                out[lote[o["i"]]["id_noticia"]] = o["sesgo"]
    return out


def puntaje(casos: list, veredictos: dict, umbral: float) -> tuple:
    if not casos:
        return 0.0, 0
    ok = sum(1 for c in casos if c["id_noticia"] in veredictos and acierta(veredictos[c["id_noticia"]], c["cambio60"], umbral))
    return ok / len(casos), len(casos)


def _casos_semana(con):
    cols = ["id_noticia", "ticker", "ts_pub", "titulo", "resumen", "fuente", "relacionados", "sesgo", "cambio60"]
    desde = datetime.now(timezone.utc) - timedelta(days=DIAS)
    filas = con.execute(f"select {', '.join(cols)} from casos where cambio60 is not null").fetchall()
    casos = [dict(zip(cols, f)) for f in filas]
    return [c for c in casos if datetime.fromisoformat(c["ts_pub"]) >= desde]


def _proponer(ia, actual, cuaderno, fallos):
    user = "TAREA: PROPONER\n" + json.dumps({
        "instrucciones_actuales": actual, "lecciones_previas": cuaderno, "fallos": fallos,
        "pide": 'JSON {"general": instrucciones completas con un cambio general, "especifica": instrucciones '
                'completas que corrigen el patrón de estos fallos, "lecciones": [frases cortas]}'}, ensure_ascii=False)
    return _json(ia.llamar(SIS_MEJORADOR, user)[0], dict) or {}


def _componer(ia, variantes, diferencias):
    user = "TAREA: COMPONER\n" + json.dumps({
        "variantes": variantes, "casos_donde_difieren": diferencias,
        "pide": 'JSON {"compuesta": instrucciones completas que juntan lo que funcionó de cada variante}'},
        ensure_ascii=False)
    return (_json(ia.llamar(SIS_MEJORADOR, user)[0], dict) or {}).get("compuesta")


def _ciclo(ia, actual, prueba, cuaderno, umbral):
    fallos = [{"titulo": c["titulo"], "veredicto": c["sesgo"], "cambio60_pct": round(c["cambio60"], 3)}
              for c in prueba if not acierta(c["sesgo"], c["cambio60"], umbral)][:MAX_FALLOS]
    prop = _proponer(ia, actual, cuaderno, fallos)
    variantes, veredictos = {}, {}
    for nombre in ("general", "especifica"):
        if isinstance(prop.get(nombre), str) and prop[nombre].strip():
            veredictos[nombre] = juzgar(ia, prop[nombre], prueba)
            variantes[nombre] = {"texto": prop[nombre], "acierto": puntaje(prueba, veredictos[nombre], umbral)[0]}
    if not variantes:
        return None, []
    nombres = list(veredictos)
    difieren = [{"titulo": c["titulo"], "cambio60_pct": round(c["cambio60"], 3),
                 **{n: veredictos[n].get(c["id_noticia"]) for n in nombres}}
                for c in prueba if len({veredictos[n].get(c["id_noticia"]) for n in nombres}) > 1][:MAX_DIFERENCIAS]
    compuesta = _componer(ia, variantes, difieren) if len(variantes) > 1 else None
    if not compuesta:
        compuesta = max(variantes.values(), key=lambda v: v["acierto"])["texto"]
    return compuesta, [x for x in prop.get("lecciones", []) if isinstance(x, str)]


def semanal(ia, con_mej, ruta_noticias_py: str, cfg: dict) -> dict:
    umbral = cfg["umbral_pct"]
    casos = _casos_semana(con_mej)
    prueba = [c for c in casos if datetime.fromisoformat(c["ts_pub"]).day % 2 == 0]
    validacion = [c for c in casos if datetime.fromisoformat(c["ts_pub"]).day % 2 == 1]
    guardado = {c["id_noticia"]: c["sesgo"] for c in casos}
    actual_val, n_val = puntaje(validacion, guardado, umbral)
    inf = {"actual": actual_val, "propuesta": None, "n_val": n_val, "n_prueba": len(prueba),
           "texto": None, "lecciones": [], "recomendar": False, "error": None}
    if n_val < cfg["min_validacion"] or not prueba:
        inf["error"] = "muestra chica"
        return inf
    actual = instrucciones_actuales(ruta_noticias_py)
    cuaderno = [r[0] for r in con_mej.execute("select leccion from cuaderno order by ts desc limit 20")]
    try:
        compuesta, lecciones = _ciclo(ia, actual, prueba, cuaderno, umbral)
        if not compuesta:
            inf["error"] = "la IA no devolvió variantes válidas"
            return inf
        prop_val, _ = puntaje(validacion, juzgar(ia, compuesta, validacion), umbral)
    except TopeAlcanzado as e:
        inf["error"] = f"tope de gasto alcanzado ({e})"
        return inf
    ts = datetime.now(timezone.utc).isoformat()
    inf.update(propuesta=prop_val, texto=compuesta, lecciones=lecciones,
               recomendar=prop_val > actual_val + MEJORA_MINIMA)
    con_mej.execute("insert into propuestas values (?,?,?,?,?)", (ts, compuesta, actual_val, prop_val, n_val))
    if inf["recomendar"]:
        evidencia = f"val {actual_val:.0%}→{prop_val:.0%} n={n_val}"
        con_mej.executemany("insert into cuaderno values (?,?,?)", [(ts, x, evidencia) for x in lecciones])
    con_mej.commit()
    return inf
