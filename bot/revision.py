"""
Revisión post-cierre (diaria) y aprendizaje (semanal) del Vigía.

Los números los calcula el código (repetibles). La IA solo redacta y propone;
nunca cambia reglas por su cuenta. Sin IA, igual se envían los números.
"""
import json
from datetime import timedelta

import bot as B

MIN_N = 8          # grupos con menos trades no se muestran
MUESTRA_SOLIDA = 30


# ----------------------------------------------------------------- datos
def geometria(g):
    e, s, p, f, atr = g.get("entrada"), g.get("stop"), g.get("parcial"), g.get("final"), g.get("atr")
    if None in (e, s) or e == s:
        return None, None, None
    r = abs(e - s)
    return (abs(p - e) / r if p is not None else None,
            abs(f - e) / r if f is not None else None,
            r / atr if atr else None)


def franja(ts):
    t = B.parse_ts(ts)
    if not t:
        return "?"
    m = B.minutos(t)
    if m < B.hm("09:30") or m >= B.hm("16:00"):
        return "fuera de horario"
    if m < B.hm("10:30"):
        return "apertura 9:30-10:30"
    if m < B.hm("12:00"):
        return "mañana 10:30-12:00"
    if m < B.hm("13:30"):
        return "zona muerta 12:00-13:30"
    if m < B.hm("15:00"):
        return "tarde 13:30-15:00"
    return "última hora 15:00-16:00"


def tramo(x, cortes, fmt="{:.1f}"):
    if x is None:
        return "sin dato"
    prev = None
    for c in cortes:
        if x < c:
            return (f"< {fmt.format(c)}" if prev is None else f"{fmt.format(prev)}–{fmt.format(c)}")
        prev = c
    return f"≥ {fmt.format(cortes[-1])}"


def filas(vig, desde=None, hasta=None, dia=None):
    """Trades cerrados enriquecidos con geometría, score, franja y la decisión del bot."""
    q = "select * from gatillos where estado='CERRADO' and r_final is not null"
    args = []
    if dia:
        q += " and ts like ?"; args.append(dia + "%")
    if desde:
        q += " and ts >= ?"; args.append(desde)
    if hasta:
        q += " and ts < ?"; args.append(hasta)
    with vig.f.reg() as con:
        rows = [dict(r) for r in con.execute(q + " order by id", args)]
    dec = {r["gatillo_id"]: dict(r) for r in vig.L.con.execute(
        "select gatillo_id, aprobada, enviado, conviccion_final, motivo, etapa from decisiones "
        "where tipo='SENAL' and gatillo_id is not null")}
    seg = {r["gatillo_id"]: dict(r) for r in vig.L.con.execute("select * from seguimiento")}
    out = []
    for g in rows:
        rp, rf, sa = geometria(g)
        snap = B.jload(g.get("snapshot"), {}) or {}
        score = (snap.get("scoreObj") or {}).get("score")
        fuentes = B.jload(g.get("fuentes"), {}) or {}
        d = dec.get(g["id"])
        out.append({
            "id": g["id"], "dia": (g["ts"] or "")[:10], "hora": (g["ts"] or "")[11:16], "ticker": g["ticker"],
            "dir": g["direccion"], "modo": g.get("modo"), "ruta": g.get("ruta"), "conv": g.get("conviccion"),
            "regimen": g.get("regimen"), "entrada_src": fuentes.get("entrada"), "squeeze": g.get("squeeze"),
            "volx": g.get("volx"), "espera": g.get("espera"), "score": score,
            "rr_parcial": rp, "rr_final": rf, "stop_atr": sa,
            "toco_parcial": bool(g.get("ts_parcial")), "resultado": g.get("resultado"),
            "r": g["r_final"],
            "mfe_r": g.get("mfe_r") if g.get("mfe_r") is not None else (seg.get(g["id"]) or {}).get("mfe_r"),
            "mae_r": g.get("mae_r") if g.get("mae_r") is not None else (seg.get(g["id"]) or {}).get("mae_r"),
            "r5": (seg.get(g["id"]) or {}).get("r5"), "r15": (seg.get(g["id"]) or {}).get("r15"),
            "r30": (seg.get(g["id"]) or {}).get("r30"), "r60": (seg.get(g["id"]) or {}).get("r60"),
            "franja": "BTC 24h" if g["ticker"] in vig.cfg["riesgo"].get("tickers_24h", []) else franja(g["ts"]),
            "bot": (None if not d else ("ENVIADA" if d["enviado"] else
                                        "APROBADA" if d["aprobada"] else "RECHAZADA")),
            "bot_motivo": d["motivo"] if d else None, "bot_conv": d["conviccion_final"] if d else None,
        })
    return out


def resumen(xs):
    if not xs:
        return {"n": 0, "acierto": None, "r_medio": None, "r_total": 0.0}
    rs = [x["r"] for x in xs]
    return {"n": len(rs), "acierto": round(100 * sum(r > 0 for r in rs) / len(rs), 1),
            "r_medio": round(sum(rs) / len(rs), 3), "r_total": round(sum(rs), 2)}


