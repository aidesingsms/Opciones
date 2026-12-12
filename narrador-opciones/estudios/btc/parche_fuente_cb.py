#!/usr/bin/env python3
"""fuente-cb v1 — Fase B de Bitcoin Polymarket (12-dic-2026, pedida por Orlando): la probabilidad usa el precio de Coinbase.
Estudio (estudio_modelo_btc.py, 2,520 ventanas): Coinbase sigue al BRTI con que liquida Polymarket mejor que Crypto.com
(sesgo +0.22 pb y error típico 1.05 pb, contra +1.44 y 1.70); Brier 5m 0.1124 → 0.1102 y 15m 0.1358 → 0.1349 con el resto igual.
Cómo: se compara el precio de Coinbase con el promedio de Coinbase del minuto antes del inicio de la ventana (cada bolsa contra
su propio nivel, como hace el BRTI). Si Coinbase falta, está viejo (>5 s) o se separa >30 pb de Crypto.com, se usa Crypto.com
como antes. Velas, gráfico, niveles y volatilidad siguen con Crypto.com. p_viejo sigue siendo el modelo v1 con Crypto.com.
Columnas nuevas: sombra.csv "fuente"; pm_precios.csv "fuente", "px_cb", "obj_cb" (el archivo viejo se guarda como .pre-<fecha>).
Uso: python3 parche_fuente_cb.py [ruta sombra.py]   (idempotente; respalda antes de escribir; compila antes de guardar)
"""
import shutil
import sys
import time
from pathlib import Path

RUTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/polymarket/sombra.py")
MARCA = "fuente-cb v1"

CLASE = '''

# ---------------- fuente-cb v1: precio de Coinbase para la probabilidad ----------------
CB_URL = "https://api.exchange.coinbase.com/products/"
CB_FRESCO_MS = 5000        # un precio de Coinbase más viejo que esto no se usa
CB_DESVIO_MAX = 0.003      # si Coinbase y Crypto.com difieren más de 30 pb en el movimiento de la ventana, se usa Crypto.com
CB_MIN_TICKS = 30          # lecturas mínimas en el minuto antes del inicio para promediarlas (si no, la vela de 1 min)


def _get_cb(ruta, timeout=4):
    req = urllib.request.Request(CB_URL + ruta, headers={"User-Agent": "aidesing-sombra/1.0"})   # sin nombre Coinbase responde 403
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


class Coinbase:
    """Lee el precio de Coinbase cada segundo y el promedio del minuto antes de cada inicio de ventana."""
    def __init__(self, activos):
        self.activos = activos
        self.tk = {a: [] for a in activos}     # activo -> [(t_ms, precio)] de los últimos 20 min
        self.prom_vela = {}                    # (activo, t0) -> (promedio o None, cuándo se intentó)
        self.lock = threading.Lock()
        self.ult_aviso = 0.0
        threading.Thread(target=self._bucle, daemon=True).start()

    def px(self, a):
        with self.lock:
            t = self.tk.get(a) or []
            if t and time.time() * 1000 - t[-1][0] <= CB_FRESCO_MS:
                return t[-1][1]
        return None

    def prom(self, a, t0):
        with self.lock:
            v = [p for t, p in self.tk.get(a, []) if t0 - 60000 <= t < t0]
            if len(v) >= CB_MIN_TICKS:
                return sum(v) / len(v)
            return (self.prom_vela.get((a, t0)) or (None, 0))[0]

    def _vela(self, a, t0):
        """Promedio OHLC/4 de la vela de 1 min anterior a t0 (al arrancar a mitad de ventana no hay lecturas propias)."""
        ini = datetime.fromtimestamp((t0 - 60000) / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        fin = datetime.fromtimestamp(t0 / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for f in _get_cb(f"{a}-USD/candles?granularity=60&start={ini}&end={fin}"):
            if int(f[0]) * 1000 == t0 - 60000:          # [tiempo, mín, máx, apertura, cierre, volumen]
                return (float(f[1]) + float(f[2]) + float(f[3]) + float(f[4])) / 4
        return None

    def _bucle(self):
        while True:
            t_vuelta = time.time()
            for a in self.activos:
                try:
                    d = _get_cb(f"{a}-USD/ticker")
                    with self.lock:
                        ahora = time.time() * 1000
                        self.tk[a] = [x for x in self.tk[a] if ahora - x[0] <= 1200000] + [(ahora, float(d["price"]))]
                    now = int(time.time() * 1000)
                    for w in VENTANAS:
                        t0 = now // (w * 60000) * (w * 60000)
                        with self.lock:
                            n = sum(1 for t, _ in self.tk[a] if t0 - 60000 <= t < t0)
                            previo = self.prom_vela.get((a, t0))
                        if n < CB_MIN_TICKS and (previo is None or (previo[0] is None and time.time() - previo[1] > 30)):
                            val = self._vela(a, t0)
                            with self.lock:
                                self.prom_vela[(a, t0)] = (val, time.time())
                                if len(self.prom_vela) > 200:
                                    self.prom_vela = dict(list(self.prom_vela.items())[-50:])
                except Exception as e:  # noqa: BLE001 — si Coinbase falla, la sombra sigue con Crypto.com
                    if time.time() - self.ult_aviso > 300:
                        self.ult_aviso = time.time()
                        log.warning("Coinbase %s: %s (uso Crypto.com mientras tanto)", a, e)
            time.sleep(max(0.2, 1 - (time.time() - t_vuelta)))


def migrar_pm_precios():
    """fuente-cb v1: si pm_precios.csv tiene columnas viejas, se guarda aparte y se empieza uno nuevo."""
    if not os.path.exists(PM_PRECIOS):
        return
    with open(PM_PRECIOS) as f:
        cab = next(csv.reader(f), [])
    if "fuente" not in cab:
        copia = PM_PRECIOS + ".pre-" + datetime.now(ET).strftime("%Y%m%d-%H%M%S")
        os.replace(PM_PRECIOS, copia)
        log.info("pm_precios.csv con columnas nuevas (copia del anterior en %s)", os.path.basename(copia))


class Motor:
'''

