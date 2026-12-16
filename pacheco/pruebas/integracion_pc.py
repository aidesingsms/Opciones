"""Integración Fase 3: servidor real + agente real (sin Windows) hablando por HTTP. Correr dentro de un contenedor desechable:
docker run --rm -v /opt/opciones/pacheco:/pacheco:ro opciones-pacheco:v1 sh -c "pip install -q psutil && python /pacheco/pruebas/integracion_pc.py"
"""
import io, json, os, sys, tempfile, threading, time, urllib.request, urllib.error, zipfile
TMP = tempfile.mkdtemp(); os.environ.update(PACHECO_PC_PERMITIR_HTTP="1", DATOS_DIR=TMP, PC_DIR=TMP + "/pc", COLA_DIR=TMP + "/cola")
sys.path[:0] = ["/pacheco/app", "/pacheco/app/paquete_pc"]
import acciones, pc, servidor, pacheco_pc  # noqa: E402
from http.server import ThreadingHTTPServer

fallos = []
def chequear(nombre, cond, detalle=""):
    print(("  OK   " if cond else "  FALLA"), nombre, detalle if not cond else ""); cond or fallos.append(nombre)

srv = ThreadingHTTPServer(("127.0.0.1", 8899), servidor.Manejador); threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:8899"
def http(metodo, ruta, cuerpo=None, cab=None):
    h = dict(cab or {}); datos = None
    if cuerpo is not None: datos = json.dumps(cuerpo).encode(); h["Content-Type"] = "application/json"
    try:
        r = urllib.request.urlopen(urllib.request.Request(BASE + ruta, datos, h, method=metodo), timeout=15); return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()

# agente con una lista mínima: 'prueba' crea un archivo; la captura se simula (aquí no hay pantalla)
os.makedirs(TMP + "/ag"); pacheco_pc.RUTA_CFG = TMP + "/ag/config.json"
json.dump({"url": BASE + "/agente-pc", "nombre": "PC-PRUEBA", "token": "", "apps": {
    "prueba": {"ruta": "/usr/bin/touch", "args": [TMP + "/abierto.txt"], "descripcion": "crea un archivo"}}}, open(pacheco_pc.RUTA_CFG, "w"))
pacheco_pc.capturar = lambda: b"\xff\xd8\xff" + b"JPEG-FALSO" * 100
pacheco_pc.LATIDO_S = 1
threading.Thread(target=pacheco_pc.servicio, daemon=True).start()

print("== Emparejamiento")
t0 = time.time()
while not pc.pendiente_para_ui() and time.time() - t0 < 10: time.sleep(0.2)
pend = pc.pendiente_para_ui(); chequear("el PC pide emparejarse y Pacheco lo ve", pend is not None)
chequear("sin cabecera X-Pacheco no se puede aprobar", http("POST", "/pacheco/api/pc/aprobar", {"codigo": pend["codigo"]})[0] == 403)
chequear("código equivocado no aprueba", json.loads(http("POST", "/pacheco/api/pc/aprobar", {"codigo": "x"}, {"X-Pacheco": "1"})[1])["ok"] is False)
chequear("aprobar con el código correcto", json.loads(http("POST", "/pacheco/api/pc/aprobar", {"codigo": pend["codigo"]}, {"X-Pacheco": "1"})[1])["ok"])
t0 = time.time()
while not pc.estado_pc().get("en_linea") and time.time() - t0 < 15: time.sleep(0.3)
est = json.loads(http("GET", "/pacheco/api/pc")[1])
chequear("el PC aparece en línea con su estado", est["en_linea"] and est["emparejado"] and est["cpu_pct"] is not None, est)
chequear("la lista permitida llega al servidor", est["programas_permitidos"] == ["prueba"], est.get("programas_permitidos"))
chequear("token guardado en el PC y NO en claro en el servidor", json.load(open(pacheco_pc.RUTA_CFG))["token"] not in open(TMP + "/pc/emparejado.json").read())

print("== Seguridad de las rutas públicas")
for ruta, met in (("/agente-pc/latido", "POST"), ("/agente-pc/resultado", "POST"), ("/agente-pc/tareas?espera=1", "GET")):
    chequear(f"{met} {ruta} sin token -> 401", http(met, ruta, {} if met == "POST" else None)[0] == 401)
chequear("token falso -> 401", http("GET", "/agente-pc/tareas?espera=1", None, {"Authorization": "Bearer falso"})[0] == 401)
chequear("ruta pública inexistente -> 404", http("GET", "/agente-pc/otra")[0] == 404)

print("== Abrir un programa (flujo completo con confirmación)")
p = acciones.proponer_pc("abrir", "prueba"); chequear("se propone", p.get("pendiente"), p)
r = acciones.confirmar(p["id"], "voz")
for _ in range(30):                              # el programa se lanza aparte: se le da un momento para terminar
    if os.path.exists(TMP + "/abierto.txt"): break
    time.sleep(0.1)
chequear("se confirma por voz y el PC lo abre", r["ok"] and os.path.exists(TMP + "/abierto.txt"), r)
chequear("no se puede proponer algo fuera de la lista", "error" in acciones.proponer_pc("abrir", "cmd.exe"))

print("== El agente se defiende solo (aunque el servidor mandara algo indebido)")
for accion, nombre in (("abrir", "cmd.exe"), ("borrar", "todo"), ("cerrar", "prueba")):
    r = pc.esperar_resultado(pc.encolar(accion, nombre), 10); chequear(f"el agente rechaza {accion} {nombre}", not r["ok"], r)

print("== Captura de pantalla")
p = acciones.proponer_pc("captura", ""); r = acciones.confirmar(p["id"], "toque")
chequear("captura OK con imagen", r["ok"] and r.get("imagen", "").startswith("pc/captura/"), r)
st, cuerpo = http("GET", "/pacheco/" + r["imagen"]); chequear("la imagen se sirve (JPEG)", st == 200 and cuerpo[:3] == b"\xff\xd8\xff")
chequear("path traversal -> 404", http("GET", "/pacheco/pc/captura/../../etc/passwd")[0] == 404)

print("== Paquete de instalación")
st, z = http("GET", "/pacheco/pc/paquete.zip"); nombres = sorted(zipfile.ZipFile(io.BytesIO(z)).namelist()) if st == 200 else []
chequear("el zip trae los 4 archivos", nombres == ["LEEME.txt", "iniciar.bat", "instalar.ps1", "pacheco_pc.py"], nombres)

print("\nRESULTADO:", "TODO OK" if not fallos else f"{len(fallos)} FALLOS: {fallos}"); sys.exit(1 if fallos else 0)
