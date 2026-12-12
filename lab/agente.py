#!/usr/bin/env python3
"""agente v1 — Laboratorio, fase 2: revisión semanal de estrategias (sábado 10:00 ET, dentro del servicio lab).

Pasos (todo solo lectura; nunca toca el motor, Vigía ni envía órdenes):
  1. Salud: re-examina las reglas que existen (ruptura del premercado del motor) y el R de los gatillos reales del Registro.
  2. Observación en papel: las recetas que pasaron el examen se siguen con los días NUEVOS de la bodega. Tras OBS_DIAS días y
     OBS_MIN operaciones con R positivo se PROPONEN en la oficina (Aprobar/Rechazar con PIN, el mismo mecanismo del lab).
  3. Búsqueda con IA (Claude + búsqueda web): estrategias conocidas traducidas a RECETAS del banco (bloques fijos, nunca
     código). Cada receta se valida (banco.validar) y pasa el examen (banco.examen). Tope de gasto: LAB_IA_TOPE_USD por semana.
  4. Escribe /app/datos/semanal.json (lo muestra la oficina → Lab) y manda un resumen corto por Telegram (solo sendMessage).

Uso:
  python agente.py --ahora          # corre ya la revisión completa (con IA si hay clave y presupuesto)
  python agente.py --sin-ia         # salud + observación, sin gastar IA
  python agente.py --estado         # muestra estrategias guardadas y gasto de la semana
  python agente.py --papel premercado_motor   # sigue en papel una receta fija del banco desde mañana
"""
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta

import banco
from lab import ET, REG, COSTO_R, con_ro, esc_h, ldb, log, tg, ts_et, ahora_txt

MODELO = os.environ.get("LAB_IA_MODELO", "claude-sonnet-5-5")
TOPE_USD = float(os.environ.get("LAB_IA_TOPE_USD", "2.0"))          # acordado con Orlando: US$2 por semana
MAX_BUSQUEDAS = int(os.environ.get("LAB_IA_BUSQUEDAS", "6"))        # búsquedas web por llamada
MAX_LLAMADAS = 3                                                    # la inicial + hasta 2 continuaciones (pause_turn)
RESERVA_LLAMADA = 0.60                                              # US$ máx. que puede costar una llamada (se exige libre antes)
MAX_RECETAS = 5
MAX_OBSERVACION = int(os.environ.get("LAB_MAX_OBSERVACION", "6"))
OBS_DIAS = int(os.environ.get("LAB_OBS_DIAS", "15"))                # días de mercado nuevos antes de proponer
OBS_MIN = int(os.environ.get("LAB_OBS_MIN", "10"))                  # operaciones nuevas mínimas antes de proponer
SALIDA = os.environ.get("LAB_SEMANAL", "/app/datos/semanal.json")
# Precios US$ por millón de tokens (entrada, salida, lectura de caché, escritura de caché 5 min) — platform.claude.com/pricing
PRECIOS = {"claude-sonnet-5-5": (2.0, 10.0, 0.10, 2.50)}
PRECIO_DESCONOCIDO = (5.0, 25.0, 0.50, 6.25)                        # si responde otro modelo (respaldo), se cobra de más, nunca de menos
USD_BUSQUEDA = 10.0 / 1000


# ---------------------------------------------------------------- base de datos (lab.db)
def db():
    c = ldb()
    c.executescript("""
    create table if not exists banco_estrategias(
      nombre text primary key, receta text not null, fuente text, origen text, creada text, estado text, motivo text,
      examen text, desde_papel text, papel text, ts text);
    create table if not exists ia_gasto(id integer primary key, ts text, semana text, modelo text, entrada integer, salida integer,
      cache_lee integer, cache_escribe integer, busquedas integer, usd real, nota text);
    """)
    return c


def semana(d=None):
    y, w, _ = (d or datetime.now(ET).date()).isocalendar()
    return f"{y}-S{w:02d}"


def gasto_semana(c):
    return c.execute("select coalesce(sum(usd),0) from ia_gasto where semana=?", (semana(),)).fetchone()[0]


