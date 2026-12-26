"""seguimiento-btc v1: se ejecuta EN el servidor narrador (ssh narrador python3 - < este archivo). Solo lee.
Devuelve un JSON con el estado del bot de Polymarket y el acierto de las señales BTC del Narrador."""
import csv
import json
import os
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
BASE = "/opt/polymarket"
DATOS = f"{BASE}/datos"
V6_DESDE = "2026-12-13 08:52:00"        # ET: arranque del bot v6 con $5
IMPULSO_DESDE = "2026-12-12 17:10"      # UTC: primera ventana completa con el filtro de impulso


def leer_csv(ruta):
    with open(ruta, newline="") as f:
        return list(csv.DictReader(f))


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def fecha_et(inicio_utc):
    t = datetime.strptime(inicio_utc, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    return t.astimezone(ET).strftime("%Y-%m-%d")


def estado_bot():
    procs = subprocess.run(["pgrep", "-fc", "venv/bin/python bot/bot_pm.py"], capture_output=True, text=True).stdout.strip()
    with open(f"{DATOS}/bot_estado.json") as f:
        lat = json.load(f)
    ops = [r for r in leer_csv(f"{DATOS}/bot_operaciones.csv") if r["modo"] == "real" and r["ts_et"] >= V6_DESDE]
    enviadas = [r for r in ops if r.get("orden_id")]
    llenas = [r for r in enviadas if (num(r.get("llenado")) or 0) > 0]
    con_res = [r for r in llenas if r.get("pnl") not in ("", None)]
    bloqueo = {}   # slug -> hora del bloqueo (epoch) según la sombra
    for r in leer_csv(f"{DATOS}/sombra.csv"):
        if r.get("slug") and r.get("seg_al_bloquear"):
            ini = datetime.strptime(r["inicio_utc"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp()
            bloqueo[r["slug"]] = ini + float(r["seg_al_bloquear"])
    def tardia(r):   # la orden salió más de 15 s después del bloqueo: la encontró un reintento de v6
        t = datetime.strptime(r["ts_et"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET).timestamp()
        return r["slug"] in bloqueo and t - bloqueo[r["slug"]] > 15
    reintentos = sum(1 for r in llenas if tardia(r))
    return {
        "procesos": int(procs or 0),
        "latido_seg": round(time.time() - lat["ts"] / 1000),
        "parar": os.path.exists(f"{BASE}/PARAR"),
        "saldo": num((lat.get("saldo") or {}).get("cash")),
        "pnl_hoy": lat.get("pnl_hoy"),
        "limite_dia": lat.get("limite_alcanzado"),
        "cfg": {k: leer_toml(f"{BASE}/bot/bot.toml").get(k) for k in ("usd_por_op", "freno_acierto", "freno_n", "freno_perdida", "perdida_max_dia")},   # reporte v2
        "desde_reinicio": lat.get("v5"),   # reporte v2: contadores desde freno_desde
        "v6": {"llamadas": len(ops), "enviadas": len(enviadas), "llenadas": len(llenas), "con_resultado": len(con_res),
               "ganadas": sum(1 for r in con_res if float(r["pnl"]) > 0),
               "pnl": round(sum(float(r["pnl"]) for r in con_res), 2), "con_reintento": reintentos},
        "llenadas": [{"ts": r["ts_et"], "lado": r["lado"], "precio": num(r["precio_prom"]), "costo": num(r["costo"]),
                      "pnl": num(r["pnl"]), "slug": r["slug"], "stop": "STOP vendió" in (r.get("nota") or "")} for r in llenas][-30:],
    }


def leer_toml(ruta):
    """reporte v2: configuración real de un bot (los dos releen su toml en vivo)."""
    try:
        import tomllib
        with open(ruta, "rb") as f:
            return tomllib.load(f)
    except (OSError, ValueError, ImportError):
        return {}


def tope_kalshi(K):
    """limite-kalshi v2: perdida_max_dia de kalshi.toml (el bot la relee cada segundo); 10 si no se puede leer."""
    try:
        import tomllib
        with open(f"{K}/kalshi.toml", "rb") as f:
            return abs(float(tomllib.load(f).get("perdida_max_dia", 10)))
    except (OSError, ValueError, ImportError):
        return 10.0


def estado_kalshi():
    """kalshi v1: bot de Kalshi (papel o real) — latido, límites y operaciones llenadas."""
    K = f"{BASE}/kalshi"
    if not os.path.exists(f"{K}/datos/kalshi_estado.json"):
        return {"instalado": False}
    procs = subprocess.run(["pgrep", "-fc", "python bot_kalshi.py"], capture_output=True, text=True).stdout.strip()
    with open(f"{K}/datos/kalshi_estado.json") as f:
        lat = json.load(f)
    try:
        ops = leer_csv(f"{K}/datos/kalshi_operaciones.csv")
    except FileNotFoundError:
        ops = []
    llenas = [r for r in ops if r.get("modo") == lat.get("modo") and (num(r.get("llenado")) or 0) > 0]
    res = [r for r in llenas if r.get("pnl") not in ("", None)]
    return {"instalado": True, "procesos": int(procs or 0), "latido_seg": round(time.time() - lat["ts"] / 1000), "modo": lat.get("modo"),
            "parar": os.path.exists(f"{K}/PARAR"), "pnl_hoy": lat.get("pnl_hoy"), "saldo": lat.get("saldo"),
            "cfg": {k: leer_toml(f"{K}/kalshi.toml").get(k) for k in ("usd_por_op", "freno_acierto", "freno_perdida", "perdida_max_dia", "capital")},   # reporte v2
            "hoy": lat.get("hoy"), "desde_cambio": lat.get("freno"),
            "limite_dia": (lat.get("pnl_hoy") or 0) - (lat.get("en_juego") or 0) <= -tope_kalshi(K),   # limite-kalshi v2: tope real del toml
            "llenadas_n": len(llenas), "con_resultado": len(res), "ganadas": sum(1 for r in res if float(r["pnl"]) > 0),
            "pnl": round(sum(float(r["pnl"]) for r in res), 2),
            "sin_orden": len([r for r in ops if r.get("modo") == lat.get("modo") and not r.get("orden_id")]),
            "llenadas": [{"ts": r["ts_et"], "lado": r["lado"], "precio": num(r["precio_prom"]), "pnl": num(r["pnl"]), "ticker": r["ticker"],
                          "stop": "STOP vendió" in (r.get("nota") or "")} for r in llenas][-30:]}


def estado_flujo() -> dict:
    """flujo v1: minutos desde que pm-flujo guardó datos por última vez (hora del archivo más nuevo; solo escribe si hay datos)."""
    carpeta = f"{DATOS}/flujo"
    sin_datos = {}
    for tipo in ("trades", "gex"):
        horas = [os.path.getmtime(f"{carpeta}/{n}") for n in os.listdir(carpeta) if n.startswith(f"{tipo}-")]
        sin_datos[tipo] = round((time.time() - max(horas)) / 60, 1) if horas else None
    return sin_datos


def acierto(filas):
    n = len(filas)
    w = sum(1 for r in filas if r["resultado"] == "W")
    return {"n": n, "w": w, "pct": round(100 * w / n, 1) if n else None}


def senales():
    R = [r for r in leer_csv(f"{DATOS}/sombra.csv") if r.get("activo", "BTC") == "BTC"]
    llam = [r for r in R if r["llamada"] and r["resultado"] in ("W", "L")]
    hoy = datetime.now(ET).strftime("%Y-%m-%d")
    out = {}
    for w in ("5m", "15m"):
        L = [r for r in llam if r["ventana"] == w]
        V = [r for r in R if r["ventana"] == w and r["inicio_utc"] >= IMPULSO_DESDE]
        esperas = [r for r in V if r.get("espera_impulso")]
        sin_senal = [r for r in esperas if not r["llamada"]]
        # sin señal por el filtro: ¿habría ganado la llamada que se frenó? (cierre de Crypto.com vs objetivo)
        habria = sum(1 for r in sin_senal if (num(r["cierre"]) >= num(r["objetivo"])) == (r["espera_impulso"] == "UP"))
        out[w] = {"hoy": acierto([r for r in L if fecha_et(r["inicio_utc"]) == hoy]),
                  "antes_filtro": acierto([r for r in L if r["inicio_utc"] < IMPULSO_DESDE]),
                  "con_filtro": acierto([r for r in L if r["inicio_utc"] >= IMPULSO_DESDE]),
                  "ventanas_con_filtro": len(V), "sin_senal": sum(1 for r in V if not r["llamada"]),
                  "esperas": len(esperas), "espero_y_bloqueo": acierto([r for r in esperas if r["llamada"]]),
                  "frenadas_sin_senal": len(sin_senal), "frenadas_habrian_ganado": habria}
    return out


def sombra_viva():
    try:
        with urllib.request.urlopen("http://127.0.0.1:8500/oficina/narrador/api/estado?activo=BTC", timeout=5) as r:
            d = json.load(r)
        return round(time.time() - d["ts"] / 1000)
    except Exception as e:  # el seguimiento informa el fallo en vez de cortarse
        return f"error: {type(e).__name__}"


def main():
    d = {"ts": datetime.now(ET).strftime("%Y-%m-%d %H:%M"), "sombra_seg": sombra_viva()}
    for clave, fn in (("bot", estado_bot), ("senales", senales), ("kalshi", estado_kalshi), ("flujo", estado_flujo)):
        try:
            d[clave] = fn()
        except Exception as e:  # noqa: BLE001 — se reporta como problema
            d[clave] = {"error": f"{type(e).__name__}: {e}"[:200]}
    print(json.dumps(d, ensure_ascii=False))


main()
