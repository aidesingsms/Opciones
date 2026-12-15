"""Baja velas de 1 min (sesión regular) de Tradier para los tickers del radar. Solo lectura; el token no se imprime."""
import json, sys, time, urllib.request, urllib.parse
from datetime import date, timedelta
TOK = open("/opt/herramientas/navegador/tradier-real").read().strip()
TKS = ["SPY","QQQ","IWM","TSLA","NVDA","SPCX","AAPL","AMZN","GOOGL","MSFT","META","AMD","MRVL","MSTR","PLTR","MU"]
ini = (date.today() - timedelta(days=int(sys.argv[1]) if len(sys.argv) > 1 else 28)).isoformat()
out = {}
for tk in TKS:
    q = urllib.parse.urlencode({"symbol": tk, "interval": "1min", "start": ini + " 09:30", "end": date.today().isoformat() + " 16:00", "session_filter": "open"})
    req = urllib.request.Request("https://api.tradier.com/v1/markets/timesales?" + q, headers={"Authorization": "Bearer " + TOK, "Accept": "application/json"})
    try:
        d = json.load(urllib.request.urlopen(req, timeout=60))
        s = ((d.get("series") or {}).get("data")) or []
        out[tk] = [(int(x["timestamp"]), x["open"], x["high"], x["low"], x["close"], x["volume"]) for x in (s if isinstance(s, list) else [s])]
        print(tk, len(out[tk]), file=sys.stderr)
    except Exception as e:
        print(tk, "error", type(e).__name__, getattr(e, "code", ""), file=sys.stderr)
    time.sleep(0.6)
json.dump(out, open("/root/analisis_radar/velas_1m.json", "w"))
