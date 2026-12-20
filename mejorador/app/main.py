"""Mejorador v1 — servicio: anota a diario (16:30 ET lun–vie) y mejora el sábado (11:00 ET).
Solo propone por Telegram (sendMessage); nunca toca Noticias ni envía órdenes.
Uso manual: python app/main.py anotar | mejorar"""
import difflib
import json
import logging
import os
import sqlite3
import sys
import time
import tomllib
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from acierto import ET
from anotador import anotar_dia, crear_tablas
from ia import IA
from mejorar import instrucciones_actuales, semanal

log = logging.getLogger("mejorador")
CONFIG = os.environ.get("MEJ_CONFIG", "/app/config.toml")
MEJ_DB = os.environ.get("MEJ_DB", "/app/datos/mejorador.db")
NOTICIAS_DB = os.environ.get("NOTICIAS_DB", "/fuentes/noticias/noticias.db")
NOTICIAS_PY = os.environ.get("NOTICIAS_PY", "/fuentes/noticias_app/noticias.py")
DATOS_URL = os.environ.get("DATOS_URL", "http://datos:8000/tool")
PROPUESTA_TXT = os.path.join(os.path.dirname(MEJ_DB), "propuesta.txt")
DIAS_SEMANA = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6}
DIAS_REVISAR = 7
VELAS_M5 = 400          # ≈ 5 sesiones regulares
MAX_DIFF = 3000         # Telegram corta en 4096
PAUSA_S = 60


def _hm(s):
    h, m = s.split(":")
    return int(h), int(m)


def toca(ahora_et, cfg, hecho: dict) -> list:
    out = []
    if ahora_et.weekday() < 5 and (ahora_et.hour, ahora_et.minute) >= _hm(cfg["hora_anotar"]) \
            and hecho.get("anotar") != ahora_et.date().isoformat():
        out.append("anotar")
    semana = "%d-W%02d" % ahora_et.isocalendar()[:2]
    if ahora_et.weekday() == DIAS_SEMANA[cfg["dia_mejorar"]] \
            and (ahora_et.hour, ahora_et.minute) >= _hm(cfg["hora_mejorar"]) and hecho.get("mejorar") != semana:
        out.append("mejorar")
    return out


def informe_texto(inf: dict, cfg) -> str:
    lineas = ["🧪 Mejorador · juez de Noticias (semana)"]
    if inf.get("error"):
        lineas.append(f"Sin propuesta: {inf['error']} (validación n={inf.get('n_val', 0)}, mínimo {cfg['min_validacion']}).")
        lineas.append(f"Acierto actual {inf.get('actual', 0):.0%}.")
        return "\n".join(lineas)
    lineas.append(f"Acierto en validación: actual {inf['actual']:.0%} → propuesto {inf['propuesta']:.0%} (n={inf['n_val']}).")
    if inf["recomendar"]:
        lineas.append("Recomiendo el cambio. Responde a Claude para aprobar; nada cambia sin tu ✔.")
        lineas += [f"• {x}" for x in inf.get("lecciones", [])[:5]]
        lineas.append("Cambio:\n" + (inf.get("diff") or "")[:MAX_DIFF])
    else:
        lineas.append("No mejora lo suficiente (+2 puntos). Las instrucciones actuales se quedan.")
    return "\n".join(lineas)


def leer_velas(tks):
    args = {"symbols": ",".join(tks), "category": "US_STOCK", "timespan": "M5", "count": VELAS_M5}
    req = urllib.request.Request(DATOS_URL, data=json.dumps({"tool": "get_stock_bars", "args": args}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.loads(r.read())
    if not d.get("ok"):
        raise RuntimeError(f"datos: {d.get('code')} {d.get('message')}")
    res = (d.get("data") or {}).get("result") if isinstance(d.get("data"), dict) else d.get("data")
    out = {}
    for x in res or []:
        filas = [(int(datetime.fromisoformat(b["time"].replace("+0000", "+00:00")).timestamp()),
                  float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"]), float(b["volume"]))
                 for b in x.get("result") or [] if b.get("trading_session", "RTH") == "RTH"]
        out[x.get("symbol")] = sorted(filas)
    return out


def telegram(texto):
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat:
        log.warning("Telegram sin configurar; informe:\n%s", texto)
        return
    data = urllib.parse.urlencode({"chat_id": chat, "text": texto}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=30).read()


def anotar(con, cfg):
    noticias = sqlite3.connect(f"file:{NOTICIAS_DB}?mode=ro", uri=True)
    try:
        hoy = datetime.now(ET).date()
        total = sum(anotar_dia(noticias, con, leer_velas, (hoy - timedelta(days=d)).isoformat())
                    for d in range(DIAS_REVISAR))
    finally:
        noticias.close()
    log.info("anotados %d casos", total)
    return total


def mejorar(con, cfg):
    inf = semanal(IA(con, cfg), con, NOTICIAS_PY, cfg)
    if inf.get("texto"):
        actual = instrucciones_actuales(NOTICIAS_PY)
        inf["diff"] = "\n".join(difflib.unified_diff(actual.splitlines(), inf["texto"].splitlines(), lineterm="", n=0))
        with open(PROPUESTA_TXT, "w", encoding="utf-8") as f:
            f.write(inf["texto"])
    telegram(informe_texto(inf, cfg))
    log.info("semanal: %s", {k: v for k, v in inf.items() if k not in ("texto", "diff")})
    return inf


def _hecho(con):
    return dict(con.execute("select tarea, clave from hecho").fetchall())


def ejecutar(tarea, fn, con, cfg, ahora):
    """Un solo intento por día (anotar) o semana (mejorar): si falla se registra y no se repite,
    así un fallo de Telegram no vuelve a gastar IA cada minuto. anotar revisa 7 días, recupera solo."""
    clave = ahora.date().isoformat() if tarea == "anotar" else "%d-W%02d" % ahora.isocalendar()[:2]
    try:
        fn(con, cfg)
    except Exception:  # noqa: BLE001
        log.exception("falló %s (no se reintenta hasta el próximo turno)", tarea)
    con.execute("insert or replace into hecho values (?, ?)", (tarea, clave))
    con.commit()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with open(CONFIG, "rb") as f:
        cfg = tomllib.load(f)
    con = sqlite3.connect(MEJ_DB)
    crear_tablas(con)
    if len(sys.argv) > 1:
        {"anotar": anotar, "mejorar": mejorar}[sys.argv[1]](con, cfg)
        return
    while True:
        ahora = datetime.now(ET)
        for tarea in toca(ahora, cfg, _hecho(con)):
            ejecutar(tarea, anotar if tarea == "anotar" else mejorar, con, cfg, ahora)
        time.sleep(PAUSA_S)

if __name__ == "__main__":
    main()
