"""bot-pm v6 (aprobado por Orlando el 13-dic-2026).
1) Reintentos: la ventana bloqueada se revisa cada reintento_seg hasta seg_min_restantes antes del cierre (antes: un solo
   vistazo en el segundo del bloqueo). Una sola posición por ventana; hasta max_ordenes_ventana IOC sin llenar.
2) Precio límite = el más alto que aún deja ventaja_min después de la comisión (sin pasar de ask + deslizamiento ni del máximo).
   La ventaja anotada es la del precio límite (lo peor que se puede pagar).
3) Errores cortos (sin páginas HTML en la nota) y nota "el mercado no confirma" en vez de "precio viejo del libro".
Uso en el servidor narrador: python3 parche_bot_v6.py /opt/polymarket/bot/bot_pm.py  (respaldo con fecha).
El bot en marcha sigue con el código viejo hasta que se reinicie (pide la passphrase)."""
import shutil
import sys
from datetime import datetime

MARCA = "bot-pm v6"

NUEVO_ENTRAR = '''    # ---------- entrada (bot-pm v6: reintentos durante la ventana) ----------
    def _fila(self, C, a, w, V):
        L = V["lock"]
        return {"ts_et": datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S"), "modo": C["modo"], "activo": a, "ventana": f"{w}m",
                "slug": V["slug"], "lado": L["lado"], "p_llamada": round(L["p"], 4)}

    def anotar(self, fila, nota, **x):
        fila.update(x, nota=nota)
        filas = leer_ops(); filas.append(fila); guardar_ops(filas)
        op = "OPERACIÓN" if fila.get("orden_id") else "SIN OPERAR"
        log.info("%s %s %s %s · %s", op, fila["activo"], fila["ventana"], fila["lado"], nota)
        self.ultimo = f'{fila["ts_et"][11:16]} {op} {fila["activo"]} {fila["ventana"]} {fila["lado"]} · {nota}'

    def terminar(self, slug, fila, nota, **x):
        """La ventana ya no se revisa más; queda una fila con el motivo (y la última razón si hubo varias revisiones)."""
        self.hechas.add(slug)
        S = self.seg.pop(slug, None)
        if S and S["n"] > 1 and not x.get("orden_id") and not S["ordenes"] and S["nota"]:
            nota = f"{nota} · {S['n']} revisiones, última: {S['nota']}"
        self.anotar(fila, nota, **x)

    def vencidas(self):
        """Ventanas que cerraron mientras se seguían revisando (por ejemplo, si faltó el estado del Narrador)."""
        ahora = time.time() * 1000
        for slug, S in list(self.seg.items()):
            if ahora > S["fin"]:
                self.terminar(slug, S["fila"], "la ventana cerró sin entrar")

    def entrar(self, C, a, w, V):
        """Revisa la ventana bloqueada cada reintento_seg hasta seg_min_restantes antes del cierre y opera la primera vez
        que precio y ventaja lo permiten."""
        L, slug = V["lock"], V["slug"]
        S = self.seg.get(slug)
        if S is None:
            S = self.seg[slug] = {"t": 0, "n": 0, "nota": "", "ordenes": 0, "fin": V["fin"], "fila": self._fila(C, a, w, V)}
        if time.time() - S["t"] < C["reintento_seg"]:
            return
        S["t"] = time.time()
        S["n"] += 1
        hora = datetime.now(ET).hour
        if hora in C["horas_bloqueadas"]:
            return self.terminar(slug, S["fila"], f"hora bloqueada ({hora:02d}:00 ET)")
        restan = (V["fin"] - time.time() * 1000) / 1000
        if restan < C["seg_min_restantes"]:
            return self.terminar(slug, S["fila"], f"faltaban {restan:.0f} s (< {C['seg_min_restantes']})")
        motivo = self.puede(C)
        if motivo:
            return self.terminar(slug, S["fila"], motivo)
        nota = self.intentar(C, w, L, slug, S)
        if nota:
            S["nota"] = nota

    def calibrar(self, C, w, L, base):
        """(p_usada, texto) o (None, motivo)"""
        if C["usar_calibracion"] and C["calib_modo"] == "precio":
            pc, n, como = p_calibrada_precio(C, f"{w}m", base)
            if pc is None:
                return None, f"calibración por precio sin datos suficientes ({n} llamadas {w}m cerca de {base:.2f}, mínimo {C['calib_min_llamadas']})"
            return pc, f"calibrada por precio {pc*100:.1f}% (n={n}, {como})"
        if C["usar_calibracion"]:
            pc, n, como = p_calibrada(C, f"{w}m", L["p"])
            if pc is None:
                return None, f"calibración sin datos suficientes ({n} llamadas {w}m, mínimo {C['calib_min_llamadas']})"
            return pc, f"calibrada {pc*100:.1f}% (n={n}, {como})"
        return L["p"], "Narrador"

    def intentar(self, C, w, L, slug, S):
        """Una revisión del libro. Devuelve el motivo para no operar todavía, o None si ya envió una orden."""
        try:
            m = self.c.markets.bbo(slug).get("marketData", {})
        except Exception as e:
            return f"bbo falló: {corto(e)}"
        bid, ask = num(m.get("bestBid")), num(m.get("bestAsk"))
        if L["lado"] == "UP":
            intent, base = "ORDER_INTENT_BUY_LONG", ask
        else:
            intent, base = "ORDER_INTENT_BUY_SHORT", (None if bid is None else round(1 - bid, 4))
        if base is None:
            return "sin precio en el libro"
        if base < C["precio_min"]:
            return f"precio {base:.2f} < mínimo {C['precio_min']:.2f} (el mercado no confirma)"
        if base > C["precio_max"]:
            return f"precio {base:.2f} > máximo {C['precio_max']:.2f}"
        p_usada, cal_txt = self.calibrar(C, w, L, base)
        if p_usada is None:
            return cal_txt
        tope = math.floor((p_usada - C["ventaja_min"]) / (1 + C["comision_pct"]) * 100 + 1e-9) / 100
        precio = round(min(base + C["deslizamiento"], C["precio_max"], tope), 2)
        if precio < round(base, 2):
            v_ask = p_usada - base * (1 + C["comision_pct"])
            return f"ventaja {v_ask*100:+.1f} pts < mínimo {C['ventaja_min']*100:.1f} · prob. {cal_txt} vs precio {base:.2f}"
        ventaja = p_usada - precio * (1 + C["comision_pct"])
        qty = int(math.floor(C["usd_por_op"] / precio))
        if qty < 1:
            return "cantidad 0"
        req = {"marketSlug": slug, "intent": intent, "type": "ORDER_TYPE_LIMIT",
               "price": {"value": f"{precio:.2f}", "currency": "USD"}, "quantity": qty,
               "tif": "TIME_IN_FORCE_IMMEDIATE_OR_CANCEL", "manualOrderIndicator": "MANUAL_ORDER_INDICATOR_AUTOMATIC"}
        try:
            pv = self.c.orders.preview({"request": req}).get("order", {})
        except Exception as e:
            return f"preview rechazado: {corto(e)}"
        pv_px = num(pv.get("price"))
        if pv_px is not None and abs(pv_px - precio) > 0.011:
            return f"preview cambió el precio ({pv_px} vs {precio})"
        fila = dict(S["fila"], ts_et=datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S"), precio_lim=precio,
                    ventaja=round(ventaja, 4), cantidad=qty)
        if C["modo"] != "real":
            self.terminar(slug, fila, f"modo preview: orden armada, no enviada · prob. {cal_txt}", costo=round(qty * precio, 2))
            return None
        try:
            r = self.c.orders.create(req)
        except Exception as e:   # no se reintenta: la orden pudo haber llegado
            self.terminar(slug, fila, f"orden rechazada: {corto(e)}")
            return None
        S["ordenes"] += 1
        oid = r.get("id", "")
        ex = r.get("executions") or []
        tipos = ("EXECUTION_TYPE_FILL", "EXECUTION_TYPE_PARTIAL_FILL")
        llen = sum(float(x.get("lastShares") or 0) for x in ex if x.get("type") in tipos)
        costo = sum(float(x.get("lastShares") or 0) * (num(x.get("lastPx")) or 0) for x in ex if x.get("type") in tipos)
        com = sum(num(x.get("commissionNotionalCollected")) or 0 for x in ex)
        est = (ex[-1].get("order") or {}).get("state", "") if ex else ""
        o = self.verificar(oid) if oid else None
        if o:
            llen, costo, com, est = o["llenado"], o["costo_bruto"], o["comision"], o["estado"]
        elif oid:
            est = est or "SIN_VERIFICAR"
        texto = ("llenada" if llen else ("IOC sin llenar" if o else "enviada, sin confirmar")) + f" · prob. {cal_txt} vs {precio:.2f}"
        datos = dict(orden_id=oid, estado=est, llenado=llen, precio_prom=round(costo / llen, 4) if llen else "",
                     costo=round(costo + com, 4) if llen else "", comision=round(com, 4))
        if llen or not o or S["ordenes"] >= C["max_ordenes_ventana"]:
            self.terminar(slug, fila, texto, **datos)      # llenada, sin confirmar o sin más intentos
        else:
            self.anotar(fila, texto, **datos)               # IOC sin llenar: queda la fila y se sigue revisando
        return None

'''

