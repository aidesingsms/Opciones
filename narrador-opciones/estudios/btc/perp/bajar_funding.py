"""Baja el funding horario de Deribit (público, solo lectura). Uso: python3 bajar_funding.py BTC-PERPETUAL salida.csv"""
import csv, json, sys, time, urllib.request
URL = "https://www.deribit.com/api/v2/public/get_funding_rate_history?instrument_name={}&start_timestamp={}&end_timestamp={}"
inst, salida = sys.argv[1], sys.argv[2]
fin = int(time.time() * 1000); t = 1577836800000; paso = 30 * 86400000; filas = {}
while t < fin:
    for intento in range(5):
        try:
            req = urllib.request.Request(URL.format(inst, t, min(t + paso, fin)), headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                for x in json.load(r)["result"]:
                    filas[x["timestamp"]] = (x["interest_1h"], x["interest_8h"], x["index_price"])
            break
        except Exception as e:
            print("reintento", t, e, file=sys.stderr); time.sleep(3 * (intento + 1))
    else:
        raise RuntimeError(f"Deribit no respondió en {t}")
    t += paso; time.sleep(0.3)
with open(salida, "w", newline="") as f:
    w = csv.writer(f); w.writerow(["ts", "f1h", "f8h", "px"])
    for k in sorted(filas): w.writerow([k // 1000, *filas[k]])
print(inst, len(filas), "horas")
