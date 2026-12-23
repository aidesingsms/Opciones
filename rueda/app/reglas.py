"""Reglas de la rueda en papel. Funciones puras: no leen precios ni guardan nada."""
from __future__ import annotations

import datetime as D
from typing import Any

DELTA, DIAS_META, DIAS_MIN, DIAS_MAX = 0.25, 30, 21, 45
CIERRE, SPREAD_MAX, PRIMA_MIN, COMISION, LOTE = 0.50, 0.30, 0.05, 0.05, 100
DELTA_MAX = 0.35      # si lo cercano a 0.25 no es líquido, se espera; nunca se toma más riesgo
EARNINGS_DIAS = 84   # sin fecha oficial: último reporte + 84 días (una semana antes de lo habitual)
Fila = dict[str, Any]


def vencimiento_meta(dias: dict[str, int], meta: int, minimo: int, maximo: int) -> str | None:
    """Vencimiento más cercano a `meta` días; None si ninguno está en el rango."""
    validos = {v: d for v, d in dias.items() if minimo <= d <= maximo}
    return min(validos, key=lambda v: (abs(validos[v] - meta), v)) if validos else None


def limite_earnings(filas: list[Fila], hoy: str) -> tuple[str, bool] | None:
    """(fecha, es_oficial) desde la que un PUT no puede seguir abierto. None si no hay con qué saberlo."""
    fechas = [(f["expected_publish_date"], f.get("eps_actual") in (None, "")) for f in filas if f.get("expected_publish_date")]
    futuras = [d for d, pendiente in fechas if pendiente and d >= hoy]
    if futuras:
        return min(futuras), True
    pasadas = [d for d, pendiente in fechas if not pendiente]
    if not pasadas:
        return None
    return (D.date.fromisoformat(max(pasadas)) + D.timedelta(days=EARNINGS_DIAS)).isoformat(), False


def liquida(o: Fila) -> bool:
    bid, ask = o["bid"], o["ask"]
    return bid >= PRIMA_MIN and ask >= bid and (ask - bid) <= SPREAD_MAX * (ask + bid) / 2


def elegir(opciones: list[Fila], strike_min: float = 0.0) -> Fila | None:
    """Opción líquida con delta más cercano al objetivo y strike permitido."""
    buenas = [o for o in opciones if 0 < abs(o["delta"]) <= DELTA_MAX and liquida(o) and o["strike"] >= strike_min]
    return min(buenas, key=lambda o: abs(abs(o["delta"]) - DELTA)) if buenas else None


def contratos_put(efectivo: float, strike: float) -> int:
    return int(efectivo // (strike * LOTE))


def vender(b: Fila, tipo: str, o: Fila, vence: str, n: int) -> tuple[Fila, Fila]:
    """Abre la opción cobrando el bid. Devuelve bolsa y opción nuevas."""
    credito = (o["bid"] * LOTE - COMISION) * n
    nueva = {**b, "efectivo": b["efectivo"] + credito, "primas": b["primas"] + credito}
    if tipo == "CALL":
        nueva["costo"] = b["costo"] - credito / (n * LOTE)
    op = dict(clave=b["clave"], tk=b["tk"], tipo=tipo, simbolo=o["simbolo"], strike=o["strike"], vence=vence, n=n, prima=o["bid"], credito=credito)
    return nueva, op


def toca_cierre(op: Fila, ask: float | None) -> bool:
    return ask is not None and 0 < ask <= op["prima"] * (1 - CIERRE)


def recomprar(b: Fila, op: Fila, ask: float) -> tuple[Fila, float]:
    """Cierra pagando el ask. Devuelve la bolsa nueva y el resultado de la opción."""
    pago = (ask * LOTE + COMISION) * op["n"]
    nueva = {**b, "efectivo": b["efectivo"] - pago, "primas": b["primas"] - pago}
    if op["tipo"] == "CALL":
        nueva["costo"] = b["costo"] + pago / (op["n"] * LOTE)
    return nueva, op["credito"] - pago


def vencer(b: Fila, op: Fila, precio: float) -> tuple[Fila, str, float]:
    """Liquida al vencimiento. Devuelve bolsa, motivo y resultado (en el PUT asignado incluye la caída de la acción)."""
    acc = op["n"] * LOTE
    if op["tipo"] == "PUT" and precio < op["strike"]:
        nueva = {**b, "efectivo": b["efectivo"] - op["strike"] * acc, "acciones": acc,
                 "costo": op["strike"] - op["credito"] / acc}
        return nueva, "ASIGNADO", op["credito"] - (op["strike"] - precio) * acc
    if op["tipo"] == "CALL" and precio > op["strike"]:
        nueva = {**b, "efectivo": b["efectivo"] + op["strike"] * acc, "acciones": 0, "costo": 0.0}
        return nueva, "ACCIONES ENTREGADAS", op["credito"]
    return b, "VENCIÓ SIN VALOR", op["credito"]


def valor(b: Fila, precio: float, op: Fila | None, ask: float | None) -> float:
    """Total de la bolsa: efectivo + acciones − lo que cuesta recomprar la opción."""
    deuda = (op["prima"] if ask is None else ask) * LOTE * op["n"] if op else 0.0
    return b["efectivo"] + b["acciones"] * precio - deuda


def proyeccion(cierres: list[float], precio: float, strike: float, prima: float, ruedas: int) -> Fila:
    """Resultado de 1 PUT al vencer si la acción repite cada tramo histórico de `ruedas` días."""
    res = sorted((prima - max(0.0, strike - precio * cierres[i + ruedas] / cierres[i])) * LOTE - COMISION
                 for i in range(len(cierres) - ruedas))
    return dict(normal=res[len(res) // 2], malo=res[int(0.05 * (len(res) - 1))], peor=res[0],
                gana=sum(r > 0 for r in res) / len(res),
                asignado=sum(precio * cierres[i + ruedas] / cierres[i] < strike for i in range(len(res))) / len(res))
