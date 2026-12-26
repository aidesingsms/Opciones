"""coinbase v1 (26-dic, Orlando) — precio de BTC para la p de Kalshi.

Kalshi liquida con el BRTI. Coinbase casi no se desvía de él; Crypto.com marca ~10 USD de más (medido 12–26 dic),
lo que inflaba la p de UP y retrasaba su stop. Mismas protecciones que fuente-cb del Narrador (sombra.py).
"""
import json
import logging
import math
import threading
import time
import urllib.request
from datetime import datetime, timezone

URL = "https://api.exchange.coinbase.com/products/BTC-USD/ticker"
FRESCO_S = 5          # una lectura más vieja que esto no se usa
TRADE_MAX_S = 30      # si la última operación de Coinbase es más vieja, el ticker está congelado
DESVIO_MAX = 0.003    # si se separa más de 30 pb de Crypto.com, no se usa
AVISO_CADA_S = 300
log = logging.getLogger("kalshi")


def leer_ticker() -> dict:
    req = urllib.request.Request(URL, headers={"User-Agent": "aidesing-kalshi/1.0"})   # sin nombre Coinbase responde 403
    with urllib.request.urlopen(req, timeout=4) as r:
        return json.load(r)


def ticker_fresco(d: dict, ahora_s: float) -> bool:
    """True si la última operación (campo time) es reciente. Sin hora legible: False, se usa el respaldo."""
    try:
        t = datetime.strptime(str(d["time"])[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except (KeyError, ValueError):
        return False
    return ahora_s - t <= TRADE_MAX_S


def elegir_precio(px_cdc: float, px_cb, objetivo: float, V15: dict, fin_ms: float) -> tuple:
    """(precio, fuente) para comparar con el objetivo de Kalshi.

    1) Coinbase. 2) Crypto.com corregido por su propio desvío: su promedio al inicio de la ventana contra el objetivo oficial.
    3) Crypto.com tal cual, si el Narrador no tiene esta misma ventana."""
    px, fuente = px_cdc, "crypto.com"
    if V15.get("objetivo") and V15.get("fin") and abs(V15["fin"] - fin_ms) < 1000:
        px, fuente = px_cdc * objetivo / V15["objetivo"], "crypto.com ajustado"
    if px_cb and abs(math.log(px_cb / px)) <= DESVIO_MAX:
        return px_cb, "coinbase"
    return px, fuente


class Coinbase:
    """Lee el precio cada segundo en un hilo aparte: si Coinbase tarda, el stop no se frena."""

    def __init__(self, leer=leer_ticker):
        self.leer, self.ult, self.ult_aviso = leer, None, 0.0   # ult = (hora de la lectura, precio)

    def iniciar(self) -> "Coinbase":
        threading.Thread(target=self._bucle, daemon=True).start()
        return self

    def px(self):
        u = self.ult
        return u[1] if u and time.time() - u[0] <= FRESCO_S else None

    def actualizar(self) -> None:
        try:
            t = time.time()
            d = self.leer()
            if not ticker_fresco(d, time.time()):
                return self._avisar(f"última operación vieja ({d.get('time')})")
            precio = float(d["price"])
            if precio > 0:
                self.ult = (t, precio)
        except Exception as e:  # noqa: BLE001 — si Coinbase falla, el bot sigue con Crypto.com ajustado
            self._avisar(str(e)[:120])

    def _avisar(self, texto: str) -> None:
        if time.time() - self.ult_aviso > AVISO_CADA_S:
            self.ult_aviso = time.time()
            log.warning("Coinbase: %s (uso Crypto.com ajustado mientras tanto)", texto)

    def _bucle(self) -> None:
        while True:
            t = time.time()
            self.actualizar()
            time.sleep(max(0.2, 1 - (time.time() - t)))
