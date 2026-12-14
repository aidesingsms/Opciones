"""stop huecos v1 (aprobado por Orlando el 14-dic-2026). Solo registro: no vende ni cambia ninguna regla.
El vigilante del stop en sombra se saltaba en silencio las lecturas sin bid o con error de la API. Ahora anota en
stop_sombra.json, por operación:
  huecos.sin_bid    = {n, desde, hasta}  -> el libro no tenía a quién vender (un stop real no habría llenado)
  huecos.error_api  = {n, desde, hasta, msg} -> la consulta falló (no se sabe si había bid)
  ult_px / ult_ts   = última lectura válida
y `bot_pm.py stop` lo muestra en cada operación.
Uso en el servidor narrador: python3 parche_stop_huecos.py /opt/polymarket/bot/bot_pm.py  (respaldo con fecha).
El bot en marcha sigue con el código viejo hasta que se reinicie (pide la passphrase)."""
import shutil
import sys
from datetime import datetime

MARCA = "stop huecos v1"

CAMBIOS = [
    (  # 1) leer la hora antes de consultar y anotar los huecos
        '''            try:
                m = self.c.markets.bbo(slug).get("marketData", {})
            except Exception:
                continue
            bid, ask = num(m.get("bestBid")), num(m.get("bestAsk"))
            px = bid if r["lado"] == "UP" else (None if ask is None else round(1 - ask, 4))   # lo que pagarían al vender ya
            if px is None:
                continue
            ahora = datetime.now(ET).strftime("%H:%M:%S")
''',
        '''            ahora = datetime.now(ET).strftime("%H:%M:%S")
            try:
                m = self.c.markets.bbo(slug).get("marketData", {})
            except Exception as e:
                self.anotar_hueco(st, "error_api", ahora, e)   # stop huecos v1
                cambio = True
                continue
            bid, ask = num(m.get("bestBid")), num(m.get("bestAsk"))
            px = bid if r["lado"] == "UP" else (None if ask is None else round(1 - ask, 4))   # lo que pagarían al vender ya
            if px is None:
                self.anotar_hueco(st, "sin_bid", ahora)        # nadie compra: un stop real no habría llenado
                cambio = True
                continue
            st["ult_px"], st["ult_ts"] = px, ahora
'''),
    (  # 2) función que anota el hueco
        '''    def cerrar_stop(self, slug, pnl, gano):
''',
        '''    @staticmethod
    def anotar_hueco(st, tipo, ahora, err=None):
        """stop huecos v1: cuenta las lecturas sin bid o con error de la API (antes se saltaban en silencio)."""
        h = st.setdefault("huecos", {}).setdefault(tipo, {"n": 0, "desde": ahora})
        h["n"] += 1
        h["hasta"] = ahora
        if err is not None:
            h["msg"] = str(err).split("\\n")[0][:80]

    def cerrar_stop(self, slug, pnl, gano):
'''),
    (  # 3) mostrarlo en el resumen
        '''              f"30%: {('a ' + str(c30['px']) + ' ' + c30['ts']) if c30 else 'no'} · real {v['final']['pnl_real']:+.2f}")
''',
        '''              f"30%: {('a ' + str(c30['px']) + ' ' + c30['ts']) if c30 else 'no'} · real {v['final']['pnl_real']:+.2f}")
        for tipo, h in v.get("huecos", {}).items():   # stop huecos v1
            print(f"      {tipo}: {h['n']} lecturas de {h['desde']} a {h['hasta']}"
                  f" · última válida {v.get('ult_px')} a las {v.get('ult_ts')}" + (f" · {h['msg']}" if h.get("msg") else ""))
'''),
]


def main(ruta):
    with open(ruta, encoding="utf-8") as f:
        txt = f.read()
    if MARCA in txt:
        print("sin cambios: ya tiene", MARCA)
        return
    for viejo, _ in CAMBIOS:
        if txt.count(viejo) != 1:
            sys.exit(f"ABORTO: el texto de referencia aparece {txt.count(viejo)} veces (debe ser 1):\n{viejo[:120]}")
    for viejo, nuevo in CAMBIOS:
        txt = txt.replace(viejo, nuevo)
    txt = txt.replace(" · bot-pm v6\n", f" · bot-pm v6 · {MARCA}\n", 1)
    if MARCA not in txt:
        sys.exit("ABORTO: no se pudo poner la marca en la primera línea")
    compile(txt, ruta, "exec")
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    shutil.copy2(ruta, f"{ruta}.bak-huecos-{ts}")
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(txt)
    print(f"listo: {MARCA} aplicado · respaldo {ruta}.bak-huecos-{ts}")


if __name__ == "__main__":
    main(sys.argv[1])
