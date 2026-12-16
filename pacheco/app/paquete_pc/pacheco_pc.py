"""pacheco-pc v1 — el agente de Pacheco en el PC de Orlando.

Se conecta HACIA el VPS (no abre ningún puerto) y solo hace tres cosas:
  1. se empareja: muestra un código de 6 cifras que Orlando aprueba en Pacheco (el token llega una vez y se guarda aquí);
  2. cada 30 s manda el estado del PC (CPU, RAM, disco, GPU, ventana activa, 5 programas que más memoria usan);
  3. atiende dos tareas: "captura" de pantalla y "abrir" un programa DE LA LISTA de config.json.
El VPS nunca manda rutas ni comandos: manda un nombre, y aquí se busca en "apps" de config.json. Lo que no esté en esa lista
no se abre, aunque alguien tomara el control del servidor. No cierra programas, no escribe, no borra, no apaga: solo lee y abre.

Uso:  python pacheco_pc.py            servicio (deja la ventana abierta o usa iniciar.bat)
      python pacheco_pc.py --estado   imprime el estado que enviaría y termina (prueba)
"""
import base64
import io
import json
import logging
import logging.handlers
import os
import platform
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

VERSION = "pacheco-pc v1"
AQUI = os.path.dirname(os.path.abspath(__file__))
RUTA_CFG = os.path.join(AQUI, "config.json")
LATIDO_S = 30
ESPERA_TAREA_S = 20
ANCHO_CAPTURA = 1400
CALIDAD_JPEG = 70
ACCIONES = ("abrir", "captura")            # lista cerrada: cualquier otra cosa se rechaza
ES_WINDOWS = os.name == "nt"

log = logging.getLogger("pacheco_pc")


def configurar_log():
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S")
    manejadores = [logging.StreamHandler()]
    try:
        manejadores.append(logging.handlers.RotatingFileHandler(
            os.path.join(AQUI, "pacheco_pc.log"), maxBytes=300_000, backupCount=2, encoding="utf-8"))
    except OSError:
        pass                                          # sin archivo de log, solo consola: nunca debe impedir que arranque
    for h in manejadores:
        h.setFormatter(fmt); log.addHandler(h)


# ------------------------------------------------------------------ configuración
def cargar_config():
    with open(RUTA_CFG, encoding="utf-8-sig") as f:
        cfg = json.load(f)
    cfg["url"] = cfg["url"].rstrip("/")
    if not cfg["url"].startswith("https://") and os.environ.get("PACHECO_PC_PERMITIR_HTTP") != "1":
        raise SystemExit("config.json: 'url' debe empezar por https:// (el token no viaja por una conexión sin cifrar)")
    cfg.setdefault("nombre", socket.gethostname())
    cfg.setdefault("apps", {})
    return cfg


def guardar_token(cfg, token):
    cfg["token"] = token
    tmp = RUTA_CFG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, RUTA_CFG)


# ------------------------------------------------------------------ red
def pedir(cfg, ruta, cuerpo=None, token=True, espera=30):
    cab = {"Content-Type": "application/json", "User-Agent": VERSION}
    if token:
        cab["Authorization"] = "Bearer " + cfg.get("token", "")
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    req = urllib.request.Request(cfg["url"] + ruta, data=datos, headers=cab)
    with urllib.request.urlopen(req, timeout=espera) as r:  # nosec B310 — la URL se exige https:// en cargar_config
        return json.loads(r.read() or b"{}")


def emparejar(cfg):
    """Pide un código y espera a que Orlando lo apruebe en Pacheco (hasta 5 minutos)."""
    r = pedir(cfg, "/emparejar", {"nombre": cfg["nombre"]}, token=False)
    print("\n  =====================================================")
    print(f"   CÓDIGO DE EMPAREJAMIENTO:  {r['codigo']}")
    print("   Ábrelo en Pacheco (te aparecerá una tarjeta) y pulsa")
    print("   'Aprobar' solo si el código coincide con este.")
    print("  =====================================================\n", flush=True)
    limite = time.time() + r.get("expira_s", 300)
    while time.time() < limite:
        time.sleep(3)
        e = pedir(cfg, "/emparejar/estado?id=" + r["id"], token=False)
        if e.get("estado") == "aprobado":
            guardar_token(cfg, e["token"]); log.info("Emparejado con Pacheco"); return True
        if e.get("estado") in ("rechazado", "caducado", "desconocido"):
            break
    log.info("Emparejamiento no completado; se intentará de nuevo")
    return False


# ------------------------------------------------------------------ estado del PC
def _nvidia():
    try:
        s = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5).stdout.splitlines()[0]
        u, usada, total, temp = (float(x) for x in s.split(","))
        return {"util_pct": u, "mem_usada_mb": usada, "mem_total_mb": total, "temp_c": temp}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def _ventana_activa():
    if not ES_WINDOWS:
        return None
    try:
        import ctypes
        u = ctypes.windll.user32
        h = u.GetForegroundWindow(); n = u.GetWindowTextLengthW(h)
        buf = ctypes.create_unicode_buffer(n + 1); u.GetWindowTextW(h, buf, n + 1)
        return buf.value[:80] or None
    except Exception:  # noqa: BLE001 — el estado es opcional, nunca debe tumbar el agente
        return None


def catalogo(cfg):
    return [{"nombre": n, "descripcion": str(a.get("descripcion", ""))[:80]} for n, a in cfg["apps"].items()]