DIMENSIONES = {
    "modo": lambda x: x["modo"],
    "ruta": lambda x: x["ruta"],
    "convicción motor": lambda x: x["conv"],
    "régimen GEX": lambda x: x["regimen"],
    "dirección": lambda x: x["dir"],
    "franja": lambda x: x["franja"],
    "fuente de entrada": lambda x: x["entrada_src"],
    "ticker": lambda x: x["ticker"],
    "tocó parcial": lambda x: "sí" if x["toco_parcial"] else "no",
    "R:R a la parcial": lambda x: tramo(x["rr_parcial"], [0.5, 0.8, 1.2], "{:.1f}"),
    "R:R al final": lambda x: tramo(x["rr_final"], [1.2, 1.6, 2.2], "{:.1f}"),
    "stop en ATR": lambda x: tramo(x["stop_atr"], [1.5, 2.5, 4.0], "{:.1f}"),
    "score motor": lambda x: tramo(x["score"], [45, 55, 65], "{:.0f}"),
    "squeeze": lambda x: "sí" if x["squeeze"] else "no",
    "volumen ×": lambda x: tramo(x["volx"], [1.5, 2.0, 3.0], "{:.1f}"),
    "decisión del bot": lambda x: x["bot"] or "antes del bot",
    "MAE (en contra, R)": lambda x: tramo(x["mae_r"], [-1.0, -0.5, -0.2], "{:.1f}"),
    "precio a +15 min (R)": lambda x: tramo(x["r15"], [-0.3, 0.0, 0.3], "{:.1f}"),
}


def agrupar(xs):
    out = {}
    for nombre, fn in DIMENSIONES.items():
        g = {}
        for x in xs:
            g.setdefault(str(fn(x)), []).append(x)
        out[nombre] = sorted(({"grupo": k, **resumen(v)} for k, v in g.items()), key=lambda r: -r["n"])
    return out


