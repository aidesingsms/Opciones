"""Pacheco · reglas de acciones (Fase 2).

UNA sola fuente de verdad: la usan el contenedor (para proponer) y el ejecutor del host
(para validar otra vez justo antes de ejecutar). Solo estas tres acciones sobre estos servicios;
nada de "down", ni órdenes a brokers, ni comandos libres.
"""
import re
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
ACCIONES = {"iniciar": "start", "parar": "stop", "reiniciar": "restart"}

# Críticos: solo se confirman con el botón en pantalla (nunca por voz).
CRITICOS = {"opciones-app-1", "opciones-motor-1", "opciones-bot-1", "opciones-datos-1", "opciones-registro-1"}
NORMALES = {"radar", "flujo", "comunidad", "narrador-opciones", "longshort", "obsidian-sync", "obsidian-mcp",
            "opciones-lab-1", "simulador", "kronos", "ejecutor", "interpreta", "etrade", "reporte", "contexto",
            "investigador", "cadena", "gatillos-puente", "noticias", "opciones-historial-1", "opciones-oficina",
            "agente-futuros"}
# Regla 7 del proyecto: app, motor y Vigía no se tocan entre 9:30 y 16:00 ET.
SIN_MERCADO = {"opciones-app-1", "opciones-motor-1", "opciones-bot-1"}
# Fuera de la lista a propósito: caddy (cortaría el acceso) y pacheco (no se apaga a sí mismo).
INTOCABLES = {"opciones-caddy-1", "pacheco", "caddy"}
ALIAS = {"vigia": "opciones-bot-1", "bot de telegram": "opciones-bot-1", "telegram": "opciones-bot-1",
         "panel": "opciones-app-1", "app": "opciones-app-1", "motor": "opciones-motor-1",
         "datos": "opciones-datos-1", "webull": "opciones-datos-1", "registro": "opciones-registro-1",
         "lab": "opciones-lab-1", "laboratorio": "opciones-lab-1", "oficina": "opciones-oficina",
         "historial": "opciones-historial-1", "obsidian": "obsidian-mcp"}
SERVICIOS = {**{n: "critico" for n in CRITICOS}, **{n: "normal" for n in NORMALES}}
MERCADO_ABRE, MERCADO_CIERRA = 9 * 60 + 30, 16 * 60


def mercado_abierto(ahora=None):
    """Lunes a viernes 9:30–16:00 ET. No conoce los feriados: así es más estricto, no menos."""
    ahora = ahora or datetime.now(ET)
    minutos = ahora.hour * 60 + ahora.minute
    return ahora.weekday() < 5 and MERCADO_ABRE <= minutos < MERCADO_CIERRA


def normalizar(texto):
    t = unicodedata.normalize("NFD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", t).strip()[:60]


def resolver(nombre):
    """Devuelve (contenedor, error). Acepta el nombre exacto, un alias o una parte única del nombre."""
    n = normalizar(nombre)
    if not n:
        return None, "Falta el nombre del servicio."
    if n in INTOCABLES:
        return None, f"No puedo tocar {n}: cortaría el acceso o apagaría a Pacheco."
    if n in SERVICIOS:
        return n, None
    if n in ALIAS:
        return ALIAS[n], None
    cercanos = sorted(c for c in SERVICIOS if n in c)
    if len(cercanos) == 1:
        return cercanos[0], None
    if cercanos:
        return None, "Hay varios parecidos: " + ", ".join(cercanos) + ". ¿Cuál?"
    return None, f"No conozco ningún servicio llamado '{n}'."


def validar(accion, nombre, ahora=None):
    """Devuelve {ok, contenedor, nivel, motivo}. Se llama al proponer y otra vez antes de ejecutar."""
    if accion not in ACCIONES:
        return {"ok": False, "motivo": "Solo puedo iniciar, parar o reiniciar."}
    contenedor, error = resolver(nombre)
    if error:
        return {"ok": False, "motivo": error}
    if contenedor in SIN_MERCADO and mercado_abierto(ahora):
        return {"ok": False, "contenedor": contenedor,
                "motivo": f"Mercado abierto (9:30 a 16:00 ET): no se toca {contenedor}. Espera al cierre."}
    return {"ok": True, "contenedor": contenedor, "nivel": SERVICIOS[contenedor], "motivo": ""}


_PARAR = re.compile(r"^(pacheco )?(para|parar|pare|detente|detener|callate|silencio|basta|stop|suficiente|ya basta|alto)( ya| ahora| por favor| pacheco)?$")


def es_orden_parar(texto):
    """True si TODO lo dicho es una orden de parar («para», «Pacheco, detente», «cállate»…). Frases como «para qué sirve» no cuentan."""
    t = re.sub(r"[.,;:!¡¿?]", " ", normalizar(texto))
    return bool(_PARAR.match(re.sub(r"\s+", " ", t).strip()))
