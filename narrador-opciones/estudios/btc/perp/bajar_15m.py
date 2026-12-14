"""Fase 1 contexto: baja velas de 1 min de BTC-USD de Coinbase (solo lectura) a un CSV.
Uso: python3 bajar_velas.py DIAS SALIDA.csv"""
import csv, json, sys, time, urllib.request
from datetime import datetime, timezone

URL = "https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=900&start={}&end={}"
LOTE = 300 * 900         # 300 velas por consulta
PAUSA = 0.4              # s entre consultas (límite público de Coinbase)


def iso(s):
    return datetime.fromtimestamp(s, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def lote(ini):
    req = urllib.request.Request(URL.format(iso(ini), iso(ini + LOTE - 900)), headers={"User-Agent": "Mozilla/5.0"})
    for intento in range(5):
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.load(r)
        except Exception as e:  # reintento con espera; si falla 5 veces se corta con error
            print("reintento", iso(ini), e, file=sys.stderr)
            time.sleep(2 * (intento + 1))
    raise RuntimeError(f"Coinbase no respondió para {iso(ini)}")


def main():
    dias, salida = int(sys.argv[1]), sys.argv[2]
    fin = int(sys.argv[3]) if len(sys.argv) > 3 else int(time.time()) // 900 * 900
    ini = fin - dias * 86400
    velas = {}
    t = ini
    while t < fin:
        for x in lote(t):   # [time, low, high, open, close, volume]
            velas[int(x[0])] = (x[3], x[2], x[1], x[4], x[5])
        t += LOTE
        time.sleep(PAUSA)
    with open(salida, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "o", "h", "l", "c", "v"])
        for k in sorted(velas):
            w.writerow([k, *velas[k]])
    print("velas", len(velas), "de", (fin - ini) // 900, "velas de 15 min")


if __name__ == "__main__":
    main()
