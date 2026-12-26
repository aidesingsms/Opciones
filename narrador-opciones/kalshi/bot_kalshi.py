#!/usr/bin/env python3
"""kalshi v1 — bot de Kalshi para BTC 15 min (serie KXBTC15M), mismas reglas que el bot de Polymarket.

p: modelo v2 del Narrador con el objetivo que publica Kalshi (precio de Coinbase, fuente_cb.py; velas del Narrador).
Entra cuando la p se bloquea (≥ 0.80 tras el 35 % de la ventana, sin impulso), con precio 0.85–0.93 en el libro real
(niveles ≥ 1 contrato), ventaja ≥ 0 sobre la calibración de la sombra, ≥ 30 s para el cierre y fuera de las horas
bloqueadas. Stop real: pérdida ≥ 30 % (salvo los últimos 3 min) o p del lado < 0.50. Límite del día y freno.
modo "papel" simula contra el libro real; solo modo "real" envía órdenes (aprobado por Orlando el 16-dic-2026).
Uso: correr.sh bot_kalshi.py (real, pide la passphrase) · correr_papel.sh (papel, sin clave)
"""
import csv
import json
import logging
import math
import os
import time
import tomllib
import urllib.request
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import fuente_cb
import mercado
import modelo

ET = ZoneInfo("America/New_York")
BASE = os.environ.get("KALSHI_BASE", "/opt/polymarket/kalshi")
DATOS = os.path.join(BASE, "datos")
OPS = os.path.join(DATOS, "kalshi_operaciones.csv")
STOP_F = os.path.join(DATOS, "kalshi_stop.json")
DIARIO = os.path.join(DATOS, "kalshi_diario.csv")   # resultado por día ET (corte 12 de la noche)
CAMINO = os.path.join(DATOS, "kalshi_camino.csv")   # camino v1: p y precio del lado cada revisión del stop mientras hay posición
COLS_CAMINO = ["ts_et", "ticker", "lado", "quedan_s", "p_lado", "bid_lado", "bid_n", "q_abierta"]
LATIDO = os.path.join(DATOS, "kalshi_estado.json")
PARAR = os.path.join(BASE, "PARAR")
CFG_F = os.path.join(BASE, "kalshi.toml")
SOMBRA_CSV = os.environ.get("SOMBRA_CSV", "/opt/polymarket/datos/sombra.csv")
NARRADOR = "http://127.0.0.1:8500/oficina/narrador/api/estado?activo=BTC"
COLS = ["ts_et", "modo", "ticker", "lado", "p_kalshi", "objetivo_kalshi", "objetivo_pm", "precio_pm", "ask", "precio_lim", "ventaja",
        "cantidad", "orden_id", "llenado", "precio_prom", "costo", "comision", "venta_q", "venta_ingreso", "settlement", "pnl",
        "flujo_si_usd", "flujo_no_usd", "nota"]
DEFECTO = {"modo": "papel", "usd_por_op": 2.0, "perdida_max_dia": 10.0, "perdida_desde": "", "precio_min": 0.85, "precio_max": 0.93,
           "ventaja_min": 0.0, "deslizamiento": 0.02, "seg_min_restantes": 30, "usar_calibracion": True, "calib_min_llamadas": 40,
           "calib_z": 1.28, "calib_banda": 0.025, "comision_pct": 0.015, "horas_bloqueadas": [6, 15, 23], "horas_bloqueadas_semana": [], "freno_n": 20,
           "freno_acierto": 0.90, "freno_perdida": 20.0, "freno_desde": "", "reintento_seg": 5, "max_ordenes_ventana": 3,
           "stop_modo": "real", "stop_pct": 0.30, "stop_p": 0.50, "stop_desliz": 0.03, "stop_seg_cierre": 15,
           "stop_pct_sin_ultimos_seg": 180, "stop_cada_seg": 3, "cobrar_px": 0.0, "capital": 10.0,
           "zigzag_modo": "off", "zigzag_seg": 180, "zigzag_cada_seg": 5,   # zigzag v1
           "subida_modo": "off", "subida_seg": 120, "subida_min": 0.20,   # subida v1
           "compresion_modo": "off", "compresion_velas": 3, "compresion_max_edad_s": 180}   # compresión v1
log = logging.getLogger("kalshi")


def ahora_ms() -> int:
    return int(time.time() * 1000)


def hora_bloqueada(C: dict, ahora: datetime) -> bool:
    """horas_bloqueadas: todos los días · horas_bloqueadas_semana: solo lunes a viernes (19-dic, Orlando)."""
    horas = list(C["horas_bloqueadas"])
    if ahora.weekday() < 5:
        horas += C.get("horas_bloqueadas_semana", [])
    return ahora.hour in horas


def hoy_et() -> str:
    return datetime.now(ET).strftime("%Y-%m-%d")


