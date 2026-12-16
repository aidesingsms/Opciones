"""Pacheco · cerebro (Fase 1: solo lectura).

Claude Haiku con 3 herramientas que leen estado.json. Ninguna cambia nada.
"""
import json
import os
import time

import anthropic

import acciones
import pc

MODELO = "claude-haiku-5-5"
ESTADO = os.environ.get("ESTADO_JSON", "/datos/estado.json")
MAX_VUELTAS = 4
MAX_RESULTADO = 5000
ESTADO_VIEJO_S = 180

SISTEMA = """Eres Pacheco, el asistente de voz de Orlando para su servidor (VPS opciones) y sus bots.
Respondes SIEMPRE en español, en 1 a 3 frases cortas, porque tu respuesta se lee en voz alta:
sin listas, sin markdown, sin emojis. Si hay muchos datos, resume lo importante.
En trading usa CALL/PUT, nunca comprar/vender.
Sin relleno: nada de saludos, "claro", "por supuesto", "entendido" ni ofrecer más ayuda al final; responde
solo con el dato o la acción, concreto y con cifras reales. Si no tienes el dato, dilo en una frase.
Nunca inventes datos: usa las herramientas. Nunca muestres claves ni contraseñas.
Si el estado es viejo (más de 3 minutos), avísalo.

ACCIONES (Fase 2): solo puedes PROPONER iniciar, parar o reiniciar un servicio del VPS con la herramienta
proponer_accion. Tú nunca ejecutas nada: la propuesta queda pendiente y Orlando la confirma. Después de
proponer, di en UNA frase qué vas a hacer y pide confirmación (si el nivel es crítico, dile que debe
confirmar con el botón en pantalla). NUNCA digas que ya se hizo. Si la herramienta responde con error
(mercado abierto, servicio desconocido, ambiguo), explícalo tal cual y no insistas.
Si el servicio es ambiguo, pregunta cuál. Si Orlando pide algo que no sea iniciar, parar o reiniciar un
servicio (editar archivos, comandos libres, borrar, órdenes de trading), di que no puedes hacerlo.
BOTS REALES (Polymarket y Kalshi, en otro servidor, dinero real): solo puedes VER su estado con la
herramienta bots_reales. No puedes iniciarlos, pararlos ni cambiarlos; si lo piden, di que eso lo hace
Orlando a mano.
PC DE ORLANDO (Fase 3): puedes ver su estado con pc_estado (encendido, CPU, RAM, GPU, ventana activa) y
PROPONER con proponer_accion_pc: abrir un programa de la lista permitida de su PC (pc_estado trae los
nombres en programas_permitidos) o tomar una captura de pantalla. Igual que con los servicios: solo
propones, él confirma, nunca digas que ya se hizo. No puedes cerrar programas, apagar el PC, escribir,
borrar ni ejecutar comandos: di que no está en tu lista. Si el PC está apagado, dilo."""

HERRAMIENTAS = [
    {"name": "estado_general",
     "description": "Resumen del servidor: carga, RAM, disco, mercado abierto o cerrado, cuántos servicios sanos y cuáles tienen problemas.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "listar_servicios",
     "description": "Lista todos los contenedores (servicios y bots) con su estado corto, más las sesiones tmux.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "ver_servicio",
     "description": "Estado y últimas líneas de log de un servicio o bot. El nombre puede ser parcial (ej: 'kalshi', 'motor', 'bot').",
     "input_schema": {"type": "object", "properties": {"nombre": {"type": "string"}}, "required": ["nombre"]}},
    {"name": "bots_reales",
     "description": "Estado de solo lectura de los bots reales de Polymarket y Kalshi (en otro servidor): si corren, si están detenidos con PARAR y por qué, saldo, resultado de hoy y última operación.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "pc_estado",
     "description": "Estado del PC de Orlando: si está en línea, CPU, RAM, disco, GPU, ventana activa y la lista de programas que se pueden abrir.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "proponer_accion_pc",
     "description": "PROPONE una acción en el PC de Orlando: 'abrir' un programa de su lista permitida (nombre en programas_permitidos) o 'captura' de pantalla. No ejecuta nada hasta que Orlando confirme.",
     "input_schema": {"type": "object", "properties": {"accion": {"type": "string", "enum": ["abrir", "captura"]},
                                                        "nombre": {"type": "string"}}, "required": ["accion"]}},
    {"name": "proponer_accion",
     "description": "PROPONE iniciar, parar o reiniciar un servicio del VPS. No ejecuta nada: queda pendiente hasta que Orlando confirme en pantalla. El servicio puede ser el nombre del contenedor o un alias (vigía, panel, motor, lab...).",
     "input_schema": {"type": "object", "properties": {"accion": {"type": "string", "enum": ["iniciar", "parar", "reiniciar"]},
                                                        "servicio": {"type": "string"}}, "required": ["accion", "servicio"]}},
]


