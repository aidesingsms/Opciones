"""Baja velas de 1 min (sesión regular) antiguas de Webull por el servicio `datos`, en bloques, a /datos_salida. Solo lectura.
Se corre dentro de la red de Docker:  docker exec -i radar python - < bajar_webull.py  (escribe gz en base64 por stdout)
Variables: DESDE, HASTA (AAAA-MM-DD). Con mercado cerrado, para no estorbar al motor."""
import base64
import gzip
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

TKS = ["SPY", "QQQ", "IWM", "TSLA", "NVDA", "SPCX", "AAPL", "AMZN", "GOOGL", "MSFT", "META", "AMD", "MRVL", "MSTR", "PLTR", "MU"]
DIAS_BLOQUE, PAUSA, INTENTOS = 5, 1.0, 4


def pedir(tks, ini, fin):
    args = {"symbols": tks, "category": "US_STOCK", "timespan": "M1", "count": 1650, "start_time": ini, "end_time": fin}
    req = urllib.request.Request("http://datos:8000/tool", data=json.dumps({"tool": "get_stock_bars", "args": args}).encode(),
                                 headers={"Content-Type": "application/json"})
    for k in range(INTENTOS):
        try:
            d = json.loads(urllib.request.urlopen(req, timeout=90).read())
            if d.get("ok"):
                return d["data"].get("result") if isinstance(d["data"], dict) else d["data"]
            print("error", d.get("code"), str(d.get("message"))[:120], file=sys.stderr)
        except OSError as e:
            print("error", type(e).__name__, file=sys.stderr)
        time.sleep(3 * (k + 1))
    return None


def main():
    t = datetime.fromisoformat(os.environ["DESDE"]).replace(tzinfo=timezone.utc)
    hasta = datetime.fromisoformat(os.environ["HASTA"]).replace(tzinfo=timezone.utc)
    out, fallos = {tk: {} for tk in TKS}, []
    while t < hasta:
        # de 0:00 UTC a 0:00 UTC: 5 días de calendario tienen como mucho 5 sesiones; se piden 4 + 1 para no pasar de 1650 velas
        for a, b in ((t, t + timedelta(days=4)), (t + timedelta(days=4), t + timedelta(days=DIAS_BLOQUE))):
            r = pedir(TKS, int(a.timestamp() * 1000), int(b.timestamp() * 1000) - 1)
            if r is None:
                fallos.append(a.strftime("%Y-%m-%d"))
            for x in r or []:
                for v in x.get("result") or []:
                    if v.get("trading_session", "RTH") == "RTH":
                        q = int(datetime.fromisoformat(v["time"].replace("+0000", "+00:00")).timestamp())
                        out[x["symbol"]][q] = [q, *(float(v[k]) for k in ("open", "high", "low", "close", "volume"))]
            time.sleep(PAUSA)
        t += timedelta(days=DIAS_BLOQUE)
    print({k: len(v) for k, v in out.items()}, "fallos:", fallos, file=sys.stderr)
    dat = json.dumps({k: [v[q] for q in sorted(v)] for k, v in out.items()}).encode()
    sys.stdout.write(base64.b64encode(gzip.compress(dat)).decode())


if __name__ == "__main__":
    main()