# ---------------------------------------------------------------- 1. salud de lo que ya existe
def salud():
    out = []
    hace = (datetime.now(ET).date() - timedelta(days=14)).isoformat()
    for nombre in ("premercado_motor",):
        r = banco.probar(nombre)
        rec = banco.probar(nombre, desde=hace, solo_ops=True)
        out.append({"nombre": nombre, "que": banco.RECETAS[nombre]["descripcion"], "veredicto": r["veredicto"], "n": r["n"],
                    "r_medio": r.get("r_medio"), "nuevos": r.get("nuevos"), "azar": r.get("azar"),
                    "reciente_n": len(rec), "reciente_r": round(sum(o["r"] for o in rec) / len(rec), 3) if rec else None})
    out.append(salud_motor())
    try:
        out.append(salud_motor_nuevo())   # motor-nuevo v1
    except Exception as e:  # noqa: BLE001 — la revisión sigue aunque esto falle
        out.append({"nombre": "motor con la regla nueva", "error": str(e)[:120]})
    return out


def salud_motor_nuevo():
    """motor-nuevo v1: la regla nueva del motor (filtro A+B + nada después de 15:30, desde el 12-dic-2026) con sus gatillos reales.
    Antes del cambio se muestra lo que la regla habría tomado (examen de probar_motor.py) como referencia."""
    import probar_motor as PM, lab as LB
    trades, precios, _ = LB.cargar()
    nuevos = [t for t in trades if t["_dia"] >= "2026-12-14"]
    ref = [t for t in trades if t["_dia"] < "2026-12-14" and PM.regla(t)]
    med = lambda L: round(sum(L) / len(L) - COSTO_R, 3) if L else None
    rm = lambda L: [max(-1.5, min(10.0, float(t["r_final"]))) for t in L if t.get("r_final") not in (None, "")]
    rp = lambda L: [v for t in L if (v := PM.r_parcial(t, precios)) is not None]
    vivo_m, vivo_p = rm(nuevos), rp(nuevos)
    return {"nombre": "motor con la regla nueva", "que": "gatillos reales desde el 14-dic (filtro A+B + nada después de 15:30) · R neto · salida del motor / vendiendo en la parcial",
            "n": len(vivo_m), "r_medio": med(vivo_m),
            "detalle": (f"en vivo: {len(vivo_m)} gatillos · salida del motor {med(vivo_m) if vivo_m else '—'}R · vendiendo en la parcial "
                        f"{med(vivo_p) if vivo_p else '—'}R ({len(vivo_p)}) · referencia antes del cambio ({len(ref)} gatillos): "
                        f"{med(rm(ref))}R / {med(rp(ref))}R"),
            "veredicto": ("SIN DATOS" if not vivo_m else "SANO" if (med(vivo_m) or 0) > 0 else "REVISAR")}


def salud_motor():
    """R neto por semana de los gatillos reales cerrados (Registro, solo lectura)."""
    try:
        c = con_ro(REG)
        filas = c.execute("select ts, r_final from gatillos where r_final is not null").fetchall()
        c.close()
    except sqlite3.Error as e:
        return {"nombre": "gatillos del motor", "error": str(e)[:120]}
    por = {}
    for ts, r in filas:
        d = ts_et(ts)
        if d:
            por.setdefault(semana(d.date()), []).append(max(-1.5, min(10.0, r)) - COSTO_R)
    sem = sorted(por)[-6:]
    ult4 = [x for s in sem[-4:] for x in por[s]]
    return {"nombre": "gatillos del motor", "que": "R neto por gatillo cerrado (Registro), últimas semanas",
            "semanas": [{"semana": s, "n": len(por[s]), "r": round(sum(por[s]) / len(por[s]), 3)} for s in sem],
            "n": len(ult4), "r_medio": round(sum(ult4) / len(ult4), 3) if ult4 else None,
            "veredicto": "SANO" if ult4 and sum(ult4) > 0 else ("SIN DATOS" if not ult4 else "REVISAR")}


