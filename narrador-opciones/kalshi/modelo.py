"""kalshi v1 — p de que BTC cierre arriba del objetivo de Kalshi y regla de bloqueo.

Mismo modelo v2 del Narrador (sombra.py): σ EWMA λ 0.94 de 60 velas de 1 min y cierre = promedio del último minuto
(Kalshi también liquida con el promedio de 60 s del BRTI). Solo cambia el objetivo: el `floor_strike` de Kalshi.
"""
import math

SIGMA_MIN = 0.0004
EW_LAMBDA, EW_N = 0.94, 60
LOCK, LOCK_AFTER = 0.80, 0.35
MOM5_MAX, MOM15_MAX = 0.5, 0.6
ESTADO_MAX_MS = 10_000


def phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def sigma1(velas: list) -> float:
    c = [b["c"] for b in velas[-(EW_N + 1):]]
    lr = [math.log(c[i + 1] / c[i]) for i in range(len(c) - 1) if c[i] > 0]
    if len(lr) < 5:
        return SIGMA_MIN
    s2 = wt = 0.0
    for i, x in enumerate(reversed(lr)):
        s2 += (EW_LAMBDA ** i) * x * x
        wt += EW_LAMBDA ** i
    return max(math.sqrt(s2 / wt), SIGMA_MIN)


def minutos_efectivos(ms_restantes: float) -> float:
    """El cierre es el promedio del último minuto: su varianza equivale a (minutos − 2/3); dentro del último minuto ≈ min³/3."""
    m = ms_restantes / 60000
    return max(0.002, m - 2 / 3 if m >= 1 else m ** 3 / 3)


def prob_up(px: float, objetivo: float, velas: list, ms_restantes: float) -> float:
    return phi(math.log(px / objetivo) / (sigma1(velas) * math.sqrt(minutos_efectivos(ms_restantes))))


def impulso(velas: list) -> tuple:
    c = [b["c"] for b in velas[-15:]]
    if len(c) < 15 or min(c) <= 0:
        return 0.0, 0.0, False
    s = sigma1(velas)
    m5 = math.log(c[-1] / c[-5]) / (s * math.sqrt(5))
    m15 = math.log(c[-1] / c[-15]) / (s * math.sqrt(15))
    return m5, m15, abs(m5) >= MOM5_MAX or abs(m15) >= MOM15_MAX


def estado_fresco(estado: dict, ahora_ms: float) -> bool:
    return ahora_ms - (estado or {}).get("ts", 0) <= ESTADO_MAX_MS


class Bloqueo:
    """Bloquea UP o DOWN cuando un lado llega a 0.80 después del 35 % de la ventana y no hay impulso; no cambia después."""

    def __init__(self):
        self.locks: dict = {}

    def actualizar(self, ticker: str, inicio_ms: float, fin_ms: float, p_up: float, impulso_fuerte: bool, ahora_ms: float):
        if ticker in self.locks:
            return self.locks[ticker]
        if fin_ms <= inicio_ms or (ahora_ms - inicio_ms) / (fin_ms - inicio_ms) < LOCK_AFTER or impulso_fuerte:
            return None
        lado, p = ("UP", p_up) if p_up >= 0.5 else ("DOWN", 1 - p_up)
        if p < LOCK:
            return None
        self.locks[ticker] = {"lado": lado, "p": round(p, 4), "t": int(ahora_ms)}
        if len(self.locks) > 200:
            for k in list(self.locks)[:100]:
                del self.locks[k]
        return self.locks[ticker]
