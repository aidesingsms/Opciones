"""Entradas y salidas del ejecutor: Vigía (solo lectura), servicio `datos` (cotizaciones) y Telegram (solo sendMessage).
No hay ningún cliente de broker: este módulo no puede enviar órdenes."""
import json
import logging
import os
import sqlite3
import urllib.request
from contextlib import closing
from datetime import timedelta

import reglas as R

log = logging.getLogger("ejecutor")
LOTE_SNAPSHOT = 20  # máximo que acepta Webull por llamada


class Vigia:
    """Lee bot.db de Vigía en solo lectura."""

    def __init__(self, ruta):
        self.ruta = ruta

    def _con(self):
        con = sqlite3.connect(f"file:{self.ruta}?mode=ro", uri=True, timeout=5)
        con.row_factory = sqlite3.Row
        return con

    def senales_desde(self, ts_minimo):
        """Señales que Vigía envió a Telegram desde ts_minimo (ISO), con su plan del corredor si ya existe."""
        sql = ("select d.id decision_id, d.ts, d.gatillo_id, d.ticker, d.direccion, d.conviccion_final, "
               "c.entrada, c.stop, c.riesgo from decisiones d left join corredor c on c.gatillo_id = d.gatillo_id "
               "where d.tipo='SENAL' and d.enviado=1 and d.aprobada=1 and d.ts >= ? order by d.id")
        with closing(self._con()) as con:
            return [dict(r) for r in con.execute(sql, (ts_minimo,))]

    def corredor(self, gatillo_id):
        with closing(self._con()) as con:
            r = con.execute("select estado, stop, trail, motivo from corredor where gatillo_id=?", (gatillo_id,)).fetchone()
        return dict(r) if r else None


class ErrorDatos(Exception):
    pass


class Datos:
    """Cliente del servicio `datos` (Webull, solo cotizaciones)."""

    def __init__(self, url, timeout=20):
        self.url, self.timeout = url, timeout

    def tool(self, nombre, args):
        cuerpo = json.dumps({"tool": nombre, "args": args}).encode()
        req = urllib.request.Request(self.url, cuerpo, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            resp = json.loads(r.read())
        if not resp.get("ok"):
            raise ErrorDatos(f"{nombre}: {resp.get('code')} {str(resp.get('message'))[:200]}")
        return resp.get("data") or []

    def precios(self, tickers):
        """{ticker: último precio} del subyacente."""
        if not tickers:
            return {}
        data = self.tool("get_stock_snapshot", {"symbols": sorted(tickers), "category": "US_STOCK"})
        return {d["symbol"]: float(d["price"]) for d in data if d.get("price")}

    def snapshots(self, simbolos):
        out = []
        for i in range(0, len(simbolos), LOTE_SNAPSHOT):
            out += self.tool("get_option_snapshot", {"symbols": simbolos[i:i + LOTE_SNAPSHOT], "category": "US_OPTION"})
        return out

    def cotizacion(self, simbolo):
        """(bid, ask) de un contrato o None."""
        data = self.snapshots([simbolo])
        if not data:
            return None
        try:
            bid, ask = float(data[0]["bid"]), float(data[0]["ask"])
        except (KeyError, TypeError, ValueError):
            return None
        return (bid, ask) if 0 < bid <= ask else None

    def contratos(self, raiz, tipo, vence, precio, rango_pct):
        lo, hi = precio * (1 - rango_pct / 100), precio * (1 + rango_pct / 100)
        args = {"root_symbol": raiz, "category": "US_OPTION", "option_type": tipo,
                "start_date": vence.isoformat(), "end_date": vence.isoformat(),
                "strike_price_gte": f"{lo:.2f}", "strike_price_lte": f"{hi:.2f}", "page_size": 100}
        return [c for c in self.tool("get_option_contracts", args) if c.get("expiration_date") == vence.isoformat()]

    def cadena_itm(self, raiz, tipo, desde, precio, cfg):
        """Busca el primer vencimiento con contratos desde `desde` (hasta dias_max) y devuelve (vence, snapshots ITM)."""
        for extra in range(int(cfg["dias_max_vencimiento"]) + 1):
            vence = desde + timedelta(days=extra)
            if vence.weekday() >= 5:
                continue
            cs = self.contratos(raiz, tipo, vence, precio, cfg["rango_strikes_pct"])
            if not cs:
                continue
            strikes = R.strikes_itm(cs, precio, tipo)[:LOTE_SNAPSHOT]
            simbolos = [R.simbolo_occ(raiz, vence, tipo, s) for s in strikes]
            validos = {c["symbol"] for c in cs}
            return vence, self.snapshots([s for s in simbolos if s in validos])
        return None, []


class Telegram:
    """Solo sendMessage. Vigía es el único que lee getUpdates."""

    def __init__(self, activo=True):
        self.tok = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.chat = os.environ.get("TELEGRAM_CHAT_ID", "")
        self.activo = activo and bool(self.tok and self.chat)

    def enviar(self, texto):
        if not self.activo:
            log.info("Telegram apagado: %s", texto.replace("\n", " | ")[:300])
            return False
        cuerpo = json.dumps({"chat_id": self.chat, "text": texto, "parse_mode": "HTML",
                             "disable_web_page_preview": True}).encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{self.tok}/sendMessage", cuerpo,
                                     {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                r.read()
            return True
        except Exception as e:  # noqa: BLE001 — un aviso fallido no debe tumbar el ejecutor
            log.warning("Telegram falló: %s", type(e).__name__)
            return False
