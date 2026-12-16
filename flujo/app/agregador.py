"""flujo v1 — agregador de operaciones con lado (Webull get_stock_tick). Lógica pura, sin E/S.

Por minuto: compra / venta / neutro (acciones), delta y volumen por nivel de precio.
Eventos: GRANDE, RAFAGA (10 s), ABSORCION y DESEQUILIBRIO (al cerrar cada minuto).
"""
from __future__ import annotations

MIN = 60_000
VENTANA = 10_000
DOS_DIAS = 2 * 24 * 3600 * 1000
MEMORIA_VISTOS = 15 * MIN         # Webull devuelve las últimas 1,000: basta recordar 15 min para deduplicar
LOTE_LLENO = 1000                 # count máximo de get_stock_tick


def lado(side: str, extra: dict | None = None) -> int:
    """B = compra agresiva (+1), S = venta agresiva (−1); N y los lados sin confirmar (G, L) cuentan como neutro."""
    if side == "B":
        return 1
    if side == "S":
        return -1
    return int((extra or {}).get(side, 0))


def paso(precio: float) -> float:
    if precio < 50:
        return 0.01
    if precio < 200:
        return 0.05
    return 0.25 if precio >= 1000 else 0.10


def nivel(precio: float) -> float:
    p = paso(precio)
    return round(round(precio / p) * p, 2)