def cfg(ruta: str = CFG_F) -> dict:
    c = dict(DEFECTO)
    try:
        with open(ruta, "rb") as f:
            c.update(tomllib.load(f))
    except FileNotFoundError:
        pass
    return c


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


SHARD_DEFECTO = 2   # shard v1 (20-dic): KXBTC15M está en el exchange_index 2


def saldos_por_shard(d: dict) -> dict:
    """shard v1: {exchange_index: dólares} de GET /portfolio/subaccounts/balances (subcuenta 0).
    `balance` viene en dólares como texto ("11.0590"); si llega entero, son centavos."""
    out = {}
    for x in d.get("subaccount_balances") or []:
        if (x.get("subaccount_number") or 0) != 0:
            continue
        v = x.get("balance")
        dol = num(v) if isinstance(v, str) else (None if v is None else v / 100)
        if dol is not None and x.get("exchange_index") is not None:
            out[int(x["exchange_index"])] = round(dol, 2)
    return out


# ---------------------------------------------------------------- registro
def leer_ops(ruta: str = OPS) -> list:
    try:
        with open(ruta, newline="") as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []


def guardar_ops(filas: list, ruta: str = OPS) -> None:
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(filas)
    os.replace(tmp, ruta)


def abiertas(filas: list, modo: str) -> list:
    return [r for r in filas if r.get("modo") == modo and (num(r.get("llenado")) or 0) > 0 and r.get("pnl") in ("", None)]


# ---------------------------------------------------------------- calibración (igual que bot_pm.py v5: por precio)
_cal = {"t": 0, "filas": []}


def resultados_sombra() -> list:
    if time.time() - _cal["t"] < 60:
        return _cal["filas"]
    out = []
    try:
        with open(SOMBRA_CSV) as f:
            for r in csv.DictReader(f):
                if (r.get("activo") or "BTC") != "BTC" or not r.get("llamada") or r.get("resultado") not in ("W", "L"):
                    continue
                s = r.get("settlement_pm")
                gano = ((float(s) >= 0.5) == (r["llamada"] == "UP")) if s not in ("", None) else r["resultado"] == "W"
                out.append((r["ventana"], gano, num(r.get("precio_lado"))))
    except OSError:
        pass
    _cal.update(t=time.time(), filas=out)
    return out


def wilson_bajo(g: int, n: int, z: float):
    if n == 0:
        return None
    ph = g / n
    return (ph + z * z / (2 * n) - z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n))) / (1 + z * z / n)


def p_calibrada_precio(C: dict, precio: float) -> tuple:
    F = [x for x in resultados_sombra() if x[0] == "15m" and x[2] is not None and abs(x[2] - precio) <= C["calib_banda"]]
    if len(F) < C["calib_min_llamadas"]:
        return None, len(F)
    g = sum(1 for x in F if x[1])
    return wilson_bajo(g, len(F), C["calib_z"]), len(F)


# ---------------------------------------------------------------- riesgo
def pnl_dia(filas: list, modo: str, dia: str, desde: str) -> tuple:
    real = abierto = 0.0
    for r in filas:
        if r.get("modo") != modo or not r["ts_et"].startswith(dia) or r["ts_et"] < (desde or ""):
            continue
        if r.get("pnl") not in ("", None):
            real += float(r["pnl"])
        elif (num(r.get("llenado")) or 0) > 0:
            abierto += num(r.get("costo")) or 0
    return round(real, 2), round(abierto, 2)


def resumen_dias(filas: list, modo: str, capital: float) -> list:
    """Resultado por día ET (corte a las 12 de la noche): solo operaciones llenadas y con resultado."""
    D = {}
    for r in filas:
        if r.get("modo") != modo or (num(r.get("llenado")) or 0) <= 0 or r.get("pnl") in ("", None):
            continue
        d = D.setdefault(r["ts_et"][:10], {"operaciones": 0, "ganadas": 0, "pnl": 0.0})
        d["operaciones"] += 1
        d["ganadas"] += float(r["pnl"]) > 0
        d["pnl"] += float(r["pnl"])
    out = []
    for dia in sorted(D):
        d = D[dia]
        pnl = round(d["pnl"], 2)
        out.append({"dia": dia, "operaciones": d["operaciones"], "ganadas": d["ganadas"], "perdidas": d["operaciones"] - d["ganadas"],
                    "acierto": round(d["ganadas"] / d["operaciones"], 3), "pnl": pnl,
                    "pct": round(pnl / capital * 100, 1) if capital > 0 else None})
    return out


def registrar_cruce(z: dict, t: float, px: float, objetivo: float, cada_s: float) -> None:
    """zigzag v1: una muestra cada `cada_s` s de qué lado del objetivo está BTC; guarda la hora de cada cruce."""
    if z.get("t") is not None and t - z["t"] < cada_s:
        return
    arriba = px > objetivo
    if z.get("arriba") is not None and arriba != z["arriba"]:
        z.setdefault("cruces", []).append(t)
    z["t"], z["arriba"] = t, arriba