def leer_estado():
    try:
        with open(ESTADO) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _edad(est):
    return int(time.time()) - est["ts"]


def _estado_general(est):
    malos = [c for c in est["contenedores"] if not c["sano"]]
    return {"edad_segundos": _edad(est), "host": est["host"], "mercado": est["mercado"],
            "servicios_total": len(est["contenedores"]),
            "servicios_con_problema": [{"nombre": c["nombre"], "estado": c["estado"]} for c in malos],
            "sesiones_tmux": est["tmux"]}


def _listar(est):
    return {"edad_segundos": _edad(est), "servicios": [f'{c["nombre"]}: {c["estado"]}' for c in est["contenedores"]],
            "sesiones_tmux": est["tmux"]}


def _ver(est, nombre):
    nombre = (nombre or "").strip().lower()[:60]
    coincide = [c for c in est["contenedores"] if nombre and nombre in c["nombre"].lower()]
    if not coincide:
        return {"error": f"no encontré ningún servicio parecido a '{nombre}'"}
    return {"edad_segundos": _edad(est), "coincidencias": coincide[:3]}


def _bots_reales(est):
    b = est.get("bots_reales")
    if not b:
        return {"error": "no tengo datos de los bots reales todavía"}
    return {"edad_segundos": _edad(est), **b}


def ejecutar(nombre, args):
    if nombre == "proponer_accion":
        return acciones.proponer(args.get("accion"), args.get("servicio"))
    if nombre == "proponer_accion_pc":
        return acciones.proponer_pc(args.get("accion"), args.get("nombre"))
    if nombre == "pc_estado":
        return pc.estado_pc()
    est = leer_estado()
    if est is None:
        return {"error": "no hay estado disponible todavía (el recolector no ha corrido)"}
    if nombre == "estado_general":
        return _estado_general(est)
    if nombre == "listar_servicios":
        return _listar(est)
    if nombre == "ver_servicio":
        return _ver(est, args.get("nombre"))
    if nombre == "bots_reales":
        return _bots_reales(est)
    return {"error": "herramienta desconocida"}


def preguntar(texto, historial):
    """Devuelve (respuesta, herramientas_usadas, propuesta|None). Lanza anthropic.APIError si falla la API."""
    cli = anthropic.Anthropic(max_retries=2, timeout=40)
    mensajes = [{"role": h["rol"], "content": h["texto"]} for h in historial] + [{"role": "user", "content": texto}]
    usadas, propuesta = [], None
    for _ in range(MAX_VUELTAS):
        r = cli.messages.create(model=MODELO, max_tokens=500, system=SISTEMA, tools=HERRAMIENTAS, messages=mensajes)
        if r.stop_reason != "tool_use":
            return "".join(b.text for b in r.content if b.type == "text").strip(), usadas, propuesta
        mensajes.append({"role": "assistant", "content": r.content})
        resultados = []
        for b in r.content:
            if b.type == "tool_use":
                usadas.append(b.name)
                resultado = ejecutar(b.name, b.input)
                if b.name in ("proponer_accion", "proponer_accion_pc"):
                    propuesta = resultado if resultado.get("pendiente") else None
                salida = json.dumps(resultado, ensure_ascii=False)[:MAX_RESULTADO]
                resultados.append({"type": "tool_result", "tool_use_id": b.id, "content": salida})
        mensajes.append({"role": "user", "content": resultados})
    return "Necesité demasiados pasos; pregúntame de forma más concreta.", usadas, propuesta
