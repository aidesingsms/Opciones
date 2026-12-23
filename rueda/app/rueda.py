"""Rueda en PAPEL: PUT vendido con efectivo -> acciones -> CALL cubierto. Nunca envía órdenes.
Precios del servicio `datos`; guarda en /datos/rueda.db y escribe la página en /salida/index.html."""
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

import reglas as r

AQUI = Path(__file__).parent
DATOS_URL = os.environ.get("DATOS_URL", "http://datos:8000/tool")
BASE = os.environ.get("RUEDA_DB", "/datos/rueda.db")
SALIDA = Path(os.environ.get("RUEDA_SALIDA", "/salida/index.html"))
HISTORIA = Path(os.environ.get("RUEDA_HISTORIA", "/historia"))
ET = ZoneInfo("America/New_York")
CARTERAS = {"Baratas": {"SOFI": 2500.0, "F": 2500.0}, "TQQQ": {"TQQQ": 5000.0}}
ABRE, CIERRA, LIQUIDA = D.time(10, 0), D.time(15, 45), D.time(16, 5)
FRESCO_SEG, CICLO_SEG, NOCHE_SEG, META_OPS = 20 * 60, 300, 1800, 30
ESQUEMA = """
create table if not exists bolsa(tk text primary key, cartera text, capital real, efectivo real, acciones int default 0,
  costo real default 0, primas real default 0, mantener real);
create table if not exists opcion(id integer primary key, tk text, tipo text, simbolo text, strike real, vence text, n int,
  prima real, credito real, abierta text, cerrada text, motivo text, resultado real);
create unique index if not exists una_abierta on opcion(tk) where cerrada is null;
create table if not exists curva(dia text, tk text, valor real, mantener real, primary key(dia, tk));
"""
_contratos: dict[tuple[str, str, str], list[dict[str, Any]]] = {}


def log(*a: Any) -> None:
    print(D.datetime.now(ET).strftime("%m-%d %H:%M:%S"), *a, flush=True)


def db() -> sqlite3.Connection:
    c = sqlite3.connect(BASE)
    c.row_factory = sqlite3.Row
    c.executescript(ESQUEMA)
    for cartera, tks in CARTERAS.items():
        for tk, cap in tks.items():
            c.execute("insert or ignore into bolsa(tk,cartera,capital,efectivo) values(?,?,?,?)", (tk, cartera, cap, cap))
    c.commit()
    return c