def cruces_recientes(z: dict, t: float, seg: float) -> int:
    return sum(1 for c in z.get("cruces", []) if c >= t - seg)


def decidir_zigzag(C: dict, n: int) -> tuple:
    """(bloquear, texto para la nota). Modo sombra: no bloquea, solo anota."""
    if C["zigzag_modo"] not in ("sombra", "real") or n <= 0:
        return False, ""
    if C["zigzag_modo"] == "real":
        return True, f"zigzag: {n} cruces del objetivo en {C['zigzag_seg']:g} s"
    return False, f"zigzag sombra: {n} cruces del objetivo en {C['zigzag_seg']:g} s (la habría filtrado)"


# ---------- subida v1 (19-dic, Orlando): no entrar si el lado viene de subir fuerte (persecución) ----------
def registrar_lado(h: list, t: float, pm, cada_s: float = 5, guardar_s: float = 300) -> None:
    """subida v1: una muestra cada `cada_s` s del precio medio UP de Polymarket (campo pm del Narrador)."""
    if not pm or pm.get("bid") is None or pm.get("ask") is None:
        return
    if h and t - h[-1][0] < cada_s:
        return
    h.append((t, (pm["bid"] + pm["ask"]) / 2))
    while h and t - h[0][0] > guardar_s:
        h.pop(0)


def subida_lado(h: list, t: float, lado: str, seg: float, tolerancia: float = 20):
    """Cuánto subió el precio medio del lado en los últimos `seg` s; None si no hay muestra de entonces."""
    viejas = [x for x in h if x[0] <= t - seg]
    if not viejas or (t - seg) - viejas[-1][0] > tolerancia:
        return None
    d = h[-1][1] - viejas[-1][1]
    return round(d if lado == "UP" else -d, 4)


def decidir_subida(C: dict, sube) -> tuple:
    """(bloquear, texto para la nota). Modo sombra: no bloquea, solo anota."""
    if C["subida_modo"] not in ("sombra", "real") or sube is None or sube < C["subida_min"]:
        return False, ""
    if C["subida_modo"] == "real":
        return True, f"subida: el lado subió {sube:+.2f} en {C['subida_seg']:g} s"
    return False, f"subida sombra: el lado subió {sube:+.2f} en {C['subida_seg']:g} s (la habría filtrado)"


# ---------- compresión v1 (19-dic, Orlando): no entrar en la franja amarilla del Narrador ----------
def decidir_compresion(C: dict, comp, ahora_ms_: float) -> tuple:
    """(bloquear, texto para la nota). comp = campo `compresion` del Narrador (velas de 15m muy pequeñas).
    Solo cuenta la franja amarilla (>= compresion_velas velas en zona); el aviso gris de 1-2 velas no.
    Si el dato está viejo no bloquea (el cálculo del Narrador falló), pero lo anota."""
    if C["compresion_modo"] not in ("sombra", "real") or not comp:
        return False, ""
    if comp.get("estado") not in ("zona", "fuerte") or (comp.get("velas") or 0) < C["compresion_velas"]:
        return False, ""
    edad = (ahora_ms_ - (comp.get("ts") or 0)) / 1000
    if edad > C["compresion_max_edad_s"]:
        return False, f"compresión: dato viejo ({edad:.0f} s), no se aplicó"
    txt = f"compresión 15m ({comp['velas']} velas, rango {comp.get('razon', 0) * 100:.0f}% de lo normal)"
    if C["compresion_modo"] == "real":
        return True, txt
    return False, txt + " · sombra: la habría filtrado"


def anotar_camino(r: dict, quedan: float, p_lado, lb: dict, q: float, ruta: str = CAMINO) -> None:
    """camino v1: una fila por revisión del stop (cada ~3 s) mientras la posición está abierta. Solo registra."""
    lado_si = r["lado"] == "UP"
    bid, n = lb.get("yes_bid" if lado_si else "no_bid"), lb.get("yes_bid_n" if lado_si else "no_bid_n")
    nuevo = not os.path.exists(ruta)
    with open(ruta, "a", newline="") as f:
        w = csv.writer(f)
        if nuevo:
            w.writerow(COLS_CAMINO)
        w.writerow([datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S"), r["ticker"], r["lado"], round(quedan, 1),
                    "" if p_lado is None else round(p_lado, 4), "" if bid is None else bid, "" if n is None else n, q])


def guardar_diario(dias: list, ruta: str) -> None:
    with open(ruta + ".tmp", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["dia", "operaciones", "ganadas", "perdidas", "acierto", "pnl", "pct"])
        w.writeheader()
        w.writerows(dias)
    os.replace(ruta + ".tmp", ruta)