CAMBIOS = [
    ("· stop sombra v4 · bot-pm v5\n", "· stop sombra v4 · bot-pm v5 · bot-pm v6\n"),
    ('''    c.setdefault("freno_desde", "")''',
     '''    c.setdefault("reintento_seg", 5)        # bot-pm v6: cada cuántos s se vuelve a mirar el libro de una ventana bloqueada
    c.setdefault("max_ordenes_ventana", 3)  # bot-pm v6: IOC sin llenar permitidas por ventana (una sola posición)
    c.setdefault("freno_desde", "")'''),
    ('''def num(a):''',
     '''def corto(e, n=160):
    """bot-pm v6: texto corto de un error (sin páginas HTML enteras)."""
    s = str(e)
    if "<html" in s.lower() or "<!doctype" in s.lower():
        return "el servidor respondió una página de error (Cloudflare)"
    return " ".join(s.split())[:n]


def num(a):'''),
    ('''        self.hechas = {(r["slug"]) for r in leer_ops()}       # una operación por ventana, aun tras reiniciar''',
     '''        self.hechas = {(r["slug"]) for r in leer_ops()}       # una operación por ventana, aun tras reiniciar
        self.seg = {}                                         # bot-pm v6: ventanas bloqueadas en seguimiento'''),
    ('''                self.entrar(C, a, w, V)
''',
     '''                self.entrar(C, a, w, V)
        self.vencidas()   # bot-pm v6
'''),
    ('''            log.warning("error: %s", e)''', '''            log.warning("error: %s", corto(e))'''),
]


def main():
    ruta = sys.argv[1]
    txt = open(ruta, encoding="utf-8").read()
    if MARCA in txt:
        sys.exit(f"ya tenía {MARCA}")
    for viejo, nuevo in CAMBIOS:
        if txt.count(viejo) != 1:
            sys.exit(f"no encontré una sola vez: {viejo[:70]!r}")
        txt = txt.replace(viejo, nuevo)
    ini, fin = txt.index("    def entrar(self, C, a, w, V):"), txt.index("    def verificar(self, oid")
    txt = txt[:ini] + NUEVO_ENTRAR.lstrip("\n").replace("    # ---------- entrada (bot-pm v6", "    # ---------- entrada (bot-pm v6", 1) + txt[fin:]
    txt = txt.replace("    # ---------- entrada ----------\n    # ---------- entrada (bot-pm v6", "    # ---------- entrada (bot-pm v6")
    shutil.copy2(ruta, f"{ruta}.bak-v6-{datetime.now():%Y%m%d-%H%M%S}")
    open(ruta, "w", encoding="utf-8").write(txt)
    print("parcheado", ruta)


if __name__ == "__main__":
    main()
