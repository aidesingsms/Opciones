"""Vertical de crédito en PAPEL contra el CALL/PUT normal, con el mismo gatillo y la misma salida. Nunca envía órdenes.

Lee en solo lectura las posiciones del simulador. Gatillo CALL -> vertical de PUT; gatillo PUT -> vertical de CALL.
Vende el primer strike fuera del dinero y toma protección a ~0.5 % del precio, mismo vencimiento.
Cobra bid - ask al abrir y paga ask - bid al cerrar. Precios de `datos` (Webull)."""
from __future__ import annotations

import datetime as D
import json
import os
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
DATOS_URL = os.environ.get("DATOS_URL", "http://datos:8000/tool")
SIM_DB = os.environ.get("SIM_DB", "/simulador/simulador.db")
BASE = os.environ.get("VERT_DB", "/datos/verticales.db")
SALIDA = Path(os.environ.get("VERT_SALIDA", "/salida/verticales.json"))
ANCHO, CREDITO_MIN, COMISION = 0.005, 0.10, 0.65   # ancho: % del precio; crédito mínimo: % del ancho; US$ por contrato y lado
TARDE_SEG, CIERRE, META, PAUSA = 120, D.time(15, 57), 60, 6
ESQUEMA = """
create table if not exists vertical(sim_id integer primary key, dia text, tk text, lado text, tipo text, vence text,
  corto text, largo text, k_corto real, k_largo real, credito real, abierta text,
  parcial real, parcial_ts text, motor real, motor_ts text, dia_cierre real, tarde integer default 0, omitida text);
"""
_strikes: dict[tuple, list[dict]] = {}
Fila = dict[str, Any]


def log(*a: Any) -> None:
    print(D.datetime.now(ET).strftime("%m-%d %H:%M:%S"), *a, flush=True)