def resumen_freno(filas: list, modo: str, desde: str) -> dict:
    R = [r for r in filas if r.get("modo") == modo and r.get("orden_id") and r["ts_et"] >= (desde or "")]
    llen = [r for r in R if (num(r.get("llenado")) or 0) > 0]
    res = [r for r in llen if r.get("pnl") not in ("", None)]
    gan = sum(1 for r in res if float(r["pnl"]) > 0)
    return {"desde": desde, "enviadas": len(R), "llenadas": len(llen), "con_resultado": len(res), "ganadas": gan,
            "acierto": round(gan / len(res), 3) if res else None, "pnl": round(sum(float(r["pnl"]) for r in res), 2)}


def motivo_freno(v: dict, C: dict):
    if v["con_resultado"] >= C["freno_n"] and (v["acierto"] or 0) < C["freno_acierto"]:
        return f"freno: acierto {v['acierto'] * 100:.0f}% en {v['con_resultado']} llenadas (< {C['freno_acierto'] * 100:.0f}%)"
    if v["pnl"] <= -abs(C["freno_perdida"]):
        return f"freno: pérdida acumulada {v['pnl']:+.2f} (límite -{abs(C['freno_perdida']):.2f})"
    return None


def decidir_stop(C: dict, q: float, costo: float, px_lado, p_lado, quedan_s: float):
    """Motivo para vender ya (igual que bot_pm v12) o None."""
    if quedan_s <= C["stop_seg_cierre"]:
        return None
    if px_lado is not None and costo > 0:
        perdida = 1 - q * px_lado / costo
        if perdida >= C["stop_pct"] and quedan_s > C["stop_pct_sin_ultimos_seg"]:
            return f"pérdida {perdida * 100:.0f}% ≥ {C['stop_pct'] * 100:.0f}%"
    if p_lado is not None and p_lado < C["stop_p"]:
        return f"p {p_lado:.2f} < {C['stop_p']:.2f}"
    return None


def decidir_cobro(C: dict, px_lado, quedan_s: float):
    """Motivo para cobrar ya (el comprador paga ≥ cobrar_px) o None. cobrar_px 0 = apagado."""
    if C["cobrar_px"] <= 0 or px_lado is None or quedan_s <= 0:
        return None
    if px_lado >= C["cobrar_px"] - 1e-9:
        return f"cobro {px_lado:.3f} ≥ {C['cobrar_px']:.3f}"
    return None


def comision(q: float, px: float) -> float:
    """Comisión de Kalshi para quien toma: 0.07 × contratos × P × (1 − P), redondeada hacia arriba al centavo."""
    return math.ceil(0.07 * q * px * (1 - px) * 100 - 1e-9) / 100


def pnl_final(q: float, costo: float, venta_q: float, venta_ingreso: float, gano: bool) -> float:
    return round(venta_ingreso + (q - venta_q) * (1.0 if gano else 0.0) - costo, 4)


def leer_narrador() -> dict:
    with urllib.request.urlopen(NARRADOR, timeout=3) as r:
        return json.load(r)