# ---------------------------------------------------------------- 2. observación en papel y propuestas
def observar(c, avisos, tg_cambios=False):
    """tg_cambios=True: avisa por Telegram cada cambio de estado (corrida diaria, sin resumen)."""
    hoy = datetime.now(ET).date().isoformat()
    n_avisos = len(avisos)
    sincronizar_decisiones(c)
    for e in c.execute("select * from banco_estrategias where estado='OBSERVACION'").fetchall():
        rec = json.loads(e["receta"])
        ops = banco.probar(e["nombre"], rec, desde=e["desde_papel"], solo_ops=True)
        dias = len({o["dia"] for o in ops}) if ops else dias_nuevos(rec, e["desde_papel"])
        r = round(sum(o["r"] for o in ops) / len(ops), 3) if ops else None
        papel = {"n": len(ops), "dias": dias, "r": r, "al": hoy}
        estado, motivo = "OBSERVACION", None
        if e["origen"] == "base":       # regla que YA está en el motor: se confirma o se alerta, no se propone
            if dias >= OBS_DIAS and len(ops) >= OBS_MIN:
                estado = "CONFIRMADA" if r > 0 else "ALERTA"
                motivo = f"Papel: {len(ops)} op. en {dias} días · {r:+.2f}R con costo"
                avisos.append(("✅ " if r > 0 else "⚠️ ") + f"{e['nombre']} (regla del motor) en papel: {motivo}"
                              + ("" if r > 0 else " — conviene revisar la regla"))
        elif dias >= OBS_DIAS and len(ops) >= OBS_MIN and r > 0:
            estado = "PROPUESTA"; proponer(c, e, rec, papel); avisos.append(f"🗳️ {e['nombre']} pasó la observación ({len(ops)} op. · {r:+.2f}R): espera tu ✔ en la oficina")
        elif len(ops) >= OBS_MIN and r <= 0:
            estado, motivo = "RETIRADA", f"No aguantó en papel: {r:+.2f}R en {len(ops)} operaciones"
            avisos.append(f"🗑️ {e['nombre']} retirada: {r:+.2f}R en papel")
        elif dias >= 3 * OBS_DIAS and len(ops) < OBS_MIN:
            estado, motivo = "RETIRADA", f"Muy pocas operaciones en papel ({len(ops)} en {dias} días)"
        c.execute("update banco_estrategias set papel=?, estado=?, motivo=coalesce(?,motivo), ts=? where nombre=?",
                  (json.dumps(papel), estado, motivo, ahora_txt(), e["nombre"]))
    c.commit()
    if tg_cambios:
        for a in avisos[n_avisos:]:
            tg("🔬 <b>Lab · papel</b>\n" + esc_h(a))


def dias_nuevos(rec, desde):
    tks = rec.get("tks") or banco.TKS
    return len({str(d) for d in banco.dias(tks[0], rec.get("velas", 5)) if str(d) > desde})


def poner_en_papel(nombre, desde=None):
    """Pone en observación en papel una receta fija del banco (p. ej. la regla del motor premercado_motor)."""
    if nombre not in banco.RECETAS:
        raise SystemExit(f"no existe la receta {nombre}: {', '.join(banco.RECETAS)}")
    c = db(); hoy = datetime.now(ET).date().isoformat(); desde = desde or hoy
    ex = banco.probar(nombre)
    c.execute("insert or replace into banco_estrategias(nombre,receta,fuente,origen,creada,estado,motivo,examen,desde_papel,ts) values(?,?,?,?,?,?,?,?,?,?)",
              (nombre, json.dumps(banco.RECETAS[nombre], ensure_ascii=False), None, "base", hoy, "OBSERVACION",
               f"En papel desde el día siguiente a {desde} (solo días nuevos de la bodega)",
               json.dumps({k: v for k, v in ex.items() if k != "descripcion"}, ensure_ascii=False), desde, ahora_txt()))
    c.commit(); c.close()
    return ex