# ---------------------------------------------------------------- precios
def pedir(tool: str, **args: Any) -> list[dict[str, Any]]:
    cuerpo = json.dumps({"tool": tool, "args": args}).encode()
    req = urllib.request.Request(DATOS_URL, cuerpo, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as f:
        d = json.load(f)
    time.sleep(0.4)
    if not d.get("ok"):
        raise RuntimeError(f"{tool}: {d.get('code')}")
    return d["data"] or []


def num(x: Any) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def precios(tks: list[str]) -> dict[str, float]:
    filas = pedir("get_stock_snapshot", symbols=",".join(tks), category="US_STOCK")
    return {f["symbol"]: num(f.get("price")) for f in filas if num(f.get("price")) > 0}


def cotizar(simbolos: list[str]) -> dict[str, dict[str, Any]]:
    out = {}
    for i in range(0, len(simbolos), 20):
        for f in pedir("get_option_snapshot", symbols=",".join(simbolos[i:i + 20]), category="US_OPTION"):
            out[f["symbol"]] = dict(simbolo=f["symbol"], strike=num(f.get("strike_price")), bid=num(f.get("bid")),
                                    ask=num(f.get("ask")), delta=num(f.get("delta")), iv=num(f.get("imp_vol")),
                                    hora=num(f.get("quote_time")) / 1000)
    return out


def contratos(tk: str, tipo: str, hoy: D.date, precio: float) -> list[dict[str, Any]]:
    clave = (tk, tipo, hoy.isoformat())
    if clave not in _contratos:
        filas, ultimo = [], None
        while True:
            extra = {"last_instrument_id": ultimo} if ultimo else {}
            pag = pedir("get_option_contracts", category="US_OPTION", underlying_symbols=tk, option_type=tipo,
                        start_date=(hoy + D.timedelta(days=4)).isoformat(),
                        end_date=(hoy + D.timedelta(days=r.DIAS_MAX)).isoformat(),
                        strike_price_gte=str(round(precio * .6, 2)), strike_price_lte=str(round(precio * 1.8, 2)),
                        page_size=1000, **extra)
            filas += [f for f in pag if f.get("root_symbol") == tk and f.get("option_type") == tipo]
            if len(pag) < 1000:
                break
            ultimo = pag[-1]["instrument_id"]
        for k in [k for k in _contratos if k[2] != clave[2]]:
            del _contratos[k]
        if not filas:
            return []
        _contratos[clave] = filas
    return _contratos[clave]


def candidata(tk: str, tipo: str, hoy: D.date, precio: float, plazo: tuple[int, int, int],
              strike_min: float = 0.0) -> tuple[str, dict[str, Any]] | None:
    """(vencimiento, opción) que cumple las reglas para el plazo (meta, mínimo, máximo)."""
    filas = contratos(tk, tipo, hoy, precio)
    dias = {f["expiration_date"]: (D.date.fromisoformat(f["expiration_date"]) - hoy).days for f in filas}
    vence = r.vencimiento_meta(dias, *plazo)
    if not vence:
        return None
    lado = [f for f in filas if f["expiration_date"] == vence and num(f["strike_price"]) >= strike_min
            and (num(f["strike_price"]) <= precio * 1.02 if tipo == "PUT" else num(f["strike_price"]) >= precio * .98)]
    lado.sort(key=lambda f: abs(num(f["strike_price"]) - precio))
    o = r.elegir(list(cotizar([f["symbol"] for f in lado[:40]]).values()), strike_min)
    return (vence, o) if o else None


# ---------------------------------------------------------------- ciclo
MES, SEMANA = (r.DIAS_META, r.DIAS_MIN, r.DIAS_MAX), (7, 4, 12)


def guardar_bolsa(c: sqlite3.Connection, b: dict[str, Any]) -> None:
    c.execute("update bolsa set efectivo=:efectivo,acciones=:acciones,costo=:costo,primas=:primas,mantener=:mantener where tk=:tk", b)


def cerrar_op(c: sqlite3.Connection, op: dict[str, Any], motivo: str, res: float, ts: str) -> None:
    c.execute("update opcion set cerrada=?,motivo=?,resultado=? where id=?", (ts, motivo, res, op["id"]))
    log(op["tk"], op["tipo"], op["strike"], motivo, round(res, 2))


def abierta(c: sqlite3.Connection, tk: str) -> dict[str, Any] | None:
    f = c.execute("select * from opcion where tk=? and cerrada is null", (tk,)).fetchone()
    return dict(f) if f else None


def ya_vencio(vence: str, ahora: D.datetime) -> bool:
    hoy = ahora.date().isoformat()
    return hoy > vence or (hoy == vence and ahora.time() >= LIQUIDA)


def gestionar(c: sqlite3.Connection, b: dict[str, Any], precio: float, ahora: D.datetime) -> dict[str, Any]:
    """Aplica las reglas a una bolsa y la guarda. Devuelve cotización de la opción abierta y nota para la página."""
    ts, tk = ahora.isoformat(timespec="seconds"), b["tk"]
    abierto = ahora.weekday() < 5 and ABRE <= ahora.time() <= CIERRA
    fresca = lambda o: ahora.timestamp() - o["hora"] < FRESCO_SEG
    op, q = abierta(c, tk), None
    if op and ya_vencio(op["vence"], ahora):
        b, motivo, res = r.vencer(b, op, precio)
        with c:
            guardar_bolsa(c, b)
            cerrar_op(c, op, motivo, res, ts)
        op = None
    if op:
        q = cotizar([op["simbolo"]]).get(op["simbolo"])
        if not (abierto and q and fresca(q) and r.toca_cierre(op, q["ask"])):
            return dict(q=q, nota="")
        b, res = r.recomprar(b, op, q["ask"])
        with c:
            guardar_bolsa(c, b)
            cerrar_op(c, op, "CERRADA AL 50 %", res, ts)
    if not abierto:
        return dict(q=None, nota="Esperando el mercado: abre operaciones de 10:00 a 15:45 ET.")
    tipo = "CALL" if b["acciones"] else "PUT"
    x = candidata(tk, tipo, ahora.date(), precio, MES, b["costo"] if tipo == "CALL" else 0.0)
    if not x or not fresca(x[1]):
        return dict(q=None, nota="Ningún CALL por encima de tu costo paga lo suficiente." if tipo == "CALL"
                    else "Sin un PUT que cumpla las reglas ahora mismo.")
    vence, o = x
    n = b["acciones"] // r.LOTE if tipo == "CALL" else r.contratos_put(b["efectivo"], o["strike"])
    if n < 1:
        return dict(q=None, nota=f"No alcanza: el PUT {o['strike']:g} pide US${o['strike'] * r.LOTE:,.0f}.")
    b, nueva = r.vender({**b, "mantener": b["mantener"] or b["capital"] / precio}, tipo, o, vence, n)
    with c:
        guardar_bolsa(c, b)
        c.execute("insert into opcion(tk,tipo,simbolo,strike,vence,n,prima,credito,abierta) values(?,?,?,?,?,?,?,?,?)",
                  (tk, tipo, nueva["simbolo"], nueva["strike"], vence, n, nueva["prima"], nueva["credito"], ts))
    log(tk, "abre", tipo, o["strike"], vence, "x", n, "a", o["bid"])
    return dict(q=o, nota="")


def proyectar(tk: str, precio: float, hoy: D.date) -> list[dict[str, Any]]:
    """PUT de hoy a 1 semana y 1 mes, con prima real y movimientos históricos de la acción."""
    d = json.loads((HISTORIA / f"{tk}.json").read_text())["cierres"]
    cierres, out = [d[k] for k in sorted(d)], []
    for nombre, plazo in (("1 semana", SEMANA), ("1 mes", MES)):
        x = candidata(tk, "PUT", hoy, precio, plazo)
        if not x:
            out.append(dict(plazo=nombre))
            continue
        vence, o = x
        dias = (D.date.fromisoformat(vence) - hoy).days
        out.append(dict(plazo=nombre, vence=vence, dias=dias, strike=o["strike"], prima=o["bid"], iv=o["iv"],
                        efectivo=o["strike"] * r.LOTE, equilibrio=o["strike"] - o["bid"], desde=min(d)[:4],
                        **r.proyeccion(cierres, precio, o["strike"], o["bid"], max(1, round(dias * 252 / 365)))))
    return out


def ciclo(c: sqlite3.Connection, ahora: D.datetime) -> None:
    bolsas = [dict(f) for f in c.execute("select * from bolsa order by rowid")]
    px, filas = precios([b["tk"] for b in bolsas]), []
    for b in bolsas:
        tk, info, proy = b["tk"], dict(q=None, nota="Sin precio ahora mismo."), []
        if tk in px:
            try:
                info = gestionar(c, b, px[tk], ahora)
                proy = proyectar(tk, px[tk], ahora.date())
            except Exception as ex:  # noqa: BLE001 — un ticker con error no detiene a los demás; se ve en la página
                log(tk, "error", type(ex).__name__, ex)
                info = dict(q=None, nota="No se pudieron leer los precios; se reintenta solo.")
        b = dict(c.execute("select * from bolsa where tk=?", (tk,)).fetchone())
        op = abierta(c, tk)
        if tk in px:
            ask = info["q"]["ask"] if info["q"] and info["q"]["ask"] > 0 else None
            total = r.valor(b, px[tk], op, ask)
            mant = b["mantener"] * px[tk] if b["mantener"] else b["capital"]
            with c:
                c.execute("insert or replace into curva values(?,?,?,?)", (ahora.date().isoformat(), tk, total, mant))
        else:
            ask = None
            u = c.execute("select valor,mantener from curva where tk=? order by dia desc limit 1", (tk,)).fetchone()
            total, mant = (u["valor"], u["mantener"]) if u else (b["capital"], b["capital"])
        filas.append(dict(b, precio=px.get(tk), op=op, ask=ask, nota=info["nota"], total=total, mant=mant, proy=proy))
    escribir(c, filas, ahora)


def escribir(c: sqlite3.Connection, filas: list[dict[str, Any]], ahora: D.datetime) -> None:
    ult = [dict(f) for f in c.execute("select * from opcion where cerrada is not null order by cerrada desc limit 12")]
    n, = c.execute("select count(*) from opcion where cerrada is not null").fetchone()
    d = dict(hora=ahora.strftime("%d/%m %H:%M ET"), ts=int(ahora.timestamp()), cerradas=n, meta=META_OPS, filas=filas,
             ultimas=ult, carteras=list(CARTERAS))
    j = json.dumps(d, ensure_ascii=False).replace("<", "\\u003c")
    tmp = SALIDA.with_suffix(".tmp")
    tmp.write_text((AQUI / "plantilla.html").read_text().replace("/*DATOS*/null", j))
    tmp.replace(SALIDA)


def main() -> None:
    una_vez, c = "--una-vez" in sys.argv, db()
    while True:
        ahora = D.datetime.now(ET)
        try:
            ciclo(c, ahora)
        except Exception as ex:  # noqa: BLE001 — se registra y se reintenta en el próximo ciclo
            log("ciclo:", type(ex).__name__, ex)
            if una_vez:
                raise
        if una_vez:
            return
        activo = ahora.weekday() < 5 and D.time(9, 30) <= ahora.time() <= D.time(16, 30)
        time.sleep(CICLO_SEG if activo else NOCHE_SEG)


if __name__ == "__main__":
    main()
