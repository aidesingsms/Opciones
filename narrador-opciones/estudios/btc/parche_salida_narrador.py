"""salida narrador v1 (aprobado por Orlando el 14-dic-2026). Solo registro: no vende ni cambia ninguna regla.
Mientras una operación llenada está abierta, el vigilante del stop en sombra también lee la probabilidad del
Narrador para el lado de la operación (p_up o 1-p_up) y anota en stop_sombra.json:
  p_min / p_min_ts             -> la p más baja vista
  cruces.p50 / p40 / p30       -> primer momento con p < 0.5 / 0.4 / 0.3 Y bid disponible: hora, bid, p y PnL si se vendía ahí
  huecos.error_narrador/sin_p  -> lecturas en que el Narrador falló, estaba viejo (>10 s) o era de otra ventana
`bot_pm.py stop` muestra el PnL de cada salida por Narrador comparado con no vender.
Requiere el parche "stop huecos v1" antes.
Uso en el servidor narrador: python3 parche_salida_narrador.py /opt/polymarket/bot/bot_pm.py  (respaldo con fecha).
El bot en marcha sigue con el código viejo hasta que se reinicie (pide la passphrase)."""
import shutil
import sys
from datetime import datetime

MARCA = "salida narrador v1"
REQUIERE = "stop huecos v1"

CAMBIOS = [
    (  # 1) niveles
        '''STOP_NIVELES = (0.20, 0.30, 0.40, 0.50)                    # se anota el primer cruce de cada nivel para comparar después
''',
        '''STOP_NIVELES = (0.20, 0.30, 0.40, 0.50)                    # se anota el primer cruce de cada nivel para comparar después
P_NIVELES = (0.50, 0.40, 0.30)                             # salida narrador v1: p del Narrador por debajo de cada nivel
'''),
    (  # 2) leer p del Narrador en cada vigilancia
        '''            ahora = datetime.now(ET).strftime("%H:%M:%S")
            try:
                m = self.c.markets.bbo(slug).get("marketData", {})
''',
        '''            ahora = datetime.now(ET).strftime("%H:%M:%S")
            p = self.p_narrador(r, st, ahora)                   # salida narrador v1
            try:
                m = self.c.markets.bbo(slug).get("marketData", {})
'''),
    (  # 3) anotar el primer cruce de cada nivel (solo si hay bid: si no, no se podría vender)
        '''                        log.info("STOP SOMBRA %s %s: habría vendido a %.2f · valor %.2f de %.2f (%.0f%%) · no se vendió",
                                 slug, r["lado"], px, valor, costo, -perdida * 100)
            cambio = True
''',
        '''                        log.info("STOP SOMBRA %s %s: habría vendido a %.2f · valor %.2f de %.2f (%.0f%%) · no se vendió",
                                 slug, r["lado"], px, valor, costo, -perdida * 100)
            for n in (P_NIVELES if p is not None else ()):    # salida narrador v1
                k = f"p{int(n*100)}"
                if k not in st["cruces"] and p < n:
                    st["cruces"][k] = {"ts": ahora, "px": px, "p": p, "pnl_salida": round(valor - costo, 4)}
                    log.info("SALIDA NARRADOR SOMBRA %s %s: p %.2f < %.1f · habría vendido a %.2f (%+.2f) · no se vendió",
                             slug, r["lado"], p, n, px, valor - costo)
            cambio = True
'''),
    (  # 4) función que lee la p del lado
        '''    @staticmethod
    def anotar_hueco(st, tipo, ahora, err=None):
''',
        '''    def p_narrador(self, r, st, ahora):
        """salida narrador v1: p del lado de la operación según el Narrador; None si falla, está viejo o es otra ventana."""
        try:
            d = estado(r.get("activo") or "BTC")
        except Exception as e:
            self.anotar_hueco(st, "error_narrador", ahora, e)
            return None
        V = (d.get("ventanas") or {}).get(r["ventana"].rstrip("m")) or {}
        pu = num(V.get("p_up"))
        if V.get("slug") != r["slug"] or pu is None or time.time() * 1000 - d.get("ts", 0) > 10000:
            self.anotar_hueco(st, "sin_p", ahora)
            return None
        p = round(pu if r["lado"] == "UP" else 1 - pu, 4)
        if st.get("p_min") is None or p < st["p_min"]:
            st["p_min"], st["p_min_ts"] = p, ahora
        return p

    @staticmethod
    def anotar_hueco(st, tipo, ahora, err=None):
'''),
    (  # 5) resumen por nivel de p
        '''    print("  (precio de salida = bid del momento; sin comisión de venta)")
''',
        '''    for n in P_NIVELES:                                       # salida narrador v1
        k = f"p{int(n*100)}"
        con = sum(v["cruces"][k]["pnl_salida"] if k in v["cruces"] else v["final"]["pnl_real"] for v in fin)
        disp = [v for v in fin if k in v["cruces"]]
        salvadas = sum(1 for v in disp if not v["final"]["gano"])
        print(f"  Narrador < {n:.1f}:  PnL {con:+.2f} ({con - real:+.2f} vs sin stop) · disparó {len(disp)} · "
              f"en perdedoras {salvadas} · cortó ganadoras {len(disp) - salvadas}")
    print("  (precio de salida = bid del momento; sin comisión de venta)")
'''),
    (  # 6) detalle por operación
        '''        for tipo, h in v.get("huecos", {}).items():   # stop huecos v1
''',
        '''        if v.get("p_min") is not None:                 # salida narrador v1
            ps = [f"<{int(k[1:]) / 100:.1f}: {c['px']} a las {c['ts']}" for k, c in sorted(v["cruces"].items()) if k.startswith("p")]
            print(f"      Narrador p mín. {v['p_min']} a las {v.get('p_min_ts')}" + (" · " + " · ".join(ps) if ps else ""))
        for tipo, h in v.get("huecos", {}).items():   # stop huecos v1
'''),
]


def main(ruta):
    with open(ruta, encoding="utf-8") as f:
        txt = f.read()
    if MARCA in txt:
        print("sin cambios: ya tiene", MARCA)
        return
    if REQUIERE not in txt:
        sys.exit(f"ABORTO: falta aplicar antes '{REQUIERE}'")
    for viejo, _ in CAMBIOS:
        if txt.count(viejo) != 1:
            sys.exit(f"ABORTO: el texto de referencia aparece {txt.count(viejo)} veces (debe ser 1):\n{viejo[:120]}")
    for viejo, nuevo in CAMBIOS:
        txt = txt.replace(viejo, nuevo)
    txt = txt.replace(f" · {REQUIERE}\n", f" · {REQUIERE} · {MARCA}\n", 1)
    if MARCA not in txt.splitlines()[1]:
        sys.exit("ABORTO: no se pudo poner la marca en la primera línea")
    compile(txt, ruta, "exec")
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    shutil.copy2(ruta, f"{ruta}.bak-salidanarr-{ts}")
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(txt)
    print(f"listo: {MARCA} aplicado · respaldo {ruta}.bak-salidanarr-{ts}")


if __name__ == "__main__":
    main(sys.argv[1])
