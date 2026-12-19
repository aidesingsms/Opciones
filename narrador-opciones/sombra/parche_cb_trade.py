"""fuente-cb v2 (19-dic): Coinbase solo cuenta si su ÚLTIMA OPERACIÓN es reciente (campo time del ticker).
Caso: 19-dic Coinbase sin operaciones desde 11:04 ET; el ticker devolvía el mismo price y el Narrador publicaba p=0.5."""
import shutil, sys, time
R = "/opt/polymarket/sombra.py"
s = open(R).read()
if "fuente-cb v2" in s:
    sys.exit("ya aplicado")
a1 = 'CB_MIN_TICKS = 30 '
assert s.count(a1) == 1
s = s.replace(a1, '''CB_TRADE_MAX_S = 30        # fuente-cb v2: si la última operación de Coinbase tiene más de esto, el ticker no se usa
CB_MIN_TICKS = 30 ''')
a2 = 'class Coinbase:\n'
assert s.count(a2) == 1
s = s.replace(a2, '''def ticker_fresco(d, ahora_s):
    """fuente-cb v2: True si la última operación del ticker (campo time) tiene <= CB_TRADE_MAX_S. Sin hora legible: True."""
    try:
        t = datetime.strptime(str(d["time"])[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except (KeyError, ValueError):
        return True
    return ahora_s - t <= CB_TRADE_MAX_S


''' + a2)
a3 = '''                    d = _get_cb(f"{a}-USD/ticker")
                    with self.lock:'''
assert s.count(a3) == 1
s = s.replace(a3, '''                    d = _get_cb(f"{a}-USD/ticker")
                    if not ticker_fresco(d, time.time()):   # fuente-cb v2: Coinbase sin operaciones recientes
                        if time.time() - self.ult_aviso > 300:
                            self.ult_aviso = time.time()
                            log.warning("Coinbase %s: última operación vieja (%s), uso Crypto.com", a, d.get("time"))
                        continue
                    with self.lock:''')
copia = R + ".bak-cbtrade-" + time.strftime("%Y%m%d-%H%M%S")
shutil.copy2(R, copia)
open(R, "w").write(s)
print("aplicado; respaldo", copia)
