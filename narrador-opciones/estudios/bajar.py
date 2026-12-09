import json, time, urllib.request, urllib.parse, datetime as D
TOK = open("/opt/herramientas/navegador/tradier-real").read().strip()
TKS = ["SPY","QQQ","IWM","TSLA","NVDA","AAPL","AMZN","GOOGL","MSFT","META","AMD","MRVL","MSTR","PLTR","MU"]
ini = (D.date.today() - D.timedelta(days=27)).isoformat()
for tk in TKS:
    q = urllib.parse.urlencode({"symbol": tk, "interval": "1min", "start": ini + " 09:30", "end": D.date.today().isoformat() + " 16:00", "session_filter": "open"})
    r = urllib.request.Request("https://api.tradier.com/v1/markets/timesales?" + q, headers={"Authorization": "Bearer " + TOK, "Accept": "application/json"})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=60).read())
        rows = (d.get("series") or {}).get("data") or []
        rows = rows if isinstance(rows, list) else [rows]
        json.dump([[x["timestamp"], x["open"], x["high"], x["low"], x["close"], x["volume"]] for x in rows], open(tk + ".json", "w"))
        dias = sorted({D.datetime.fromtimestamp(x["timestamp"]).date() for x in rows})
        print(tk, len(rows), "velas", len(dias), "días", dias[0] if dias else "", dias[-1] if dias else "")
    except Exception as e:
        print(tk, "error", getattr(e, "read", lambda: b"")()[:150])
    time.sleep(0.6)
