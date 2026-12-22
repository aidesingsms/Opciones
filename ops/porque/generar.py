"""Genera /oficina/porque/: por qué el motor activó o descartó cada gatillo del último día con datos.
Lee el Registro en solo lectura; no calcula señales ni envía órdenes. Uso: python3 generar.py [salida.html]"""
import datetime as D, importlib.util, json, os, re, sqlite3, sys, time

sys.dont_write_bytecode = True
AQUI = os.path.dirname(os.path.abspath(__file__))
TARJETA = os.path.join(AQUI, "..", "tarjeta")
sys.path.insert(0, TARJETA)   # generar.py de la tarjeta importa marcador.py de su carpeta
_e = importlib.util.spec_from_file_location("tarjeta_generar", os.path.join(TARJETA, "generar.py"))
_t = importlib.util.module_from_spec(_e); _e.loader.exec_module(_t)
COSTO_R, REG, acierto, franja, hora, minutos = _t.COSTO_R, _t.REG, _t.acierto, _t.franja, _t.hora, _t.minutos

SALIDA = "/opt/opciones/oficina/porque/index.html"
# Límites del filtro A+B del motor (FAB en app/private/index.html). Si cambian allá, cámbialos aquí.
VOL_MAX, PUNTAJE_MAX, PARCIAL_ATR, STOP_ATR = 1.5, 75, 1.5, 2.5
VELA_MIN, MIN_PARCIALES, CUANTIL = 3, 10, 0.75
CON_PARCIAL = ("FINAL", "ENTRADA")   # para llegar a estos resultados el motor pasó antes por la parcial
DESCARTE = re.compile(r"^(CALL|PUT) filtro A\+B: retesteo descartado a ([\d.]+) \((.*)\)$")


def chk(n, ok, valor, texto): return {"n": n, "ok": ok, "v": valor, "t": texto}   # ok None = dato informativo


def base_retesteo(lado, espera=None):
    d = "encima" if lado == "CALL" else "debajo"
    return [chk("Cruce previo", True, "confirmado", f"Antes, una vela de 3 min cerró por {d} de la entrada y del VWAP, con el GEX al día."),
            chk("Retesteo", True, f"vela {espera}" if espera else "tocó", "El precio volvió a la entrada (a 0.25 ATR o menos)."),
            chk("Cierre", True, "respetó", f"Tras volver, la vela cerró otra vez por {d} de la entrada."),
            chk("Vela", True, "fuerte", "La vela cerró con fuerza hacia el lado del gatillo.")]


def limite(n, valor, maximo, fmt, bien):
    if valor is None: return chk(n, None, "sin dato", f"{n}: el motor no guardó este dato.")
    ok = valor < maximo
    return chk(n, ok, fmt.format(valor), f"{bien} ({fmt.format(valor)}; el límite es {fmt.format(maximo)})." if ok else f"{n} en {fmt.format(valor)}; el límite es {fmt.format(maximo)}.")


def chequeos_activado(g, snap):
    plan, atr = snap.get("plan") or {}, g["atr"]
    puntaje, conv = (snap.get("scoreObj") or {}).get("score"), g["conviccion"]
    if g["modo"] == "PREMERCADO":
        info = lambda n, v: chk(n, None, v, f"{n}: {v}. Solo informa; en esta entrada no bloquea.")
        return [chk("Ruptura", True, "confirmada", f"Una vela de 5 min cerró fuera del rango del premercado. {plan.get('entrySrc', '')}".strip() + "."),
                chk("Ventana", True, "9:30 a 9:45", "Esta entrada solo se permite de 9:30 a 9:45."),
                info("Volumen", "sin dato" if g["volx"] is None else f"{g['volx']:.1f}×"), info("Convicción", (conv or "sin dato").lower()),
                info("Puntaje", "sin dato" if puntaje is None else str(round(puntaje)))]
    if snap.get("reent") or g["modo"] != "RETESTEO":
        return [chk("Entrada", True, (g["ruta"] or g["modo"]).lower(), "El motor activó esta entrada por una ruta que no pasa por el filtro A+B.")]
    en_atr = lambda nivel: abs(nivel - g["entrada"]) / atr if atr and nivel is not None else None
    return base_retesteo(g["direccion"], snap.get("wait")) + [
        limite("Volumen", g["volx"], VOL_MAX, "{:.1f}×", "Volumen tranquilo: no es una entrada de impulso"),
        chk("Convicción", None if not conv else conv != "ALTA", (conv or "sin dato").lower(), "La convicción no es ALTA. El filtro descarta las ALTA porque suelen entrar tarde." if conv else "Convicción: el motor no guardó este dato."),
        limite("Puntaje", puntaje, PUNTAJE_MAX, "{:.0f}", "El puntaje no es de impulso"),
        limite("Parcial", en_atr(g["parcial"]), PARCIAL_ATR, "{:.1f} ATR", "La parcial está cerca"),
        limite("Stop", en_atr(g["stop"]), STOP_ATR, "{:.1f} ATR", "El stop no está demasiado lejos"),
        chk("Horario", True, "permitido", "No es la última media hora del mercado.")]