def proponer(c, e, rec, papel):
    """Crea la decisión en el mismo circuito del lab (oficina → Aprobar/Rechazar con PIN). El motor NO cambia solo."""
    ex = json.loads(e["examen"] or "{}")
    clave = "banco|" + e["nombre"]
    salida_txt = f"banco · objetivo {rec['objetivo']}R · salida {rec['salida']}"
    # bloques con un nombre que el lab no conoce: papel_actualizar los salta (este seguimiento lo hace el agente)
    c.execute("insert or ignore into candidatas(clave,receta,bloques,salida,desde,estado,ts_estado,n_lab,r_lab_oos,r_lab_neto,n_papel,r_papel,dias_papel) "
              "values(?,?,?,?,?,'LISTA',?,?,?,?,?,?,?)",
              (clave, e["nombre"], json.dumps(["banco:" + e["nombre"]]), salida_txt, e["desde_papel"], ahora_txt(), ex.get("n"),
               ex.get("nuevos"), ex.get("r_medio"), papel["n"], papel["r"], papel["dias"]))
    cid = c.execute("select id from candidatas where clave=?", (clave,)).fetchone()[0]
    texto = (f"Estrategia nueva del banco: {e['nombre']} — {rec.get('descripcion', '')[:160]}. "
             f"Examen: {ex.get('n')} op. · {ex.get('r_medio', 0):+.2f}R con costo. "
             f"En papel: {papel['n']} op. en {papel['dias']} días · {papel['r']:+.2f}R. Fuente: {e['fuente'] or 'n/d'}")
    c.execute("insert into decisiones(ts,candidata_id,texto) values(?,?,?)", (ahora_txt(), cid, texto))


def sincronizar_decisiones(c):
    """Si Orlando aprobó o rechazó en la oficina, el estado pasa a la estrategia."""
    for f in c.execute("select clave, estado from candidatas where clave like 'banco|%' and estado in ('APROBADA','RECHAZADA')"):
        c.execute("update banco_estrategias set estado=?, ts=? where nombre=? and estado='PROPUESTA'", (f["estado"], ahora_txt(), f["clave"][6:]))


# ---------------------------------------------------------------- 3. búsqueda con IA
def precio(modelo):
    return PRECIOS.get(modelo, PRECIO_DESCONOCIDO)


def costo(u, modelo):
    pi, po, pcr, pcw = precio(modelo)
    st = getattr(u, "server_tool_use", None)
    busq = (getattr(st, "web_search_requests", 0) or 0) if st else 0
    ent, sal = u.input_tokens or 0, u.output_tokens or 0
    cr, cw = getattr(u, "cache_read_input_tokens", 0) or 0, getattr(u, "cache_creation_input_tokens", 0) or 0
    usd = (ent * pi + sal * po + cr * pcr + cw * pcw) / 1e6 + busq * USD_BUSQUEDA
    return usd, (ent, sal, cr, cw, busq)


def prompt_busqueda(c):
    vistas = [f"- {f['nombre']} ({f['estado']}): {json.loads(f['receta']).get('descripcion', '')[:90]}"
              for f in c.execute("select nombre, estado, receta from banco_estrategias order by creada desc limit 40")]
    fijas = [f"- {k}: {v['descripcion']}" for k, v in banco.RECETAS.items()]
    return f"""Eres el investigador del Laboratorio de un trader de opciones 0DTE/1DTE (CALL/PUT) sobre acciones y ETF de EE. UU.
Busca en la web estrategias INTRADÍA conocidas y documentadas (artículos académicos, libros o sitios serios de trading;
evita blogs de venta de señales) que se puedan probar con velas de 1 o 5 minutos. Elige como máximo {MAX_RECETAS} distintas entre sí
y distintas de las que ya probamos. Para cada una escribe una RECETA con este formato exacto (bloques fijos; no puedes escribir código):

{banco.RECETA_GENERICA_DOC}

Tickers con datos: {", ".join(banco.TKS)}. Datos: ~28 sesiones de nov–dic 2026 (5 min con premercado; 1 min ~20 días).
NO hay: nivel 2, flujo de opciones histórico, primas de opciones, años de historia, noticias. Si una estrategia necesita eso o no se
puede expresar con los bloques, ponla en "descartadas" con el motivo (no la fuerces).

Ya existen (no repetir):
{chr(10).join(fijas + vistas) or "- ninguna"}

Responde en español. Al final escribe UN bloque ```json con este objeto y nada después:
{{"recetas": [{{...receta..., "idea": "1 frase de por qué debería funcionar"}}], "descartadas": [{{"nombre": "...", "fuente": "https://...", "motivo": "..."}}]}}"""