METODO = '''    def precio_modelo(self, activo, C, px):
        """fuente-cb v1: (precio, objetivo, fuente) para la probabilidad. Coinbase contra su propio promedio del minuto antes
        del inicio; si falta, está viejo o se separa de Crypto.com, Crypto.com como antes."""
        cb = getattr(self, "cb", None)
        if cb:
            pc, oc = cb.px(activo), cb.prom(activo, C.inicio)
            if pc and oc and C.objetivo:
                if abs(math.log(pc / oc) - math.log(px / C.objetivo)) <= CB_DESVIO_MAX:
                    return pc, oc, "coinbase"
                if getattr(C, "_aviso_cb", False) is False:
                    C._aviso_cb = True
                    log.warning("Coinbase se separa de Crypto.com en %s %sm (%.5f vs %.5f): uso Crypto.com", activo, C.w, pc / oc, px / C.objetivo)
        return px, C.objetivo, "crypto.com"

    def ventanas_de(self, activo, now):
'''

CAMBIOS = [
    ("\"p_viejo\", \"objetivo_oficial\"]", "\"p_viejo\", \"objetivo_oficial\", \"fuente\"]   # fuente-cb v1"),
    ("\n\nclass Motor:\n", CLASE),
    ("        self.cargar_pendientes()   # pendientes v1\n",
     "        self.cargar_pendientes()   # pendientes v1\n        migrar_pm_precios()        # fuente-cb v1\n        self.cb = None             # fuente-cb v1: main() le pone Coinbase\n"),
    # bloqueo: probabilidad con la fuente del modelo (p_viejo queda con Crypto.com, como el modelo v1)
    ("            p = prob_up(px, C.objetivo, cerradas, st + ms - now)\n            lado, pl",
     "            px_m, obj_m, fuente = self.precio_modelo(activo, C, px)   # fuente-cb v1\n"
     "            p = prob_up(px_m, obj_m, cerradas, st + ms - now)\n            lado, pl"),
    ("                          \"p_viejo\": round(pv if lado == \"UP\" else 1 - pv, 4)}   # modelo v2\n",
     "                          \"p_viejo\": round(pv if lado == \"UP\" else 1 - pv, 4), \"fuente\": fuente}   # modelo v2 · fuente-cb v1\n"),
    ("[\"compresion15\", \"p_viejo\"]}", "[\"compresion15\", \"p_viejo\", \"fuente\"]}"),
    # página
    ("            p = prob_up(U[\"px\"], C.objetivo, cer, C.inicio + ms - now) if len(cer) >= 6 else None\n",
     "            px_m, obj_m, _ = self.precio_modelo(activo, C, U[\"px\"])   # fuente-cb v1\n"
     "            p = prob_up(px_m, obj_m, cer, C.inicio + ms - now) if len(cer) >= 6 else None\n"),
    ("    def ventanas_de(self, activo, now):\n", METODO),
    # registro de precios de Polymarket
    ("            p, pv = prob_up(U[\"px\"], C.objetivo, U[\"cerradas\"], rest), prob_up_v0(U[\"px\"], C.objetivo, U[\"cerradas\"], rest)\n",
     "            px_m, obj_m, fuente = self.precio_modelo(C.activo, C, U[\"px\"])   # fuente-cb v1\n"
     "            p, pv = prob_up(px_m, obj_m, U[\"cerradas\"], rest), prob_up_v0(U[\"px\"], C.objetivo, U[\"cerradas\"], rest)\n"),
    ("\"p_up\", \"p_up_viejo\", \"lock\"])\n", "\"p_up\", \"p_up_viejo\", \"lock\", \"fuente\", \"px_cb\", \"obj_cb\"])\n"),
    ("round(p, 4), round(pv, 4), (C.lock or {}).get(\"lado\", \"\")])\n",
     "round(p, 4), round(pv, 4), (C.lock or {}).get(\"lado\", \"\"),\n"
     "                            fuente, round(px_m, 4) if fuente == \"coinbase\" else \"\", round(obj_m, 4) if fuente == \"coinbase\" else \"\"])\n"),
    # arranque
    ("    vivo = Vivo(ACTIVOS)\n", "    vivo = Vivo(ACTIVOS)\n    m.cb = Coinbase(ACTIVOS)   # fuente-cb v1\n"),
]


def main():
    t = RUTA.read_text(encoding="utf-8")
    if MARCA in t:
        print("sin cambios: fuente-cb v1 ya está aplicado")
        return 0
    for ref, nuevo in CAMBIOS:
        if t.count(ref) != 1:
            print(f"ABORTO: la referencia aparece {t.count(ref)} veces: {ref[:90]!r}")
            return 1
        t = t.replace(ref, nuevo)
    compile(t, str(RUTA), "exec")
    resp = RUTA.with_name(RUTA.name + ".bak-fuentecb-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(RUTA, resp)
    RUTA.write_text(t, encoding="utf-8")
    print("fuente-cb v1 aplicado · respaldo:", resp.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