def estado(cfg):
    import psutil
    mem = psutil.virtual_memory()
    procs = sorted(psutil.process_iter(["name", "memory_info"]), key=lambda p: -(p.info["memory_info"].rss if p.info["memory_info"] else 0))
    nombres = []
    for p in procs:                                   # solo el nombre del programa, nunca su línea de comandos
        if p.info["name"] and p.info["name"] not in nombres:
            nombres.append(p.info["name"])
        if len(nombres) == 5:
            break
    return {"nombre": cfg["nombre"], "so": f"{platform.system()} {platform.release()}", "version": VERSION,
            "uptime_s": int(time.time() - psutil.boot_time()), "cpu_pct": psutil.cpu_percent(interval=0.5),
            "ram_pct": mem.percent, "ram_libre_mb": mem.available // 2 ** 20,
            "disco_pct": psutil.disk_usage("C:\\" if ES_WINDOWS else "/").percent, "gpu": _nvidia(),
            "ventana": _ventana_activa(), "procesos": nombres, "catalogo": catalogo(cfg)}


# ------------------------------------------------------------------ tareas
def capturar():
    """Devuelve los bytes de un JPEG de toda la pantalla (reducido). Lanza OSError si no hay pantalla."""
    from PIL import Image, ImageGrab
    img = ImageGrab.grab(all_screens=True).convert("RGB")
    if img.width > ANCHO_CAPTURA:
        img = img.resize((ANCHO_CAPTURA, round(img.height * ANCHO_CAPTURA / img.width)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=CALIDAD_JPEG)
    return buf.getvalue()


def abrir(cfg, nombre):
    """Abre un programa o enlace SOLO si está en 'apps' de config.json. Sin shell, sin argumentos del servidor."""
    app = cfg["apps"].get(nombre)
    if not isinstance(app, dict) or not app.get("ruta"):
        return False, f"'{nombre}' no está en la lista de este PC."
    ruta = os.path.expandvars(str(app["ruta"]))
    args = [os.path.expandvars(str(a)) for a in app.get("args", [])]
    try:
        if ruta.lower().startswith(("https://", "http://")):
            import webbrowser
            webbrowser.open(ruta)
        elif ES_WINDOWS and not args:
            os.startfile(ruta)                       # noqa: S606 — la ruta sale del config.json local, no del servidor
        else:
            subprocess.Popen([ruta, *args], close_fds=True, **({"creationflags": 0x00000008 | 0x00000200} if ES_WINDOWS else {"start_new_session": True}))
    except OSError as e:
        return False, f"No pude abrir {nombre}: {e.strerror or type(e).__name__}"
    return True, f"{nombre} abierto."


def atender(cfg, tarea):
    id_, accion, nombre = tarea.get("id"), tarea.get("accion"), tarea.get("nombre")
    log.info("Tarea %s: %s %s", id_, accion, nombre or "")
    res = {"id": id_, "ok": False, "mensaje": "Acción no permitida en este PC."}
    if accion == "abrir":
        res["ok"], res["mensaje"] = abrir(cfg, nombre)
    elif accion == "captura":
        try:
            res.update(ok=True, mensaje="Captura lista.", imagen=base64.b64encode(capturar()).decode())
        except Exception as e:  # noqa: BLE001 — sin pantalla, sesión bloqueada, etc.
            res.update(ok=False, mensaje=f"No pude tomar la captura ({type(e).__name__}). ¿Está la sesión bloqueada?")
    pedir(cfg, "/resultado", res)


# ------------------------------------------------------------------ bucles
class TokenRechazado(Exception):
    pass


def _protegido(cfg, ruta, cuerpo=None):
    try:
        return pedir(cfg, ruta, cuerpo, espera=ESPERA_TAREA_S + 15)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise TokenRechazado from e
        raise


def bucle_latido(cfg, parar):
    while not parar.is_set():
        try:
            _protegido(cfg, "/latido", estado(cfg))
        except TokenRechazado:
            parar.set()
        except Exception as e:  # noqa: BLE001
            log.info("latido: %s", type(e).__name__)
        parar.wait(LATIDO_S)


def bucle_tareas(cfg, parar):
    espera = 5
    while not parar.is_set():
        try:
            t = _protegido(cfg, f"/tareas?espera={ESPERA_TAREA_S}").get("tarea")
            espera = 5
            if t:
                atender(cfg, t)
        except TokenRechazado:
            parar.set()
        except Exception as e:  # noqa: BLE001 — sin internet, servidor reiniciando…: reintenta con pausa creciente
            log.info("tareas: %s (reintento en %ss)", type(e).__name__, espera)
            parar.wait(espera); espera = min(espera * 2, 60)


def servicio():
    configurar_log()
    log.info("%s iniciando", VERSION)
    while True:
        cfg = cargar_config()
        while not cfg.get("token"):
            try:
                if not emparejar(cfg):
                    time.sleep(10)
            except Exception as e:  # noqa: BLE001
                log.info("emparejar: %s", type(e).__name__); time.sleep(15)
            cfg = cargar_config()
        parar = threading.Event()
        hilo = threading.Thread(target=bucle_latido, args=(cfg, parar), daemon=True); hilo.start()
        bucle_tareas(cfg, parar)
        log.info("Pacheco rechazó el token: se vuelve a emparejar")
        guardar_token(cfg, "")


if __name__ == "__main__":
    if "--estado" in sys.argv:
        print(json.dumps(estado(cargar_config()), indent=2, ensure_ascii=False))
    else:
        servicio()