# ---------------------------------------------------------------- bot
class Bot:
    def __init__(self, api=None, leer_estado=leer_narrador, leer_mercado=mercado.mercado_actual, cb=None):
        self.cb, self.px, self.fuente = cb, None, None   # coinbase v1
        self.api, self.leer_estado, self.leer_mercado = api, leer_estado, leer_mercado
        self.bloqueo = modelo.Bloqueo()
        self.seg, self.hechas = {}, set()
        self.m, self.m_t = None, 0
        self.p_up, self.t_stop, self.t_liq, self.t_saldo = None, 0, 0, 0
        self.zz = {}   # zigzag v1: ticker -> muestras y cruces del objetivo
        self.sube = {}   # subida v1: ticker -> muestras del precio medio UP de Polymarket
        self.ultimo, self.saldo, self.inicio = "", None, time.time()

    # -------- vuelta principal
    def vuelta(self, C: dict) -> None:
        ahora = ahora_ms()
        try:
            E = self.leer_estado()
        except Exception as e:  # noqa: BLE001
            self.ultimo = f"sin estado del Narrador: {str(e)[:80]}"
            return
        if not modelo.estado_fresco(E, ahora):
            self.ultimo = "estado del Narrador viejo: no opera"
            return
        if self.m is None or ahora >= self.m["fin_ms"] or ahora - self.m_t > 60000:
            try:
                self.m, self.m_t = self.leer_mercado(ahora), ahora
            except Exception as e:  # noqa: BLE001
                self.ultimo = f"sin mercado de Kalshi: {str(e)[:80]}"
                return
        if not self.m or not self.m.get("objetivo"):
            self.ultimo = "sin mercado abierto de Kalshi"
            return
        velas = [b for b in E.get("velas") or [] if b["t"] + 60000 <= ahora]
        m = self.m
        if self.ultimo.startswith(("sin ", "estado del")):
            self.ultimo = f"vigilando {m['ticker']}"
        V15 = (E.get("ventanas") or {}).get("15") or {}
        px, fuente = fuente_cb.elegir_precio(E["px"], self.cb.px() if self.cb else None, m["objetivo"], V15, m["fin_ms"])   # coinbase v1
        if fuente != self.fuente:
            log.info("precio de BTC: %s", fuente)
        self.px, self.fuente = px, fuente
        self.p_up = modelo.prob_up(px, m["objetivo"], velas, m["fin_ms"] - ahora)
        if m["ticker"] not in self.zz:   # zigzag v1: solo se recuerda la ventana actual
            self.zz = {m["ticker"]: {}}
        registrar_cruce(self.zz[m["ticker"]], ahora / 1000, px, m["objetivo"], C["zigzag_cada_seg"])
        if m["ticker"] not in self.sube:   # subida v1: solo se recuerda la ventana actual
            self.sube = {m["ticker"]: []}
        if V15.get("fin") and abs(V15["fin"] - m["fin_ms"]) < 1000:   # el pm es de la misma ventana
            registrar_lado(self.sube[m["ticker"]], ahora / 1000, V15.get("pm"))
        L = self.bloqueo.actualizar(m["ticker"], m["inicio_ms"], m["fin_ms"], self.p_up, modelo.impulso(velas)[2], ahora)
        if L and m["ticker"] not in self.hechas:
            self.entrar(C, m, L, E)
        self.vigilar_stop(C)
        if time.time() - self.t_liq > 30:
            self.liquidar()
            self.t_liq = time.time()

    # -------- entrada
    def _fila(self, C, m, L, E):
        V = (E.get("ventanas") or {}).get("15") or {}
        pm = V.get("pm") or {}
        return {"ts_et": datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S"), "modo": C["modo"], "ticker": m["ticker"], "lado": L["lado"],
                "p_kalshi": L["p"], "objetivo_kalshi": m["objetivo"], "objetivo_pm": round(V["objetivo"], 2) if V.get("objetivo") else "",
                "precio_pm": (pm.get("ask") if L["lado"] == "UP" else (round(1 - pm["bid"], 2) if pm.get("bid") is not None else "")) or ""}

    def anotar(self, fila: dict, nota: str, **x) -> None:
        fila = {**fila, **x, "nota": nota}
        filas = leer_ops()
        filas.append(fila)
        guardar_ops(filas)
        op = "OPERACIÓN" if fila.get("orden_id") else "SIN OPERAR"
        log.info("%s %s %s · %s", op, fila["ticker"], fila["lado"], nota)
        self.ultimo = f'{fila["ts_et"][11:16]} {op} {fila["lado"]} · {nota}'

    def terminar(self, ticker, fila, nota, **x):
        self.hechas.add(ticker)
        S = self.seg.pop(ticker, None)
        if S and S["n"] > 1 and not x.get("orden_id") and S["nota"]:
            nota = f"{nota} · {S['n']} revisiones, última: {S['nota']}"
        self.anotar(fila, nota, **x)

    def puede(self, C):
        if os.path.exists(PARAR):
            return "interruptor PARAR activo"
        filas = leer_ops()
        f = motivo_freno(resumen_freno(filas, C["modo"], C["freno_desde"]), C)
        if f:
            if not os.path.exists(PARAR):
                with open(PARAR, "w") as fh:
                    fh.write(datetime.now(ET).isoformat(timespec="seconds") + " " + f + "\n")
                log.warning("%s · se creó PARAR", f)
            return f
        real, abierto = pnl_dia(filas, C["modo"], hoy_et(), C["perdida_desde"])
        if real - abierto <= -abs(C["perdida_max_dia"]):
            return f"límite del día: realizado {real:+.2f}, en juego {abierto:.2f}"
        return None

    def entrar(self, C, m, L, E):
        t = m["ticker"]
        S = self.seg.setdefault(t, {"t": 0, "n": 0, "nota": "", "ordenes": 0, "fila": self._fila(C, m, L, E)})
        if time.time() - S["t"] < C["reintento_seg"]:
            return
        S["t"], S["n"] = time.time(), S["n"] + 1
        ahora = datetime.now(ET)
        if hora_bloqueada(C, ahora):
            return self.terminar(t, S["fila"], f"hora bloqueada ({ahora.hour:02d}:00 ET)")
        restan = (m["fin_ms"] - ahora_ms()) / 1000
        if restan < C["seg_min_restantes"]:
            return self.terminar(t, S["fila"], f"faltaban {restan:.0f} s (< {C['seg_min_restantes']})")
        motivo = self.puede(C)
        if motivo:
            return self.terminar(t, S["fila"], motivo)
        bloquear_c, S["comp"] = decidir_compresion(C, E.get("compresion"), ahora_ms())   # compresión v1
        if bloquear_c:
            return self.terminar(t, S["fila"], S["comp"])
        S["nota"] = self.intentar(C, m, L, S) or S["nota"]

    def intentar(self, C, m, L, S):
        t, lado = m["ticker"], L["lado"]
        try:
            lb = mercado.libro(t)
        except Exception as e:  # noqa: BLE001
            return f"libro de Kalshi falló: {str(e)[:60]}"
        oc = mercado.orden_compra(lado, lb, C["deslizamiento"])
        if oc is None:
            return "sin precio en el libro"
        side, lim, ask = oc
        if ask < C["precio_min"]:
            return f"precio {ask:.2f} < mínimo {C['precio_min']:.2f} (el mercado no confirma)"
        if ask > C["precio_max"]:
            return f"precio {ask:.2f} > máximo {C['precio_max']:.2f}"
        pc, n = p_calibrada_precio(C, ask) if C["usar_calibracion"] else (L["p"], 0)
        if pc is None:
            return f"calibración sin datos cerca de {ask:.2f} ({n} llamadas)"
        ventaja = pc - ask * (1 + C["comision_pct"])
        if ventaja < C["ventaja_min"]:
            return f"ventaja {ventaja * 100:+.1f} pts (calibrada {pc * 100:.1f}% vs {ask:.2f})"
        bloquear, zz = decidir_zigzag(C, cruces_recientes(self.zz.get(t, {}), time.time(), C["zigzag_seg"]))   # zigzag v1
        if bloquear:
            return zz
        bloquear_s, sb = decidir_subida(C, subida_lado(self.sube.get(t, []), time.time(), lado, C["subida_seg"]))   # subida v1
        if bloquear_s:
            return sb
        q = mercado.cantidad(C["usd_por_op"], ask)
        try:
            fl = mercado.flujo(t, m["inicio_ms"])
        except Exception:  # noqa: BLE001
            fl = {}
        base = {"ask": ask, "precio_lim": lim, "ventaja": round(ventaja, 4), "cantidad": q,
                "flujo_si_usd": fl.get("si_usd", ""), "flujo_no_usd": fl.get("no_usd", "")}
        llenado, prom, oid = self.comprar(C, t, side, lim, q, lado, lb, ask)
        S["ordenes"] += 1
        if llenado > 0:
            com = comision(llenado, prom)
            costo = round(llenado * prom + com, 4)
            self.terminar(t, S["fila"], f"llenada {llenado:g} a {prom:.2f} · calibrada {pc * 100:.1f}% (n={n}) vs {ask:.2f}" + (f" · {zz}" if zz else "") + (f" · {sb}" if sb else "") + (f" · {S['comp']}" if S.get("comp") else ""),
                          orden_id=oid, llenado=llenado, precio_prom=prom, costo=costo, comision=com, **base)
            return None
        nota = f"IOC sin llenar a {lim:.2f} (precio del lado {ask:.2f})"
        if S["ordenes"] >= C["max_ordenes_ventana"]:
            self.terminar(t, S["fila"], nota + f" · {S['ordenes']} intentos", orden_id=oid, llenado=0, **base)
        else:
            self.anotar(S["fila"], nota, orden_id=oid, llenado=0, **base)
        return nota

    def comprar(self, C, t, side, lim, q, lado, lb, ask):
        """(llenado, precio_promedio_del_lado, orden_id)."""
        if C["modo"] != "real":
            hay = lb.get("yes_ask_n" if lado == "UP" else "no_ask_n") or 0
            return (float(q), ask, "papel-" + uuid.uuid4().hex[:10]) if hay >= q else (0.0, None, "papel-sin-profundidad")
        return self._orden(t, side, lim, q, reduce_only=False)

    def _orden(self, t, side, lim, q, reduce_only):
        cuerpo = {"ticker": t, "client_order_id": "kb-" + uuid.uuid4().hex[:20], "side": side, "count": f"{q:.2f}",
                  "price": f"{lim:.4f}", "time_in_force": "immediate_or_cancel", "self_trade_prevention_type": "taker_at_cross"}
        if reduce_only:
            cuerpo["reduce_only"] = True
        st, d = self.api.pedir("POST", "/portfolio/events/orders", cuerpo)
        if st not in (200, 201):
            log.warning("orden rechazada %s: %s", st, str(d)[:200])
            return 0.0, None, f"rechazada-{st}"
        q_ok = num(d.get("fill_count")) or 0.0
        avg = num(d.get("average_fill_price"))
        px_lado = None if avg is None else (avg if side == "bid" else round(1 - avg, 4))   # precio en SÍ → precio del lado
        if reduce_only:
            px_lado = None if avg is None else (avg if side == "ask" else round(1 - avg, 4))  # vender SÍ / vender NO
        return q_ok, px_lado, d.get("order_id", "")

    # -------- stop
    def vigilar_stop(self, C):
        if C["stop_modo"] not in ("sombra", "real") or time.time() - self.t_stop < C["stop_cada_seg"] or self.p_up is None:
            return
        self.t_stop = time.time()
        filas = leer_ops()
        A = [r for r in abiertas(filas, C["modo"]) if self.m and r["ticker"] == self.m["ticker"]]
        if not A:
            return
        try:
            S = json.load(open(STOP_F))
        except (OSError, ValueError):
            S = {}
        cambio = False
        for r in A:
            st = S.setdefault(r["ticker"], {"ts_et": r["ts_et"], "lado": r["lado"], "cruces": {}, "min_px": None})
            if (st.get("venta") or {}).get("cerrada"):
                continue
            q, costo = float(r["llenado"]) - (num(r.get("venta_q")) or 0), float(r["costo"])
            quedan = (self.m["fin_ms"] - ahora_ms()) / 1000
            try:
                lb = mercado.libro(r["ticker"])
            except Exception:  # noqa: BLE001
                continue
            ov = mercado.orden_venta(r["lado"], lb, C["stop_desliz"])
            px = ov[2] if ov else None
            p_lado = self.p_up if r["lado"] == "UP" else 1 - self.p_up
            try:
                anotar_camino(r, quedan, p_lado, lb, q)
            except OSError as e:
                log.warning("no pude anotar el camino: %s", e)
            if px is not None and (st["min_px"] is None or px < st["min_px"]):
                st["min_px"], st["min_ts"] = px, datetime.now(ET).strftime("%H:%M:%S")
            motivo = decidir_stop(C, q, costo, px, p_lado, quedan)
            oc = mercado.orden_cobro(r["lado"], lb, C["cobrar_px"]) if C["cobrar_px"] > 0 else None
            cobro = decidir_cobro(C, oc[2] if oc else None, quedan)
            if cobro:
                motivo, ov = cobro, oc
            if motivo and "motivo" not in st:
                st["motivo"], st["motivo_ts"], st["motivo_px"] = motivo, datetime.now(ET).strftime("%H:%M:%S"), px
                log.info("%s %s %s %s: %s · se vende a %s", "COBRO" if motivo.startswith("cobro") else "STOP", "REAL" if C["stop_modo"] == "real" else "SOMBRA", r["ticker"], r["lado"], motivo, px)
                cambio = True
            if motivo and C["stop_modo"] == "real" and ov:
                cambio |= self.vender(C, r, st, q, ov, lb, motivo, filas)
        if cambio:
            with open(STOP_F + ".tmp", "w") as f:
                json.dump(S, f)
            os.replace(STOP_F + ".tmp", STOP_F)

    def vender(self, C, r, st, q, ov, lb, motivo, filas) -> bool:
        side, lim, px = ov
        etq = "COBRO" if motivo.startswith("cobro") else "STOP"
        if C["modo"] != "real":
            hay = lb.get("yes_bid_n" if r["lado"] == "UP" else "no_bid_n") or 0
            vq, vpx = (q, px) if hay >= q else (0.0, None)
        else:
            vq, vpx, _ = self._orden(r["ticker"], side, lim, q, reduce_only=True)
        v = st.setdefault("venta", {"motivo": motivo, "intentos": 0, "vendidas": 0.0, "ingreso": 0.0})
        v["intentos"] += 1
        if vq > 0:
            ing = round(vq * vpx - comision(vq, vpx), 4)
            v["vendidas"] += vq
            v["ingreso"] = round(v["ingreso"] + ing, 4)
            v["cerrada"] = v["vendidas"] >= float(r["llenado"]) - 1e-9
            for x in filas:
                if x["ts_et"] == r["ts_et"] and x["ticker"] == r["ticker"] and x.get("orden_id") == r.get("orden_id"):
                    x["venta_q"], x["venta_ingreso"] = v["vendidas"], v["ingreso"]
                    x["nota"] = f'{x["nota"]} · {etq} vendió {v["vendidas"]:g} por {v["ingreso"]:.2f} ({motivo})'
            guardar_ops(filas)
            log.info("VENDIDA POR %s %s %s: %g a %.3f (%s)", etq, r["ticker"], r["lado"], vq, vpx, motivo)
            self.ultimo = f"VENDIDA POR {etq} {r['lado']} {vq:g} a {vpx:.3f}"
        else:   # camino v1: el intento que no se llena también queda registrado
            v.setdefault("sin_llenar", []).append({"ts": datetime.now(ET).strftime("%H:%M:%S"), "limite": lim, "visto": px, "q": q})
            log.info("%s SIN LLENAR %s %s: 0 de %g (límite %.3f en SÍ, precio visto del lado %s) · %s",
                     etq, r["ticker"], r["lado"], q, lim, px, motivo)
        return True

    # -------- liquidación
    def liquidar(self):
        filas = leer_ops()
        cambio = False
        for r in filas:
            if (num(r.get("llenado")) or 0) <= 0 or r.get("pnl") not in ("", None):
                continue
            if self.m and r["ticker"] == self.m["ticker"]:
                continue                                    # ventana aún abierta
            try:
                res = mercado.resultado(r["ticker"])
            except Exception:  # noqa: BLE001
                continue
            if res is None:
                continue
            gano = (res == "yes") == (r["lado"] == "UP")
            r["settlement"] = 1.0 if res == "yes" else 0.0
            r["pnl"] = pnl_final(float(r["llenado"]), float(r["costo"]), num(r.get("venta_q")) or 0, num(r.get("venta_ingreso")) or 0, gano)
            log.info("RESULTADO %s %s: %s · PnL %+.2f", r["ticker"], r["lado"], "GANADA" if gano else "PERDIDA", float(r["pnl"]))
            cambio = True
        if cambio:
            guardar_ops(filas)

    # -------- latido
    def latido(self, C):
        if C["modo"] == "real" and self.api and time.time() - self.t_saldo > 60:
            st, d = self.api.pedir("GET", "/portfolio/subaccounts/balances")   # shard v1: saldo del shard del mercado, no el total
            sh = (self.m or {}).get("shard")
            self.shard = SHARD_DEFECTO if sh is None else int(sh)
            if st == 200:
                por = saldos_por_shard(d)
                self.saldo, self.saldo_total = por.get(self.shard, 0.0), round(sum(por.values()), 2)
            else:
                self.saldo = self.saldo_total = {"error": st}
            self.t_saldo = time.time()
        filas = leer_ops()
        real, abierto = pnl_dia(filas, C["modo"], hoy_et(), C["perdida_desde"])
        d = {"ts": ahora_ms(), "inicio": int(self.inicio * 1000), "modo": C["modo"], "stop_modo": C["stop_modo"], "parado": os.path.exists(PARAR),
             "ticker": (self.m or {}).get("ticker"), "objetivo": (self.m or {}).get("objetivo"), "p_up": round(self.p_up, 4) if self.p_up is not None else None,
             "px": self.px, "fuente": self.fuente,
             "pnl_hoy": real, "en_juego": abierto, "saldo": self.saldo, "saldo_total": getattr(self, "saldo_total", None), "shard": getattr(self, "shard", SHARD_DEFECTO), "ultimo": self.ultimo, "freno": resumen_freno(filas, C["modo"], C["freno_desde"])}
        dias = resumen_dias(filas, C["modo"], C["capital"])
        hoy = hoy_et()
        d["hoy"] = next((x for x in dias if x["dia"] == hoy), {"dia": hoy, "operaciones": 0, "ganadas": 0, "perdidas": 0, "acierto": None, "pnl": 0.0, "pct": 0.0})
        d["dias"], d["capital"] = dias[-60:], C["capital"]
        if dias != getattr(self, "_dias", None):
            guardar_diario(dias, DIARIO)
            self._dias = dias
        with open(LATIDO + ".tmp", "w") as f:
            json.dump(d, f)
        os.replace(LATIDO + ".tmp", LATIDO)