def llamar_ia(c, avisos):
    """Devuelve (texto final, resumen de gasto) o (None, motivo). Corta antes de pasar el tope semanal."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None, "sin ANTHROPIC_API_KEY en el lab"
    import anthropic
    cliente = anthropic.Anthropic(max_retries=2, timeout=600)
    mensajes = [{"role": "user", "content": prompt_busqueda(c)}]
    total = {"usd": 0.0, "busquedas": 0, "llamadas": 0}
    for _ in range(MAX_LLAMADAS):
        libre = TOPE_USD - gasto_semana(c)
        if libre < RESERVA_LLAMADA:
            avisos.append(f"IA detenida: quedan US${libre:.2f} de US${TOPE_USD:.2f} esta semana")
            return None, total
        try:
            resp = cliente.beta.messages.create(
                model=MODELO, max_tokens=16000, messages=mensajes,
                tools=[{"type": "web_search_20260209", "name": "web_search", "max_uses": MAX_BUSQUEDAS}],
                output_config={"effort": "medium"},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        except anthropic.RateLimitError as e:
            avisos.append("IA: límite de uso de la API, se reintenta la próxima semana"); log("ia 429:", repr(e)[:200]); return None, total
        except anthropic.APIStatusError as e:
            avisos.append(f"IA: error {e.status_code} de la API"); log("ia error:", repr(e)[:300]); return None, total
        except anthropic.APIConnectionError as e:
            avisos.append("IA: sin conexión con la API"); log("ia conexión:", repr(e)[:200]); return None, total
        usd, (ent, sal, cr, cw, busq) = costo(resp.usage, resp.model)
        c.execute("insert into ia_gasto(ts,semana,modelo,entrada,salida,cache_lee,cache_escribe,busquedas,usd,nota) values(?,?,?,?,?,?,?,?,?,?)",
                  (ahora_txt(), semana(), resp.model, ent, sal, cr, cw, busq, usd, resp.stop_reason))
        c.commit()
        total["usd"] += usd; total["busquedas"] += busq; total["llamadas"] += 1; total["modelo"] = resp.model
        log(f"ia: {resp.model} · {ent}+{cr} entrada, {sal} salida, {busq} búsquedas · US${usd:.3f} · {resp.stop_reason}")
        if resp.stop_reason == "pause_turn":            # el servidor pausó la búsqueda: se reenvía tal cual para continuar
            mensajes.append({"role": "assistant", "content": resp.content})
            continue
        if resp.stop_reason == "refusal":
            avisos.append("IA: la respuesta fue rechazada por el modelo"); return None, total
        texto = "".join(b.text for b in resp.content if b.type == "text")
        if resp.stop_reason == "max_tokens":
            avisos.append("IA: respuesta cortada por longitud")
        return texto, total
    avisos.append("IA: no terminó en las llamadas permitidas")
    return None, total


def extraer_json(texto):
    m = re.findall(r"```json\s*(\{.*?\})\s*```", texto or "", re.S)
    cand = m[-1] if m else (texto[texto.find("{"):texto.rfind("}") + 1] if texto and "{" in texto else "")
    try:
        j = json.loads(cand)
        return j if isinstance(j, dict) else {}
    except json.JSONDecodeError:
        return {}


def evaluar(c, recetas, avisos):
    hoy = datetime.now(ET).date().isoformat()
    filas = []
    en_obs = c.execute("select count(*) from banco_estrategias where estado='OBSERVACION'").fetchone()[0]
    for rec in recetas[:MAX_RECETAS]:
        if isinstance(rec, dict):
            rec.setdefault("tipo", "generica"); rec.setdefault("max_dia", 1)
        nombre = str(rec.get("nombre", "?"))[:40] if isinstance(rec, dict) else "?"
        if c.execute("select 1 from banco_estrategias where nombre=?", (nombre,)).fetchone() or nombre in banco.RECETAS:
            filas.append({"nombre": nombre, "estado": "REPETIDA"}); continue
        err = banco.validar(rec)
        if err:
            c.execute("insert into banco_estrategias(nombre,receta,fuente,origen,creada,estado,motivo,ts) values(?,?,?,?,?,?,?,?)",
                      (nombre, json.dumps(rec, ensure_ascii=False)[:4000], str(rec.get("fuente", ""))[:400] if isinstance(rec, dict) else "",
                       "ia", hoy, "INVALIDA", "; ".join(err)[:400], ahora_txt()))
            filas.append({"nombre": nombre, "estado": "INVALIDA"}); continue
        try:
            ex = banco.probar(nombre, rec)
        except Exception as e:  # noqa: BLE001 — una receta rara no debe tumbar la revisión; queda registrada con el error
            ex = {"veredicto": "ERROR", "motivo": repr(e)[:200]}
        estado = ex["veredicto"]
        if estado == "PASA":
            if en_obs < MAX_OBSERVACION:
                estado = "OBSERVACION"; en_obs += 1
                avisos.append(f"🧪 {nombre} pasó el examen ({ex['n']} op. · {ex['r_medio']:+.2f}R): entra en observación en papel")
            else:
                ex["motivo"] += f" · sin cupo de observación ({MAX_OBSERVACION})"
        c.execute("insert into banco_estrategias(nombre,receta,fuente,origen,creada,estado,motivo,examen,desde_papel,ts) values(?,?,?,?,?,?,?,?,?,?)",
                  (nombre, json.dumps(rec, ensure_ascii=False), rec.get("fuente"), "ia", hoy, estado, ex.get("motivo"),
                   json.dumps({k: v for k, v in ex.items() if k != "descripcion"}, ensure_ascii=False), hoy if estado == "OBSERVACION" else None, ahora_txt()))
        filas.append({"nombre": nombre, "estado": estado, "r": ex.get("r_medio"), "n": ex.get("n")})
    c.commit()
    return filas


# ---------------------------------------------------------------- 4. salida para la oficina y Telegram
def exportar(c, res):
    est = []
    for f in c.execute("select * from banco_estrategias order by case estado when 'PROPUESTA' then 0 when 'OBSERVACION' then 1 "
                       "when 'APROBADA' then 2 when 'PASA' then 3 else 4 end, creada desc limit 60"):
        rec = json.loads(f["receta"]) if f["receta"].startswith("{") else {}
        ex = json.loads(f["examen"] or "{}")
        est.append({"nombre": f["nombre"], "descripcion": rec.get("descripcion", ""), "idea": rec.get("idea", ""),
                    "fuente": f["fuente"] if (f["fuente"] or "").startswith("https://") else None, "creada": f["creada"],
                    "estado": f["estado"], "motivo": f["motivo"], "n": ex.get("n"), "r_medio": ex.get("r_medio"), "mitad1": ex.get("mitad1"),
                    "mitad2": ex.get("mitad2"), "nuevos": ex.get("nuevos"), "azar": ex.get("azar"), "papel": json.loads(f["papel"] or "null")})
    out = dict(res, generado=ahora_txt(), estrategias=est, gasto_semana=round(gasto_semana(c), 3), tope_usd=TOPE_USD,
               reglas={"obs_dias": OBS_DIAS, "obs_min": OBS_MIN, "n_min": banco.N_MIN, "costo_r": banco.COSTO_R})
    tmp = SALIDA + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(out, fh, ensure_ascii=False, default=str)
    os.replace(tmp, SALIDA)
    return out


def telegram_resumen(out):
    s = out.get("salud", [])
    lineas = ["🔬 <b>Lab · revisión semanal</b>"]
    for x in s:
        if x.get("r_medio") is not None:
            lineas.append(f"• {esc_h(x['nombre'])}: {x['veredicto']} · {x['r_medio']:+.2f}R ({x['n']} op.)")
    b = out.get("busqueda") or {}
    if b.get("hecha"):
        lineas.append(f"• IA: {b['recetas']} receta(s) probadas, {b['pasan']} pasan · {b['descartadas']} descartadas · US${b['usd']:.2f}")
    elif b.get("motivo"):
        lineas.append(f"• IA: {esc_h(b['motivo'])}")
    lineas += [esc_h(a) for a in out.get("avisos", [])[:6]]
    lineas.append("Detalle en la oficina → Lab. Nada cambia en el motor sin tu ✔.")
    tg("\n".join(lineas))


# ---------------------------------------------------------------- orquestación
def semanal(con_ia=True, avisar=True):
    banco.limpiar_cache()
    c = db()
    avisos, res = [], {}
    try:
        res["salud"] = salud()
        observar(c, avisos, tg_cambios=not avisar)
        busq = {"hecha": False}
        if not con_ia:                  # corrida diaria: conserva la última búsqueda del sábado
            busq = ultima_busqueda() or {"hecha": False, "motivo": "todavía no ha buscado (sábado 10:00 ET)"}
        else:
            texto, info = llamar_ia(c, avisos)
            if texto is None:
                busq["motivo"] = info if isinstance(info, str) else "sin respuesta útil (ver avisos)"
            else:
                j = extraer_json(texto)
                recetas = j.get("recetas") if isinstance(j.get("recetas"), list) else []
                desc = j.get("descartadas") if isinstance(j.get("descartadas"), list) else []
                filas = evaluar(c, recetas, avisos)
                busq = {"hecha": True, "fecha": ahora_txt(), "recetas": len(filas), "usd": round(info["usd"], 3),
                        "busquedas": info["busquedas"], "llamadas": info["llamadas"], "modelo": info.get("modelo"),
                        "pasan": sum(1 for f in filas if f["estado"] in ("OBSERVACION", "PASA")), "resultado": filas,
                        "descartadas": len(desc), "lista_descartadas": [
                            {"nombre": str(d.get("nombre", ""))[:60], "motivo": str(d.get("motivo", ""))[:200],
                             "fuente": d.get("fuente") if str(d.get("fuente", "")).startswith("https://") else None}
                            for d in desc[:10] if isinstance(d, dict)]}
                if not recetas:
                    avisos.append("IA: no devolvió recetas legibles")
        res["busqueda"] = busq
        res["avisos"] = avisos
        out = exportar(c, res)
        if con_ia:                      # una corrida manual sin IA no cuenta como la revisión del sábado
            c.execute("insert or replace into kv values('agente_semana',?)", (semana(),))
            c.commit()
    finally:
        c.close()
    if avisar:
        telegram_resumen(out)
    return out


def ultima_busqueda():
    try:
        with open(SALIDA) as f:
            b = json.load(f).get("busqueda")
        return b if b and b.get("hecha") else None
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        log("semanal.json:", repr(e)[:120]); return None


def imprimir_estado():
    c = db()
    print(f"Semana {semana()} · gasto IA US${gasto_semana(c):.3f} de US${TOPE_USD:.2f}")
    for f in c.execute("select nombre, estado, creada, motivo from banco_estrategias order by creada desc"):
        print(f"  {f['estado']:<12} {f['creada']}  {f['nombre']}  {(f['motivo'] or '')[:80]}")
    c.close()


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--ahora"]:
        o = semanal(con_ia=True, avisar="--sin-telegram" not in a)
        print(json.dumps({k: o[k] for k in ("salud", "busqueda", "avisos", "gasto_semana")}, ensure_ascii=False, indent=1, default=str))
    elif a[:1] == ["--sin-ia"]:
        o = semanal(con_ia=False, avisar="--sin-telegram" not in a)
        print(json.dumps({k: o[k] for k in ("salud", "busqueda", "avisos")}, ensure_ascii=False, indent=1, default=str))
    elif a[:1] == ["--papel"] and len(a) > 1:
        ex = poner_en_papel(a[1], a[2] if len(a) > 2 else None)
        print(f"{a[1]} en papel desde mañana · examen actual: {ex['veredicto']} · {ex.get('n')} op. · {ex.get('r_medio')}R")
    elif a[:1] == ["--estado"]:
        imprimir_estado()
    else:
        print(__doc__)
