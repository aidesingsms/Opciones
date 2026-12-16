#!/usr/bin/env python3
"""kalshi-panel v1 — pm-sombra (sombra.py) sirve el panel del bot de Kalshi:
  GET  /oficina/narrador/kalshi/        página (kalshi/kalshi.html, se lee fresca)
  GET  /oficina/narrador/kalshi/api     estado, operaciones, stop, log y comparación con Polymarket (solo lectura)
  POST /oficina/narrador/kalshi/api/parar | reanudar   crea / borra kalshi/PARAR (la oficina valida login y PIN)
Reemplazo exacto e idempotente con respaldo. Uso: python3 parche_panel_kalshi.py [/opt/polymarket/sombra.py]
"""
import ast, shutil, sys, time

RUTA = sys.argv[1] if len(sys.argv) > 1 else "/opt/polymarket/sombra.py"
MARCA = "# kalshi-panel v1"


def reemplazar(t, a, b):
    if t.count(a) != 1:
        sys.exit(f"ABORTO: el texto de referencia aparece {t.count(a)} veces: {a.strip()[:70]}")
    return t.replace(a, b)


FUNC = '''# kalshi-panel v1: datos del bot de Kalshi para su panel (solo lectura)
KALSHI_DIR = os.path.join(BASE, "kalshi")
KALSHI_PAGINA = os.path.join(KALSHI_DIR, "kalshi.html")
KALSHI_PARAR = os.path.join(KALSHI_DIR, "PARAR")


def kalshi_datos():
    D = os.path.join(KALSHI_DIR, "datos")
    out = {"ok": True, "ts": int(time.time() * 1000), "parado": os.path.exists(KALSHI_PARAR)}
    try:
        with open(os.path.join(D, "kalshi_estado.json")) as f:
            out["estado"] = json.load(f)
    except (OSError, ValueError):
        out["estado"] = None
    try:
        with open(os.path.join(D, "kalshi_operaciones.csv"), newline="") as f:
            out["ops"] = list(csv.DictReader(f))[-60:]
    except OSError:
        out["ops"] = []
    try:
        with open(os.path.join(D, "kalshi_stop.json")) as f:
            out["stop"] = json.load(f)
    except (OSError, ValueError):
        out["stop"] = {}
    try:
        with open(os.path.join(D, "kalshi.log"), encoding="utf-8", errors="replace") as f:
            out["log"] = f.readlines()[-30:]
    except OSError:
        out["log"] = []
    try:
        with _estado_lock:
            b = _estado.get("BTC")
        E = json.loads(b) if b else {}
        V = (E.get("ventanas") or {}).get("15") or {}
        out["pm"] = {"objetivo": V.get("objetivo"), "p_up": V.get("p_up"), "lock": V.get("lock"), "pm": V.get("pm"), "px": E.get("px"), "slug": V.get("slug")}
    except Exception:  # noqa: BLE001
        out["pm"] = None
    return out


'''


def main():
    s = open(RUTA, encoding="utf-8").read()
    if MARCA in s:
        print("sombra.py: sin cambios (ya tiene kalshi-panel v1)")
        return
    s = reemplazar(s, "class Web(BaseHTTPRequestHandler):", FUNC + "class Web(BaseHTTPRequestHandler):")
    a = '''        if ruta == "/oficina/narrador/bot/api":'''
    s = reemplazar(s, a, '''        if ruta in ("/oficina/narrador/kalshi", "/oficina/narrador/kalshi/", "/oficina/narrador/kalshi/index.html"):   # kalshi-panel v1
            try:
                with open(KALSHI_PAGINA, "rb") as f:
                    return self._enviar(200, f.read(), "text/html; charset=utf-8")
            except OSError:
                return self._enviar(500, b"falta kalshi.html", "text/plain")
        if ruta == "/oficina/narrador/kalshi/api":
            return self._enviar(200, json.dumps(kalshi_datos(), default=str).encode(), "application/json; charset=utf-8")
''' + a)
    a = '''        if ruta == "/oficina/narrador/bot/api/parar":'''
    s = reemplazar(s, a, '''        if ruta in ("/oficina/narrador/kalshi/api/parar", "/oficina/narrador/kalshi/api/reanudar"):   # kalshi-panel v1
            if ruta.endswith("/parar"):
                with open(KALSHI_PARAR, "w") as f:
                    f.write(datetime.now(ET).isoformat(timespec="seconds") + " desde el panel\\n")
            else:
                try:
                    os.remove(KALSHI_PARAR)
                except OSError:
                    pass
            log.info("Bot Kalshi %s desde el panel", "PARADO" if ruta.endswith("/parar") else "REANUDADO")
            return self._enviar(200, json.dumps({"ok": True, "parado": ruta.endswith("/parar")}).encode(), "application/json")
''' + a)
    ast.parse(s)
    shutil.copy2(RUTA, RUTA + ".bak-kalshipanel-" + time.strftime("%Y%m%d-%H%M%S"))
    open(RUTA, "w", encoding="utf-8").write(s)
    print("sombra.py: panel de Kalshi agregado")


if __name__ == "__main__":
    main()
