#!/usr/bin/env python3
"""bot-pm v5 — cambios aprobados por Orlando el 11-dic-2026 tras el análisis de selección adversa:
  - precio mínimo (precio_min): por debajo de 0.85 el precio del libro casi siempre es viejo/sin volumen y solo se llenaba
    cuando la llamada iba a fallar (8 llenadas, 25 % de acierto; 177 sin llenar, 86 % de acierto)
  - calibración por PRECIO DEL MERCADO (calib_modo="precio"): acierto real de la sombra en llamadas de la misma ventana cuyo
    precio de Polymarket al bloquear estaba a ±calib_banda del precio actual (cota baja de Wilson), contra precio + comisión
  - freno automático: si tras freno_n operaciones llenadas (desde freno_desde) el acierto baja de freno_acierto o la pérdida
    llega a freno_perdida, crea el archivo PARAR (el mismo interruptor del panel) y deja de abrir operaciones
  - registro del llenado: el latido y `python bot_pm.py v5` muestran órdenes enviadas, llenadas, acierto y PnL desde freno_desde
El bot sigue enviando UNA orden límite IOC por ventana con los mismos límites duros ($/op, pérdida máx. del día, precio máx.).
Uso: python3 parche_bot_v5.py [ruta bot_pm.py]   (idempotente; respalda antes de escribir; compila antes de guardar)
"""
import shutil
import sys
import time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/polymarket/bot/bot_pm.py")
MARCA = "bot-pm v5"
CAMBIOS = [
    ('"""Bot Aidesing Market -> Polymarket US. bot-pm v1 · latido v2 · calibracion v1 · verificar llenado v3 · stop sombra v4\n',
     '"""Bot Aidesing Market -> Polymarket US. bot-pm v1 · latido v2 · calibracion v1 · verificar llenado v3 · stop sombra v4 · bot-pm v5\n'
     'v5 (11-dic-2026): precio mínimo, calibración por precio del mercado, freno automático y registro del llenado.\n'),
    ('    c.setdefault("stop_cada_seg", 2)\n    return c\n',
     '    c.setdefault("stop_cada_seg", 2)\n'
     '    # bot-pm v5\n'
     '    c.setdefault("precio_min", 0.0)          # no compra por debajo de esto (precio viejo del libro → selección adversa)\n'
     '    c.setdefault("calib_modo", "narrador")   # "precio": acierto de la sombra por precio de Polymarket · "narrador": por p del Narrador\n'
     '    c.setdefault("calib_banda", 0.025)       # ± alrededor del precio actual para buscar llamadas parecidas\n'
     '    c.setdefault("comision_pct", 0.015)      # comisión estimada sobre el costo (se suma al precio para medir la ventaja)\n'
     '    c.setdefault("freno_n", 20)              # operaciones llenadas antes de evaluar el freno\n'
     '    c.setdefault("freno_acierto", 0.90)      # se detiene si el acierto de las llenadas baja de esto\n'
     '    c.setdefault("freno_perdida", 10.0)      # se detiene si la pérdida acumulada llega a esto\n'
     '    c.setdefault("freno_desde", "")          # "AAAA-MM-DD HH:MM:SS": desde cuándo se cuentan las operaciones del freno\n'
     '    return c\n'),
    ('                out.append((r["ventana"], p, gano))\n',
     '                out.append((r["ventana"], p, gano, num(r.get("precio_lado"))))   # v5: + precio de Polymarket al bloquear\n'),
    ('def estado(activo):\n',
     'def p_calibrada_precio(C, ventana, precio):\n'
     '    """v5: acierto real de la sombra en llamadas de la misma ventana cuyo precio de Polymarket al bloquear estaba a\n'
     '    ±calib_banda de este precio. Devuelve (p_conservadora, n, cómo) o (None, n, motivo)."""\n'
     '    F = [x for x in resultados_sombra() if x[0] == ventana and len(x) > 3 and x[3] is not None and abs(x[3] - precio) <= C["calib_banda"]]\n'
     '    if len(F) < C["calib_min_llamadas"]:\n'
     '        return None, len(F), "pocos datos en esa banda de precio"\n'
     '    g = sum(x[2] for x in F)\n'
     '    return wilson_bajo(g, len(F), C["calib_z"]), len(F), f"precio {precio:.2f}±{C[\'calib_banda\']:.3f}, acierto {g / len(F) * 100:.0f}%"\n\n\n'
     'def resumen_v5(C, filas=None):\n'
     '    """v5: órdenes reales desde freno_desde: enviadas, llenadas, acierto y PnL de las llenadas con resultado."""\n'
     '    desde = C.get("freno_desde") or ""\n'
     '    R = [r for r in (filas if filas is not None else leer_ops()) if r.get("modo") == "real" and r.get("orden_id") and r["ts_et"] >= desde]\n'
     '    llen = [r for r in R if num(r.get("llenado")) and num(r.get("llenado")) > 0]\n'
     '    res = [r for r in llen if r.get("pnl") not in ("", None)]\n'
     '    gan = sum(1 for r in res if float(r["pnl"]) > 0)\n'
     '    return {"desde": desde, "enviadas": len(R), "llenadas": len(llen), "con_resultado": len(res), "ganadas": gan,\n'
     '            "acierto": round(gan / len(res), 3) if res else None, "pnl": round(sum(float(r["pnl"]) for r in res), 2)}\n\n\n'
     'def estado(activo):\n'),
    ('    def puede(self, C):\n        if os.path.exists(PARAR):\n            return "interruptor PARAR activo"\n',
     '    def puede(self, C):\n        if os.path.exists(PARAR):\n            return "interruptor PARAR activo"\n'
     '        f = self.freno(C)   # v5\n        if f:\n            return f\n'),
    ('    # ---------- entrada ----------\n',
     '    def freno(self, C):\n'
     '        """v5: si las operaciones llenadas desde freno_desde no aguantan, crea PARAR (como el botón del panel) y se detiene."""\n'
     '        v = resumen_v5(C)\n'
     '        motivo = None\n'
     '        if v["con_resultado"] >= C["freno_n"] and (v["acierto"] or 0) < C["freno_acierto"]:\n'
     '            motivo = f"freno v5: acierto {v[\'acierto\'] * 100:.0f}% en {v[\'con_resultado\']} llenadas (< {C[\'freno_acierto\'] * 100:.0f}%)"\n'
     '        elif v["pnl"] <= -abs(C["freno_perdida"]):\n'
     '            motivo = f"freno v5: pérdida acumulada {v[\'pnl\']:+.2f} (límite -{abs(C[\'freno_perdida\']):.2f})"\n'
     '        if motivo:\n'
     '            try:\n'
     '                with open(PARAR, "w") as fh:\n'
     '                    fh.write(datetime.now(ET).isoformat(timespec="seconds") + " " + motivo + "\\n")\n'
     '                log.warning("%s · se creó PARAR: revisar antes de volver a encender", motivo)\n'
     '            except OSError as e:\n'
     '                log.warning("freno v5: no pude crear PARAR: %s", e)\n'
     '        return motivo\n\n'
     '    # ---------- entrada ----------\n'),
    ('        if base is None:\n            return fin("sin precio en el libro")\n',
     '        if base is None:\n            return fin("sin precio en el libro")\n'
     '        if base < C["precio_min"]:   # v5: precio barato = casi siempre viejo o sin volumen (selección adversa)\n'
     '            return fin(f"precio {base:.2f} < mínimo {C[\'precio_min\']:.2f} (probable precio viejo del libro)")\n'),
    ('        if C["usar_calibracion"]:\n            pc, n, como = p_calibrada(C, f"{w}m", L["p"])\n',
     '        if C["usar_calibracion"] and C["calib_modo"] == "precio":   # v5: acierto real de la sombra a este precio de mercado\n'
     '            pc, n, como = p_calibrada_precio(C, f"{w}m", base)\n'
     '            if pc is None:\n'
     '                return fin(f"calibración por precio sin datos suficientes ({n} llamadas {w}m cerca de {base:.2f}, mínimo {C[\'calib_min_llamadas\']})")\n'
     '            p_usada, cal_txt = pc, f"calibrada por precio {pc*100:.1f}% (n={n}, {como})"\n'
     '        elif C["usar_calibracion"]:\n            pc, n, como = p_calibrada(C, f"{w}m", L["p"])\n'),
    ('        ventaja = p_usada - precio\n',
     '        # v5: en modo "precio" la ventaja se mide contra el ask real (la IOC llena al mejor precio disponible, hasta el límite),\n'
     '        # más la comisión; el +deslizamiento queda solo en el límite para que la orden sí se llene\n'
     '        ventaja = p_usada - (base if C["calib_modo"] == "precio" else precio) * (1 + C["comision_pct"])\n'),
    ('             "saldo": self.saldo, "saldo_ts": int(self.saldo_ts * 1000), "ultimo": self.ultimo}',
     '             "saldo": self.saldo, "saldo_ts": int(self.saldo_ts * 1000), "ultimo": self.ultimo, "v5": resumen_v5(C)}'),
    ('    elif len(sys.argv) > 1 and sys.argv[1] == "stop":\n        resumen_stop()\n',
     '    elif len(sys.argv) > 1 and sys.argv[1] == "stop":\n        resumen_stop()\n'
     '    elif len(sys.argv) > 1 and sys.argv[1] == "v5":   # v5: llenado y acierto desde freno_desde\n'
     '        print(json.dumps(resumen_v5(cfg()), ensure_ascii=False, indent=1))\n'),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: bot-pm v5 ya está aplicado")
        return 0
    for ref, nuevo in CAMBIOS:
        if t.count(ref) != 1:
            print(f"ABORTO: la referencia aparece {t.count(ref)} veces: {ref[:90]!r}")
            return 1
        t = t.replace(ref, nuevo)
    compile(t, str(RUTA), "exec")
    resp = RUTA.with_name(RUTA.name + ".bak-v5-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp)
    RUTA.write_text(t, encoding="utf-8")
    print("bot-pm v5 aplicado · respaldo:", resp.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
