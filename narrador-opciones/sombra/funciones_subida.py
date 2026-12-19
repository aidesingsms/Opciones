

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