def barrido_filtro(xs, base):
    """¿Qué habría pasado con otros umbrales de R:R/stop? (solo informativo; riesgo de sobreajuste)."""
    res = []
    for rp in (0.0, 0.3, 0.5, 0.7, 0.9):
        for rf in (0.0, 1.0, 1.2, 1.5, 1.8):
            for sa in (3.0, 4.0, 99.0):
                ok = [x for x in xs if (x["rr_parcial"] or 0) >= rp and (x["rr_final"] or 0) >= rf
                      and (x["stop_atr"] or 0) <= sa]
                res.append({"rr_parcial_min": rp, "rr_final_min": rf, "stop_atr_max": sa, **resumen(ok)})
    actual = next((r for r in res if r["rr_parcial_min"] == base["rr_parcial_min"]
                   and r["rr_final_min"] == base["rr_final_min"] and r["stop_atr_max"] == base["stop_atr_max"]), None)
    validos = [r for r in res if r["n"] >= max(MIN_N, len(xs) // 4)]
    mejores = sorted(validos, key=lambda r: -r["r_total"])[:5]
    return {"actual": actual, "mejores": mejores}


def mitades(xs, base):
    """Estabilidad: cómo le va al filtro actual en la 1.ª y 2.ª mitad del periodo."""
    if len(xs) < 2 * MIN_N:
        return None
    m = len(xs) // 2
    def ok(x):
        return ((x["rr_parcial"] or 0) >= base["rr_parcial_min"] and (x["rr_final"] or 0) >= base["rr_final_min"]
                and (x["stop_atr"] or 0) <= base["stop_atr_max"])
    return {"primera": resumen([x for x in xs[:m] if ok(x)]), "segunda": resumen([x for x in xs[m:] if ok(x)])}


# ----------------------------------------------------------------- textos sin IA
def fmt_res(r):
    if not r or not r["n"]:
        return "n=0"
    return f"n={r['n']} · {r['acierto']:.0f}% · R medio {r['r_medio']:+.2f} · R total {r['r_total']:+.2f}"


def texto_numeros_dia(dia, xs, base30):
    L = [f"<b>🔎 Revisión {dia}</b>", "Día: " + fmt_res(resumen(xs)), "30 días: " + fmt_res(base30)]
    env = [x for x in xs if x["bot"] == "ENVIADA"]
    rech = [x for x in xs if x["bot"] == "RECHAZADA"]
    if env or rech:
        L.append(f"Te llegaron: {fmt_res(resumen(env))}")
        L.append(f"Filtradas: {fmt_res(resumen(rech))}")
    for x in xs:
        L.append(B.esc(f"{x['hora']} {x['ticker']} {x['dir']} {x['modo']} → {x['resultado']} {x['r']:+.2f}R"
                       f"{' · parcial ✓' if x['toco_parcial'] else ''}{' · ' + x['bot'] if x['bot'] else ''}"))
    return "\n".join(L)


def texto_numeros_semana(xs, grupos, barrido):
    L = [f"<b>🧠 Aprendizaje ({len(xs)} trades)</b>", "Total: " + fmt_res(resumen(xs))]
    for dim in ("tocó parcial", "modo", "régimen GEX", "franja", "R:R a la parcial", "decisión del bot"):
        filas_ok = [g for g in grupos[dim] if g["n"] >= MIN_N]
        if filas_ok:
            L.append(f"<b>{B.esc(dim)}</b>")
            L += [B.esc(f"  {g['grupo']}: {fmt_res(g)}") for g in filas_ok]
    a = barrido.get("actual")
    if a:
        L.append("Filtro actual sobre el historial: " + fmt_res(a))
    return "\n".join(L)


# ----------------------------------------------------------------- IA
SIS_DIA = ("Eres el revisor post-cierre del sistema de opciones 0DTE/1DTE de Orlando (GEX + VWAP + EMAs + order blocks; "
           "el motor da gatillos CALL/PUT con entrada, stop, parcial y final; el bot filtra por R:R y stop en ATR). "
           "Recibes los trades cerrados del día y la base de 30 días. Escribe en español, máximo 220 palabras, texto plano "
           "con estas secciones: RESUMEN (2 líneas), QUÉ FUNCIONÓ, QUÉ FALLÓ (patrones, no trade por trade), "
           "PARA MAÑANA (máx 3 puntos concretos). Usa CALL/PUT, nunca comprar/vender. Cita números de los datos; "
           "no inventes precios. Si la muestra es chica dilo. No des consejos de tamaño de posición ni de ejecución.")

SIS_SEM = ("Eres el analista de mejora continua del sistema de opciones 0DTE/1DTE de Orlando. Recibes estadísticas "
           "calculadas por código sobre los trades cerrados: grupos por dimensión, un barrido de umbrales del filtro y "
           "la estabilidad en dos mitades. Escribe en español, máximo 320 palabras, texto plano con: "
           "1) DIAGNÓSTICO (3 hallazgos con números), 2) PROPUESTAS (máx 3 cambios de reglas o filtros, cada uno con "
           "evidencia: n, acierto, R; y el riesgo de sobreajuste), 3) QUÉ VIGILAR la próxima semana. "
           f"Toda propuesta con n<{MUESTRA_SOLIDA} márcala PROVISIONAL. No propongas nada que no salga de los datos. "
           "Las propuestas son para que Orlando decida; tú no cambias nada. Usa CALL/PUT.")


def con_ia(vig, sistema, datos, max_tokens):
    dia = B.ahora_et().strftime("%Y-%m-%d")
    if not vig.analista.ia_activa(dia):
        return None, 0, 0.0
    return vig.analista.llamar(sistema, json.dumps(datos, ensure_ascii=False, default=str), max_tokens)


# ----------------------------------------------------------------- tareas
def revision_dia(vig, dia):
    xs = filas(vig, dia=dia)
    desde = (B.parse_ts(dia + "T00:00:00") - timedelta(days=30)).isoformat()
    base = resumen(filas(vig, desde=desde, hasta=dia))
    num = texto_numeros_dia(dia, xs, base)
    if not xs:
        return num + "\nSin trades cerrados.", 0, 0.0
    compacto = [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in x.items()
                 if k not in ("dia", "bot_motivo")} for x in xs]
    texto, tok, costo = con_ia(vig, SIS_DIA, {"dia": dia, "trades": compacto, "base_30d": base,
                                              "grupos_dia": {k: v for k, v in agrupar(xs).items()
                                                             if k in ("tocó parcial", "modo", "franja", "dirección")}},
                               700)
    if texto:
        num += "\n\n🤖 " + B.esc(texto.strip())
    return num, tok, costo


def aprendizaje(vig, dias=None):
    dias = dias or vig.cfg.get("revision", {}).get("dias_aprendizaje", 60)
    desde = (B.ahora_et() - timedelta(days=dias)).isoformat()
    xs = filas(vig, desde=desde)
    if len(xs) < MIN_N:
        return f"🧠 Aprendizaje: solo {len(xs)} trades cerrados en {dias} días; hace falta más muestra.", 0, 0.0
    base = vig.cfg["riesgo"]
    grupos = agrupar(xs)
    barrido = barrido_filtro(xs, base)
    estab = mitades(xs, base)
    num = texto_numeros_semana(xs, grupos, barrido)
    datos = {"dias": dias, "total": resumen(xs),
             "grupos": {k: [g for g in v if g["n"] >= MIN_N] for k, v in grupos.items()},
             "filtro_actual": {k: base[k] for k in ("rr_parcial_min", "rr_final_min", "stop_atr_max")},
             "barrido": barrido, "estabilidad_filtro_actual": estab}
    texto, tok, costo = con_ia(vig, SIS_SEM, datos, 1000)
    if texto:
        num += "\n\n🤖 " + B.esc(texto.strip())
    return num, tok, costo


def partir(texto, maxlen=3900):
    """Telegram admite ~4096 caracteres por mensaje."""
    partes, actual = [], ""
    for linea in texto.split("\n"):
        if len(actual) + len(linea) + 1 > maxlen:
            partes.append(actual); actual = ""
        actual += linea + "\n"
    if actual.strip():
        partes.append(actual)
    return partes
