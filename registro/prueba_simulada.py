#!/usr/bin/env python3
"""Simula una sesión con el formato real del motor (trades/plan/log) en una base temporal.
Casos: cierre oficial por log, salida sin log, cierre del día, reinicio sin duplicar,
transiciones de estado y precios en vivo."""
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import registro
from estadisticas import calcular, imprimir

ET = ZoneInfo("America/New_York")
cfg = registro.cargar_config(Path(__file__).parent / "config.toml")
cfg["db"]["ruta"] = str(Path(tempfile.mkdtemp()) / "prueba.db")
con = registro.abrir_db(cfg)
T0 = datetime(2026, 11, 16, 11, 30, tzinfo=ET)  # lunes 11:30 ET


def vig():
    return {"state": "VIGILANDO", "since": "2026-11-16T16:00:00.000Z"}


def activo(state, at, fill, stop, parcial, final, best, conv, regime, block=None):
    return {"state": state, "mode": "RETESTEO", "path": "retesteo-bloqueo", "at": at, "fill": fill,
            "best": best, "stopNow": stop, "conv": conv, "regime": regime, "squeeze": True, "volx": 0.9,
            "wait": 5, "plan": {"entry": fill, "entrySrc": "OI PUT + Redondo", "partial": parcial,
                                "partialSrc": "Redondo", "final": final, "finalSrc": "Muro PUT",
                                "stop": stop, "stopSrc": "Mín ayer + ORB bajo", "atr": 1.0,
                                "gexSig": {"flip": None, "call": 540, "put": 520}, "block": block},
            "opt": {"sym": "X261116P00525000", "entry": 7.1, "stopPx": 4.26}}


def estado(trades, log=(), quotes=None):
    s = {"trades": trades, "log": list(log), "modo": "MIXTO", "at": 0}
    if quotes:
        s["quotes"] = quotes
    return s


def ciclo(m, s):
    registro.procesar(con, cfg, s, T0 + timedelta(minutes=m))


amd_at = "2026-11-16T16:36:00.000Z"   # 11:36 ET
amzn_at = "2026-11-16T16:40:00.000Z"
msft_at = "2026-11-16T19:00:00.000Z"
viejo = {"t": "11:00", "tk": "TSLA", "txt": "CALL cerrado: OBJETIVO · +1.5R"}

# Minuto 0: todo vigilando + un cierre viejo en el log (no hay trade abierto -> se ignora)
ciclo(0, estado({"AMD": {"CALL": vig(), "PUT": vig()}, "AMZN": {"CALL": vig(), "PUT": vig()}}, [viejo]))
# AMD pasa a RETESTEO y luego ACTIVADO (se repite 3 ciclos)
ciclo(3, estado({"AMD": {"CALL": vig(), "PUT": {"state": "RETESTEO", "mode": "RETESTEO", "path": "retesteo-bloqueo"}},
                 "AMZN": {"CALL": vig(), "PUT": vig()}}, [viejo]))
a = activo("ACTIVADO", amd_at, 522.185, 535, 520, 516.19, 522.0, "ALTA", "negativo")
for m in (6, 6.25, 6.5):
    ciclo(m, estado({"AMD": {"CALL": vig(), "PUT": a}, "AMZN": {"CALL": vig(), "PUT": vig()}}, [viejo]))
# AMZN se activa con GEX viejo; precios en vivo
z = activo("ACTIVADO", amzn_at, 264.53, 267.2, 262.5, 260, 264.0, "BAJA", "positivo", "GEX de hace 52 min")
q = {"AMZN": {"last": 264.2}, "AMD": 521.0}
ciclo(10, estado({"AMD": {"CALL": vig(), "PUT": a}, "AMZN": {"CALL": vig(), "PUT": z}}, [viejo], q))
# AMD toca parcial; AMZN va en contra
a2 = dict(a, state="PARCIAL", best=519.8)
ciclo(16, estado({"AMD": {"CALL": vig(), "PUT": a2}, "AMZN": {"CALL": vig(), "PUT": z}}, [viejo],
                 {"AMZN": {"last": 265.4}, "AMD": 519.9}))

# --- Reinicio del registro: nueva conexión a la misma base, mismos trades activos ---
con.close()
con = registro.abrir_db(cfg)
ciclo(20, estado({"AMD": {"CALL": vig(), "PUT": a2}, "AMZN": {"CALL": vig(), "PUT": z}}, [viejo],
                 {"AMZN": {"last": 265.6}, "AMD": 521.5}))

# AMD cerrado por el motor (log) ; AMZN sale de ACTIVADO sin log
cierre_amd = {"t": "11:52", "tk": "AMD", "txt": "PUT cerrado: FALLIDA · -0.28R"}
ciclo(22, estado({"AMD": {"CALL": vig(), "PUT": vig()}, "AMZN": {"CALL": vig(), "PUT": vig()}},
                 [cierre_amd, viejo], {"AMZN": {"last": 266.0}}))
ciclo(25, estado({"AMD": {"CALL": vig(), "PUT": vig()}, "AMZN": {"CALL": vig(), "PUT": vig()}},
                 [cierre_amd, viejo], {"AMZN": {"last": 266.1}}))

# MSFT CALL activo a las 14:00 que sigue abierto al cierre -> FIN_DIA a las 16:05
ms = activo("ACTIVADO", msft_at, 523.4, 520.9, 526.07, 529.61, 524.5, "MEDIA", "negativo")
ms["plan"]["entrySrc"] = "Flip + Cierre ayer"
ciclo(150, estado({"MSFT": {"CALL": ms, "PUT": vig()}}, [], {"MSFT": 524.0}))
ciclo(275, estado({"MSFT": {"CALL": ms, "PUT": vig()}}, [], {"MSFT": 524.8}))

filas = con.execute("""SELECT id,ticker,direccion,conviccion,regimen,gex_viejo,resultado,r_final,
                       mfe_r,mae_r,ts_parcial IS NOT NULL AS parcial FROM gatillos ORDER BY id""").fetchall()
for f in filas:
    print(dict(f))
trans = con.execute("SELECT ticker,direccion,de,a FROM transiciones ORDER BY ts").fetchall()
print("transiciones:", [tuple(t) for t in trans])
print("horizontes:", [tuple(h) for h in con.execute("SELECT gatillo_id,minutos,precio,r FROM horizontes")])

res = {f["ticker"]: (f["resultado"], f["r_final"]) for f in filas}
assert len(filas) == 3, f"esperaba 3 trades, hay {len(filas)}"
assert res["AMD"] == ("FALLIDA", -0.28), res
assert res["AMZN"][0] == "SIN_LOG" and res["AMZN"][1] < 0, res
assert res["MSFT"][0] == "FIN_DIA" and res["MSFT"][1] > 0, res
assert filas[0]["parcial"] == 1 and filas[1]["gex_viejo"] == 1
assert ("AMD", "PUT", "VIGILANDO", "RETESTEO") in [tuple(t) for t in trans]
print("\nOK: activación, sin duplicar tras reinicio, PARCIAL, cierre por log (R oficial), "
      "SIN_LOG, FIN_DIA, transiciones y precios en vivo funcionan")
imprimir(calcular(con))