def pedir(tool: str, **args: Any) -> list[Fila]:
    req = urllib.request.Request(DATOS_URL, json.dumps({"tool": tool, "args": args}).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as f:
        d = json.load(f)
    if not d.get("ok"):
        raise RuntimeError(f"{tool}: {d.get('code')}")
    return d["data"] or []


def db() -> sqlite3.Connection:
    c = sqlite3.connect(BASE)
    c.row_factory = sqlite3.Row
    c.executescript(ESQUEMA)
    return c


def del_simulador(dia: str) -> dict[int, Fila]:
    c = sqlite3.connect(f"file:{SIM_DB}?mode=ro", uri=True, timeout=5)
    c.row_factory = sqlite3.Row
    try:
        return {r["id"]: dict(r) for r in c.execute("select * from posiciones where dia=?", (dia,))}
    finally:
        c.close()


def cotizar(simbolos: list[str]) -> dict[str, tuple[float, float]]:
    out = {}
    for i in range(0, len(simbolos), 20):
        for f in pedir("get_option_snapshot", symbols=",".join(simbolos[i:i + 20]), category="US_OPTION"):
            bid, ask = float(f.get("bid") or 0), float(f.get("ask") or 0)
            if ask > 0 and ask >= bid:
                out[f["symbol"]] = (bid, ask)
    return out


def elegir(strikes: list[float], precio: float, tipo: str) -> tuple[float, float] | None:
    """(strike vendido, strike de protección): primero fuera del dinero y el más cercano a ANCHO más lejos."""
    s = -1 if tipo == "PUT" else 1
    fuera = sorted((k for k in strikes if (k - precio) * s > 0), key=lambda k: abs(k - precio))
    if len(fuera) < 2:
        return None
    corto = fuera[0]
    return corto, min(fuera[1:], key=lambda k: abs(abs(k - corto) - ANCHO * precio))


def patas(tk: str, tipo: str, vence: str, precio: float, dia: str) -> list[Fila]:
    clave = (tk, tipo, vence, dia)
    if clave not in _strikes:
        filas = pedir("get_option_contracts", category="US_OPTION", underlying_symbols=tk, option_type=tipo, start_date=vence, end_date=vence,
                      strike_price_gte=str(round(precio * .93, 2)), strike_price_lte=str(round(precio * 1.07, 2)), page_size=1000)
        filas = [f for f in filas if f.get("root_symbol") == tk and f.get("option_type") == tipo and f.get("expiration_date") == vence]
        if not filas:
            return []
        _strikes[clave] = filas
    return _strikes[clave]


def segundos(ts: str, n: D.datetime) -> float:
    return (n - D.datetime.fromisoformat(ts).astimezone(ET)).total_seconds()


def abrir(c: sqlite3.Connection, r: Fila, n: D.datetime) -> None:
    tipo = "PUT" if r["lado"] == "CALL" else "CALL"
    v = dict(sim_id=r["id"], dia=r["dia"], tk=r["tk"], lado=r["lado"], tipo=tipo, vence=r["vence"], abierta=n.isoformat(timespec="seconds"),
             corto=None, largo=None, k_corto=None, k_largo=None, credito=None, omitida=None)
    if r["aproximada"] or r["estado"] != "ABIERTA" or segundos(r["abierta_ts"], n) > TARDE_SEG:
        v["omitida"] = "gatillo visto tarde"
    else:
        px = next((float(f["price"]) for f in pedir("get_stock_snapshot", symbols=r["tk"], category="US_STOCK") if f.get("price")), 0.0)
        filas = {float(f["strike_price"]): f["symbol"] for f in patas(r["tk"], tipo, r["vence"], px, r["dia"])} if px else {}
        par = elegir(list(filas), px, tipo)
        if par:
            v.update(k_corto=par[0], k_largo=par[1], corto=filas[par[0]], largo=filas[par[1]])
            q = cotizar([v["corto"], v["largo"]])
            if v["corto"] in q and v["largo"] in q:
                v["credito"] = round(q[v["corto"]][0] - q[v["largo"]][1], 4)
        if v["credito"] is None:
            v["omitida"] = "sin precio"
        elif v["credito"] < CREDITO_MIN * abs(v["k_corto"] - v["k_largo"]):
            v["omitida"] = "crédito muy bajo"
    with c:
        c.execute("""insert into vertical(sim_id,dia,tk,lado,tipo,vence,corto,largo,k_corto,k_largo,credito,abierta,omitida)
                     values(:sim_id,:dia,:tk,:lado,:tipo,:vence,:corto,:largo,:k_corto,:k_largo,:credito,:abierta,:omitida)""", v)
    log(r["tk"], r["lado"], "->", v["omitida"] or f"vertical {tipo} {v['k_corto']:g}/{v['k_largo']:g} cobra {v['credito']:.2f}")


def seguir(c: sqlite3.Connection, S: dict[int, Fila], n: D.datetime) -> None:
    """Registra lo que cuesta cerrar cada vertical en la parcial, cuando cierra el motor y a las 15:57."""
    fin, pend = n.time() >= CIERRE, []
    for f in c.execute("select * from vertical where dia=? and omitida is null", (n.date().isoformat(),)):
        r = S.get(f["sim_id"])
        if not r:
            continue
        faltan = {}
        if f["parcial"] is None and r["parcial_ts"]:
            faltan["parcial"] = r["parcial_ts"]
        if f["motor"] is None and r["estado"] == "CERRADA":
            faltan["motor"] = r["cierre_ts"]
        if f["dia_cierre"] is None and fin:
            faltan["dia_cierre"] = n.replace(hour=CIERRE.hour, minute=CIERRE.minute, second=0).isoformat()
        if faltan:
            pend.append((f, faltan))
    if not pend:
        return
    q = cotizar(sorted({s for f, _ in pend for s in (f["corto"], f["largo"])}))
    for f, faltan in pend:
        if f["corto"] not in q or f["largo"] not in q:
            continue
        pago = round(min(max(q[f["corto"]][1] - q[f["largo"]][0], 0.0), abs(f["k_corto"] - f["k_largo"])), 4)
        for campo, ts in faltan.items():
            tarde = segundos(ts, n) > TARDE_SEG
            with c:
                c.execute(f"update vertical set {campo}=?, tarde=max(tarde,?) where sim_id=?", (pago, int(tarde), f["sim_id"]))
                if campo != "dia_cierre":
                    c.execute(f"update vertical set {campo}_ts=? where sim_id=?", (n.isoformat(timespec="seconds"), f["sim_id"]))
            log(f["tk"], campo, f"cerrar cuesta {pago:.2f}, cobró {f['credito']:.2f}", "(tarde)" if tarde else "")


# ---------------------------------------------------------------- resultados
def par(v: Fila, r: Fila) -> Fila | None:
    """Resultado en US$ de las dos versiones del mismo gatillo, con comisión. None si aún no termina o no es comparable."""
    if v["omitida"] or v["tarde"] or v["motor"] is None or r["estado"] != "CERRADA" or r["cierre_prima"] is None:
        return None
    pv = v["parcial"] if v["parcial"] is not None else v["motor"]
    if r["parcial_ts"] and v["parcial"] is None:
        return None
    pr = r["parcial_prima"] if r["parcial_prima"] is not None else r["cierre_prima"]
    vert = lambda pago: round((v["credito"] - pago) * 100 - 4 * COMISION, 2)
    norm = lambda prima: round((prima - r["entrada"]) * 100 - 2 * COMISION, 2)
    return dict(dia=v["dia"], hora=v["abierta"][11:16], tk=v["tk"], lado=v["lado"], tipo=v["tipo"], k=f"{v['k_corto']:g}/{v['k_largo']:g}",
                riesgo_v=round((abs(v["k_corto"] - v["k_largo"]) - v["credito"]) * 100, 2), riesgo_n=round(r["entrada"] * 100, 2),
                v_parcial=vert(pv), n_parcial=norm(pr), v_motor=vert(v["motor"]), n_motor=norm(r["cierre_prima"]),
                v_dia=None if v["dia_cierre"] is None else vert(v["dia_cierre"]))


def resumen(P: list[Fila], campo: str, riesgo: str) -> Fila | None:
    g = [(p[campo], p[riesgo]) for p in P if p[campo] is not None]
    if not g:
        return None
    x = [a for a, _ in g]
    return dict(n=len(x), total=round(sum(x), 2), media=round(sum(x) / len(x), 2), gana=sum(a > 0 for a in x) / len(x), peor=min(x),
                por100=round(100 * sum(x) / sum(b for _, b in g), 1))


def veredicto(P: list[Fila]) -> str:
    """Criterio fijado antes de empezar: los primeros META pares, salida en la parcial."""
    if len(P) < META:
        return "EN CURSO"
    Q = P[:META]
    v = [p["v_parcial"] for p in Q]
    ok = sum(v[:META // 2]) > 0 and sum(v[META // 2:]) > 0 and sum(v) > sum(p["n_parcial"] for p in Q)
    return "GANA EL VERTICAL" if ok else "NO GANA EL VERTICAL"


def escribir(c: sqlite3.Connection, n: D.datetime) -> None:
    V, cache, P = [dict(f) for f in c.execute("select * from vertical order by abierta, sim_id")], {}, []
    for v in V:
        if v["dia"] not in cache:
            cache[v["dia"]] = del_simulador(v["dia"])
        r = cache[v["dia"]].get(v["sim_id"])
        if r and (p := par(v, r)):
            P.append(p)
    omit: dict[str, int] = {}
    for v in V:
        m = v["omitida"] or ("cierre visto tarde" if v["tarde"] else None)
        if m:
            omit[m] = omit.get(m, 0) + 1
    hoy = n.date().isoformat()
    d = dict(hora=n.strftime("%d/%m %H:%M ET"), pares=len(P), meta=META, veredicto=veredicto(P), omitidas=omit,
             abiertas=sum(v["dia"] == hoy and not v["omitida"] and v["motor"] is None for v in V),
             filas=[dict(salida=s, normal=resumen(P, "n_" + k, "riesgo_n") if k != "dia" else None, vertical=resumen(P, "v_" + k, "riesgo_v"))
                    for s, k in (("Vender en la parcial", "parcial"), ("Cuando cierra el motor", "motor"), ("Aguantar hasta 15:57", "dia"))],
             ultimas=P[::-1][:10])
    tmp = SALIDA.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False))
    tmp.replace(SALIDA)


def ciclo(c: sqlite3.Connection, n: D.datetime) -> None:
    S = del_simulador(n.date().isoformat())
    vistos = {f[0] for f in c.execute("select sim_id from vertical where dia=?", (n.date().isoformat(),))}
    for i in sorted(set(S) - vistos):
        try:
            abrir(c, S[i], n)
        except Exception as ex:  # noqa: BLE001 — se reintenta; pasados 2 min queda como "visto tarde"
            log(S[i]["tk"], "abrir:", type(ex).__name__, ex)
    seguir(c, S, n)


def main() -> None:
    c, ultimo = db(), 0.0
    log("verticales v1 · solo papel, nunca envía órdenes")
    while True:
        n = D.datetime.now(ET)
        espera = PAUSA if n.weekday() < 5 and D.time(9, 30) <= n.time() < D.time(16, 5) else 60
        try:
            if espera == PAUSA:
                ciclo(c, n)
            if time.time() - ultimo > 60:
                escribir(c, n)
                ultimo = time.time()
        except Exception as ex:  # noqa: BLE001 — se registra y se reintenta
            log("ciclo:", type(ex).__name__, ex)
            espera = max(espera, 30)
        if "--una-vez" in sys.argv:
            return
        time.sleep(espera)


if __name__ == "__main__":
    main()
