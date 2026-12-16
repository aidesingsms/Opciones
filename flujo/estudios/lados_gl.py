#!/usr/bin/env python3
"""flujo — estudio: ¿qué significan los lados G y L de get_stock_tick de Webull? (solo lectura, en horario de mercado)
Durante N minutos compara el precio de cada operación con el bid/ask del momento (get_stock_quotes, depth 1).
Uso: docker run --rm --network opciones_default -v /opt/opciones/flujo:/f:ro python:3.12-slim python /f/estudios/lados_gl.py [SPY] [10]
"""
import json
import sys
import time
import urllib.request
from collections import Counter, defaultdict

DATOS = "http://datos:8000/tool"
TK = (sys.argv[1] if len(sys.argv) > 1 else "SPY").upper()
MINUTOS = float(sys.argv[2]) if len(sys.argv) > 2 else 10
CAT = "US_ETF" if TK in {"SPY", "QQQ", "IWM", "DIA"} else "US_STOCK"


def tool(nombre, args):
    req = urllib.request.Request(DATOS, data=json.dumps({"tool": nombre, "args": args}).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        d = json.loads(r.read())
    if not d.get("ok"):
        raise RuntimeError(d.get("message"))
    return d["data"]


def main():
    vistos, cuenta = set(), defaultdict(Counter)
    fin = time.time() + MINUTOS * 60
    while time.time() < fin:
        q = tool("get_stock_quotes", {"symbol": TK, "category": CAT, "depth": 1})
        bid, ask = float(q["bids"][0]["price"]), float(q["asks"][0]["price"])
        for x in tool("get_stock_tick", {"symbol": TK, "category": CAT, "count": "200", "trading_sessions": "RTH"}).get("result", []):
            k = (x["time"], x["price"], x["volume"], x["side"])
            if k in vistos or int(x["time"]) < (time.time() - 5) * 1000:
                continue
            vistos.add(k)
            p = float(x["price"])
            donde = "ask o más" if p >= ask else "bid o menos" if p <= bid else "en medio"
            cuenta[x["side"]][donde] += 1
        time.sleep(2)
    print(f"{TK} · {MINUTOS:g} min · operaciones de los últimos 5 s contra el bid/ask del momento")
    for lado, c in sorted(cuenta.items()):
        n = sum(c.values())
        print(f"  {lado}: {n:5d}  " + "  ".join(f"{k} {100 * v / n:4.0f} %" for k, v in sorted(c.items())))


if __name__ == "__main__":
    main()
