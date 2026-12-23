"""Nota semanal de cumplimiento de las reglas y avance hacia las 100 operaciones (aprobado por Orlando, 23-dic-2026).

Una operación = desde que se abre un contrato hasta que la cantidad vuelve a 0 (una re-entrada cuenta aparte).
Reglas: entrar solo en el horario; ninguna pérdida mayor al máximo; parar tras 2 pérdidas seguidas o al llegar al máximo diario."""
from __future__ import annotations

import collections
import datetime as dt
from typing import Any

import reporte as r

Op = dict[str, Any]
PERDIDAS_SEGUIDAS, META_OPS, META_CUMPLE = 2, 100, 0.90
HORARIO, GRANDE, RACHA, DIARIO = "Fuera de horario", "Pérdida grande", "Tras 2 pérdidas seguidas", "Tras el máximo del día"


def paradas(ops: list[Op], max_diario: float) -> tuple[dt.datetime | None, dt.datetime | None]:
    """Momentos del día en que tocaba parar: (por racha, por pérdida diaria)."""
    racha = total = 0
    por_racha = por_dia = None
    for x in sorted(ops, key=lambda x: x["t1"]):
        total += x["pnl"]
        racha = racha + 1 if x["pnl"] < 0 else 0
        if racha >= PERDIDAS_SEGUIDAS and not por_racha:
            por_racha = x["t1"]
        if total <= -max_diario and not por_dia:
            por_dia = x["t1"]
    return por_racha, por_dia


def evaluar(ops: list[Op], c: dict[str, Any]) -> list[Op]:
    """Copia de las operaciones con la lista de reglas que rompió cada una."""
    dias, out = collections.defaultdict(list), []
    for x in ops:
        dias[x["dia"]].append(x)
    for lista in dias.values():
        por_racha, por_dia = paradas(lista, float(c["max_diario"]))
        for x in lista:
            rotas = []
            if not c["entrada_desde"] <= x["t0"].strftime("%H:%M") < c["entrada_hasta"]:
                rotas.append(HORARIO)
            if x["pnl"] < -float(c["max_por_trade"]):
                rotas.append(GRANDE)
            if por_racha and x["t0"] > por_racha:
                rotas.append(RACHA)
            if por_dia and x["t0"] > por_dia:
                rotas.append(DIARIO)
            out.append({**x, "rotas": rotas})
    return out


def costo(regla: str, ops: list[Op], c: dict[str, Any]) -> float:
    """Efecto de romper la regla: en pérdida grande, lo que pasó del máximo; en las demás, el resultado de esas operaciones."""
    malas = [x["pnl"] for x in ops if regla in x["rotas"]]
    return sum(v + float(c["max_por_trade"]) for v in malas) if regla == GRANDE else sum(malas)


def texto(semana: list[Op], nuevas: list[Op], c: dict[str, Any]) -> list[str]:
    L = ["\nCUMPLIMIENTO DE TUS REGLAS"]
    if semana:
        bien = sum(not x["rotas"] for x in semana)
        L.append(f"Nota: {bien} de {len(semana)} operaciones con todas las reglas ({100 * bien / len(semana):.0f}%)")
        nombres = {HORARIO: f"{HORARIO} ({c['entrada_desde']}–{c['entrada_hasta']})", GRANDE: f"{GRANDE} (más de ${float(c['max_por_trade']):.0f})",
                   RACHA: RACHA, DIARIO: f"{DIARIO} (−${float(c['max_diario']):.0f})"}
        for regla, nombre in nombres.items():
            n = sum(regla in x["rotas"] for x in semana)
            L.append(f"⚠️ {nombre}: {n} · {r.fmt(costo(regla, semana, c))}" if n else f"✅ {nombre}: 0")
        # Solo reglas de entrada: contar aquí la pérdida grande pondría siempre las peores del lado "fuera"
        ok, mal = (sum(x["pnl"] for x in semana if bool(set(x["rotas"]) - {GRANDE}) == b) for b in (False, True))
        L.append(f"Entradas permitidas: {r.fmt(ok)} · entradas que no tocaban: {r.fmt(mal)}")
        if any(len(x["rotas"]) > 1 for x in semana):
            L.append("Una operación puede romper varias reglas; esas líneas no se suman.")
    else:
        L.append("Sin operaciones cerradas esta semana.")
    n = len(nuevas)
    L.append(f"\nCAMINO A {META_OPS} OPERACIONES (desde el {dt.date.fromisoformat(c['cumplimiento_desde']):%d/%m/%Y})")
    if not n:
        return L + [f"Van 0 de {META_OPS}."]
    neto, cumple = sum(x["pnl"] for x in nuevas), sum(not x["rotas"] for x in nuevas) / n
    L.append(f"Van {n} de {META_OPS} · {r.fmt(neto)} neto · {100 * cumple:.0f}% con todas las reglas")
    if n < META_OPS:
        L.append("Mientras tanto, no subas el tamaño.")
    elif neto > 0 and cumple >= META_CUMPLE:
        L.append("✅ Meta cumplida: ganancia neta y reglas respetadas. Ya puedes revisar si subes el tamaño.")
    else:
        L.append(f"❌ Todavía no: hace falta ganancia neta y al menos {100 * META_CUMPLE:.0f}% con todas las reglas. No subas el tamaño.")
    return L


def descargar(cuentas: list[dict], desde: dt.date, hoy: dt.date) -> list[dict]:
    """Transacciones por semanas desde `desde` (las viejas salen de la caché del reporte anual)."""
    import anual
    vistas, txs = set(), []
    for cta in cuentas:
        lunes = desde - dt.timedelta(days=desde.weekday())
        while lunes <= hoy:
            for t in anual.semana_cuenta(cta, lunes, min(lunes + dt.timedelta(days=6), hoy), hoy):
                if t["transactionId"] not in vistas:
                    vistas.add(t["transactionId"])
                    txs.append({**t, "_cuenta": cta["accountId"][-4:]})
            lunes += dt.timedelta(days=7)
    return txs


def seccion(cuentas: list[dict], desde: dt.date, hasta: dt.date, c: dict[str, Any]) -> list[str]:
    import anual
    inicio = dt.date.fromisoformat(c["cumplimiento_desde"])
    ops = evaluar(anual.posiciones(descargar(cuentas, min(inicio, desde), hasta))[0], c)
    return texto([x for x in ops if desde <= x["dia"] <= hasta], [x for x in ops if inicio <= x["t0"].date() and x["dia"] <= hasta], c)