def descarte(fila):
    """Convierte una línea 'retesteo descartado' del log del motor en una ficha NO ENTRAR; None si no lo es."""
    m = DESCARTE.match(fila["txt"])
    if not m: return None
    lado, precio, motivos = m.group(1), float(m.group(2)), m.group(3).split(" · ")
    L, usados = base_retesteo(lado), set()
    for n, clave in (("Volumen", "volumen"), ("Convicción", "convicción"), ("Puntaje", "puntaje"), ("Parcial", "parcial a"), ("Stop", "stop a")):
        x = next((q for q in motivos if q.startswith(clave)), None)
        if x: usados.add(x)
        corto = re.sub(r"\s*\(.*\)$", "", x[len(clave):]).strip() if x else "no bloqueó"
        L.append(chk(n, not x, corto, f"{x[0].upper()}{x[1:]}: fuera del límite del filtro A+B." if x else f"{n}: no bloqueó la entrada."))
    L += [chk("Otro", False, q, f"El motor también indicó: {q}.") for q in motivos if q not in usados]
    return {"id": f"d-{fila['clave']}"[:80], "tk": fila["ticker"], "lado": lado, "hora": fila["t"], "bloq": True, "precio": precio, "chk": L}


def toco_parcial(g): return bool(g["ts_parcial"]) or g["resultado"] in CON_PARCIAL


def historial(iguales, g):
    """acierto() de la tarjeta, contando también los que tocaron la parcial sin que el Registro anotara la hora."""
    return acierto([{**r, "ts_parcial": toco_parcial(r)} for r in iguales], g)


def validez_de(cerrados):
    ms = sorted(minutos(r["ts"], r["ts_parcial"]) for r in cerrados if r["ts_parcial"])
    return round(ms[int(len(ms) * CUANTIL)]) if len(ms) >= MIN_PARCIALES else None


def ficha(g, cerrados, hoy):
    snap = json.loads(g["snapshot"] or "{}")
    iguales = [r for r in cerrados if (r["modo"] == "PREMERCADO") == (g["modo"] == "PREMERCADO")]
    abierto, inicio = g["estado"] != "CERRADO", hora(g["ts"])
    return {"id": f"g-{g['id']}", "tk": g["ticker"], "lado": g["direccion"], "bloq": False, "hora": (inicio + D.timedelta(minutes=VELA_MIN)).strftime("%H:%M"),
            "inicio": inicio.timestamp(), "abierto": abierto, "viejo": abierto and g["ts"][:10] != hoy, "contrato": g["et_contrato"],
            "entrada": g["entrada"], "stop": g["stop"], "parcial": g["parcial"], "final": g["final"], "validez": validez_de(iguales),
            "minParcial": round(minutos(g["ts"], g["ts_parcial"])) if g["ts_parcial"] else None,
            "por100": round(100 * (g["r_final"] - COSTO_R)) if not abierto and g["r_final"] is not None else None,
            "modo": "premercado" if g["modo"] == "PREMERCADO" else "retesteo", "franja": franja(g["ts"]),
            "tocoParcial": toco_parcial(g), "alFinal": g["resultado"] == "FINAL", "acierto": historial(iguales, g), "chk": chequeos_activado(g, snap)}


def datos(c, ahora):
    hoy = ahora.strftime("%Y-%m-%d")
    G = [dict(r) for r in c.execute("select * from gatillos where ticker!='BTC' order by ts")]
    L = [dict(r) for r in c.execute("select * from log_motor where txt like '%retesteo descartado%' and ticker!='BTC' order by ts_visto")]
    dia = max([g["ts"][:10] for g in G] + [x["ts_visto"][:10] for x in L], default=hoy)
    cerrados = [g for g in G if g["estado"] == "CERRADO" and g["r_final"] is not None]
    F = [ficha(g, cerrados, hoy) for g in G if g["ts"][:10] == dia] + [d for x in L if x["ts_visto"][:10] == dia and (d := descarte(x))]
    return {"dia": dia, "hoy": hoy, "generado": ahora.timestamp(), "fichas": sorted(F, key=lambda f: f["hora"], reverse=True)}


def main():
    from zoneinfo import ZoneInfo
    c = sqlite3.connect(REG, uri=True, timeout=10); c.row_factory = sqlite3.Row
    d = datos(c, D.datetime.fromtimestamp(time.time(), ZoneInfo("America/New_York"))); c.close()
    with open(os.path.join(AQUI, "plantilla.html"), encoding="utf-8") as f: html = f.read()
    html = html.replace("__DATOS__", json.dumps(d, ensure_ascii=False).replace("<", "\\u003c"))
    destino = sys.argv[1] if len(sys.argv) > 1 else SALIDA
    with open(destino + ".tmp", "w", encoding="utf-8") as f: f.write(html)
    os.replace(destino + ".tmp", destino)
    print(f"{destino}: {d['dia']} · {len(d['fichas'])} fichas")


if __name__ == "__main__": main()
