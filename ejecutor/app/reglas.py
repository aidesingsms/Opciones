"""Reglas puras del ejecutor (sin red ni base): vencimiento, contrato, tamaño, salidas y límites."""
import math
from datetime import date, datetime, timedelta

MULTIPLICADOR = 100


def hm(texto):
    h, m = texto.split(":")
    return int(h) * 60 + int(m)


def minutos(dt):
    return dt.hour * 60 + dt.minute


def dia_habil_siguiente(d):
    d = d + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def vencimiento_objetivo(ahora, hora_corte):
    """0DTE antes de la hora de corte; después, el siguiente día hábil."""
    hoy = ahora.date()
    return hoy if minutos(ahora) < hm(hora_corte) else dia_habil_siguiente(hoy)


def simbolo_occ(raiz, vence, tipo, strike):
    """AMD + 2026-12-11 + PUT + 415 -> AMD261211P00415000"""
    return f"{raiz}{vence:%y%m%d}{'C' if tipo == 'CALL' else 'P'}{int(round(strike * 1000)):08d}"


def strikes_itm(contratos, precio, direccion):
    """Strikes dentro del dinero, del más cercano al precio al más lejano."""
    if direccion == "CALL":
        return sorted({float(c["strike_price"]) for c in contratos if float(c["strike_price"]) < precio}, reverse=True)
    return sorted({float(c["strike_price"]) for c in contratos if float(c["strike_price"]) > precio})


def elegir_contrato(snapshots, delta_min, delta_max, delta_ideal):
    """El contrato con |delta| en rango, con bid y ask válidos, más cercano al delta ideal. None si no hay."""
    validos = []
    for s in snapshots:
        try:
            d, bid, ask = abs(float(s["delta"])), float(s["bid"]), float(s["ask"])
        except (KeyError, TypeError, ValueError):
            continue
        if delta_min <= d <= delta_max and 0 < bid <= ask:
            validos.append((abs(d - delta_ideal), ask - bid, s))
    if not validos:
        return None
    validos.sort(key=lambda x: (x[0], x[1]))
    return validos[0][2]


def riesgo_un_contrato(delta, distancia_stop, bid, ask):
    """Pérdida estimada de 1 contrato si toca el stop, con P&L realista (paga el spread). Nunca más que la prima."""
    perdida = (abs(delta) * abs(distancia_stop) + (ask - bid)) * MULTIPLICADOR
    return min(perdida, ask * MULTIPLICADOR)


def contratos_a_operar(riesgo_1, riesgo_por_trade, riesgo_max_uno):
    """Cuántos contratos; 0 = saltar la señal."""
    if riesgo_1 <= 0:
        return 0
    n = math.floor(riesgo_por_trade / riesgo_1)
    if n >= 1:
        return n
    return 1 if riesgo_1 <= riesgo_max_uno else 0


def medio(bid, ask):
    return round((bid + ask) / 2, 4)


def pnl(entrada, salida, contratos):
    return round((salida - entrada) * contratos * MULTIPLICADOR, 2)


def cruzo_nivel(direccion, precio, nivel):
    """True si el subyacente tocó el nivel de salida (stop o trailing)."""
    if nivel is None or precio is None:
        return False
    return precio <= nivel if direccion == "CALL" else precio >= nivel


def motivo_salida(pos, ahora, corredor, precio_und, mid_opcion, cfg):
    """Devuelve el motivo para cerrar la posición o None. El orden importa: la primera regla que aplica."""
    if minutos(ahora) >= hm(cfg["hora_cierre"]):
        return f"cierre {cfg['hora_cierre']}"
    if corredor and corredor.get("estado") == "FIN":
        return f"Vigía: {corredor.get('motivo') or 'fin del corredor'}"
    if corredor:
        nivel = corredor.get("trail") if corredor.get("estado") == "TRAIL" else corredor.get("stop")
        if cruzo_nivel(pos["direccion"], precio_und, nivel):
            return "trailing (propio)" if corredor.get("estado") == "TRAIL" else "stop del plan (propio)"
    elif cruzo_nivel(pos["direccion"], precio_und, pos["stop_und"]):
        return "stop del plan (propio)"
    if mid_opcion is not None and pos["entrada_paper"] > 0:
        caida = (1 - mid_opcion / pos["entrada_paper"]) * 100
        if caida >= cfg["stop_prima_pct"]:
            return f"stop de prima −{cfg['stop_prima_pct']:g}%"
    return None


def dia_parado(pnls_realistas_del_dia, perdidas_seguidas_max, perdida_diaria_max):
    """Motivo para apagar el día o None. Recibe los P&L realistas cerrados hoy, en orden."""
    total = sum(pnls_realistas_del_dia)
    if total <= -abs(perdida_diaria_max):
        return f"pérdida del día {total:+.2f} (tope −{perdida_diaria_max:g})"
    seguidas = 0
    for p in reversed(pnls_realistas_del_dia):
        if p < 0:
            seguidas += 1
        else:
            break
    if seguidas >= perdidas_seguidas_max:
        return f"{seguidas} pérdidas seguidas"
    return None


def en_ventana_entrada(ahora, hora_ultima):
    return ahora.weekday() < 5 and hm("09:30") <= minutos(ahora) < hm(hora_ultima)


def edad_min(ts_senal, ahora):
    return (ahora - datetime.fromisoformat(ts_senal)).total_seconds() / 60


def fecha(texto):
    return date.fromisoformat(texto)