class Agregador:
    def __init__(self, tk: str, umbral_grande_usd: float, extra_lados: dict | None = None,
                 k_rafaga: float = 4.0, k_absorcion: float = 3.0, k_deseq: float = 3.0):
        self.tk = tk
        self.umbral = umbral_grande_usd
        self.extra = extra_lados or {}
        self.k_rafaga, self.k_absorcion, self.k_deseq = k_rafaga, k_absorcion, k_deseq
        self.vistos: dict[str, list[int]] = {}   # clave -> [ms, veces vista en un mismo lote]
        self.min: dict[int, dict] = {}            # inicio del minuto -> datos
        self.ven: dict[int, list[int]] = {}       # inicio de la ventana de 10 s -> [compra, venta]
        self.ev: list[dict] = []
        self.lotes = 0
        self.ultimo = 0                           # ms de la operación más nueva
        self.min_hecho: set[int] = set()
        self.ven_hecha: set[int] = set()

    # ------------------------------------------------------------------ entrada
    def agregar(self, ticks: list[dict]) -> int:
        nuevos, en_lote = [], {}
        for x in ticks:
            try:
                t, p, v, s = int(x["time"]), float(x["price"]), float(x["volume"]), str(x.get("side", "N"))
            except (KeyError, TypeError, ValueError):
                continue
            k = f"{t}|{p}|{v}|{s}"
            en_lote[k] = en_lote.get(k, 0) + 1           # operaciones idénticas (misma hora, precio, volumen y lado) cuentan aparte
            visto = self.vistos.setdefault(k, [t, 0])
            if en_lote[k] <= visto[1]:
                continue
            visto[1] += 1
            nuevos.append((t, p, v, lado(s, self.extra)))
        if self.lotes and len(ticks) >= LOTE_LLENO and len(nuevos) == len(ticks):
            viejo = min(t for t, *_ in nuevos)
            self._minuto(viejo)["hueco"] = True
        self.lotes += 1
        for t, p, v, ld in sorted(nuevos):
            self._sumar(t, p, v, ld)
        if nuevos:
            self.ultimo = max(self.ultimo, max(t for t, *_ in nuevos))
            self._cerrar()
            self._recortar()
        return len(nuevos)

    def _minuto(self, t: int) -> dict:
        m = t - t % MIN
        if m not in self.min:
            self.min[m] = {"compra": 0.0, "venta": 0.0, "neutro": 0.0, "hueco": False, "niveles": {}, "abre": None, "cierra": None}
        return self.min[m]

    def _sumar(self, t: int, p: float, v: float, ld: int) -> None:
        d = self._minuto(t)
        if d["abre"] is None:
            d["abre"] = p
        d["cierra"] = p
        if ld == 0:
            d["neutro"] += v
        else:
            d["compra" if ld > 0 else "venta"] += v
            nv = d["niveles"].setdefault(nivel(p), [0.0, 0.0])
            nv[0 if ld > 0 else 1] += v
            w = t - t % VENTANA
            par = self.ven.setdefault(w, [0.0, 0.0, p])
            par[0 if ld > 0 else 1] += v
            par[2] = p
        if p * v >= self.umbral:
            self.ev.append({"t": t, "tipo": "GRANDE", "precio": p, "lado": ld, "valor": round(p * v, 2)})

    # ------------------------------------------------------------------ eventos al cerrar ventanas y minutos
    def _cerrar(self) -> None:
        w_act = self.ultimo - self.ultimo % VENTANA
        primera_w = min(self.ven) if self.ven else w_act
        for w in sorted(x for x in self.ven if x < w_act and x not in self.ven_hecha):
            self.ven_hecha.add(w)
            desde = max(primera_w, w - 180 * VENTANA)
            n = (w - desde) // VENTANA
            if n < 30:
                continue
            media = sum(sum(self.ven.get(desde + i * VENTANA, [0, 0])[:2]) for i in range(n)) / n
            c, v, p = self.ven[w]
            for ld, vol in ((1, c), (-1, v)):
                if media > 0 and vol >= self.k_rafaga * media:
                    self.ev.append({"t": w, "tipo": "RAFAGA", "precio": p, "lado": ld, "valor": vol})
        m_act = self.ultimo - self.ultimo % MIN
        primer_m = min(self.min) if self.min else m_act
        for m in sorted(x for x in self.min if x < m_act and x not in self.min_hecho):
            self.min_hecho.add(m)
            self._absorcion(m, primer_m)
            self._desequilibrio(m)

    def _absorcion(self, m: int, primer_m: int) -> None:
        desde = max(primer_m, m - 30 * MIN)
        n = (m - desde) // MIN
        if n < 5:
            return
        media = sum(abs(self.min[x]["compra"] - self.min[x]["venta"]) for x in range(desde, m, MIN) if x in self.min) / n
        d = self.min[m]
        delta = d["compra"] - d["venta"]
        if media <= 0 or abs(delta) < self.k_absorcion * media or d["abre"] is None:
            return
        avance = (d["cierra"] - d["abre"]) * (1 if delta > 0 else -1)
        if avance < 2 * paso(d["abre"]):
            self.ev.append({"t": m, "tipo": "ABSORCION", "precio": d["cierra"], "lado": 1 if delta > 0 else -1, "valor": delta})

    def _desequilibrio(self, m: int) -> None:
        nv = self.min[m]["niveles"]
        if not nv:
            return
        precios = sorted(nv)
        racha, ld_r = [], 0
        def cerrar_racha():
            if len(racha) >= 3:
                self.ev.append({"t": m, "tipo": "DESEQUILIBRIO", "precio": racha[0], "lado": ld_r, "valor": len(racha)})
        for i, p in enumerate(precios):
            c, v = nv[p]
            ld = 1 if c > 0 and c >= self.k_deseq * v else -1 if v > 0 and v >= self.k_deseq * c else 0
            seguido = racha and abs(p - racha[-1] - paso(p)) < 1e-9
            if ld and ld == ld_r and seguido:
                racha.append(p)
                continue
            cerrar_racha()
            racha, ld_r = ([p], ld) if ld else ([], 0)
        cerrar_racha()

    def _recortar(self) -> None:
        lim = self.ultimo - MEMORIA_VISTOS
        if len(self.vistos) > 20000:
            self.vistos = {k: tc for k, tc in self.vistos.items() if tc[0] >= lim}
        viejo = self.ultimo - DOS_DIAS
        for m in [x for x in self.min if x < viejo]:
            del self.min[m]
            self.min_hecho.discard(m)
        for w in [x for x in self.ven if x < viejo]:
            del self.ven[w]
            self.ven_hecha.discard(w)
        self.ev = [e for e in self.ev if e["t"] >= viejo]

    # ------------------------------------------------------------------ salida
    def velas(self, desde_ms: int) -> list[dict]:
        out = []
        for m in sorted(x for x in self.min if x >= desde_ms):
            d = self.min[m]
            out.append({"t": m, "compra": d["compra"], "venta": d["venta"], "neutro": d["neutro"],
                        "delta": d["compra"] - d["venta"], "hueco": d["hueco"],
                        "niveles": {p: list(cv) for p, cv in sorted(d["niveles"].items())}})
        return out

    def eventos(self, desde_ms: int) -> list[dict]:
        return sorted((dict(e) for e in self.ev if e["t"] >= desde_ms), key=lambda e: (e["t"], e["tipo"]))