def main():
    os.makedirs(DATOS, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(os.path.join(DATOS, "kalshi.log"))])
    C = cfg()
    api = None
    if C["modo"] == "real":
        from kalshi_api import Kalshi
        api = Kalshi()
        st, d = api.pedir("GET", "/portfolio/balance")
        if st != 200:
            raise SystemExit(f"La clave de Kalshi no funciona ({st}): revisa con probar_clave.py")
        log.info("Saldo en Kalshi: $%.2f", d.get("balance", 0) / 100)
        st, d = api.pedir("GET", "/portfolio/subaccounts/balances")   # shard v1
        if st == 200:
            por = saldos_por_shard(d)
            log.info("Saldo por shard: %s · el bot usa el shard %d ($%.2f)", por, SHARD_DEFECTO, por.get(SHARD_DEFECTO, 0.0))
    b = Bot(api=api, cb=fuente_cb.Coinbase().iniciar())
    log.info("Bot Kalshi iniciado · modo %s · $%s/op · stop %s · precio %.2f–%.2f", C["modo"].upper(), C["usd_por_op"], C["stop_modo"], C["precio_min"], C["precio_max"])
    avisado = False
    while True:
        try:
            C = cfg()
            if C["modo"] == "real" and api is None:   # sigue en papel hasta reiniciar con la clave (avisa una sola vez)
                if not avisado:
                    log.warning("modo real pedido: reinicia con correr.sh bot_kalshi.py para cargar la clave; mientras tanto sigue en papel")
                    avisado = True
                C["modo"] = "papel"
            b.vuelta(C)
            b.latido(C)
        except Exception as e:  # noqa: BLE001
            log.warning("error en la vuelta: %s", str(e)[:200])
        time.sleep(1)


if __name__ == "__main__":
    main()
