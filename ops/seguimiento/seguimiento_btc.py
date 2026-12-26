#!/usr/bin/env python3
"""seguimiento-btc v1: vigila el bot de Polymarket y las señales BTC del Narrador (servidor narrador, solo lectura)
y avisa por Telegram con sendMessage (usa las variables del contenedor lab; no lee claves).
Uso: seguimiento_btc.py alerta | diario | prueba
  alerta  -> cada 10 min: avisa solo cuando algo cambia (bot caído/doble/PARAR, sombra caída, operación liquidada)
  diario  -> reporte del día (cron horario; solo actúa a las HORA_DIARIO ET y una vez por día)
  prueba  -> imprime el reporte y las alertas sin enviar nada"""
import json
import os
import subprocess
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
AQUI = os.path.dirname(os.path.abspath(__file__))
ESTADO = "/var/lib/seguimiento-btc/estado.json"
COMPOSE = "/opt/opciones/docker-compose.yml"
HORA_DIARIO = 21
LATIDO_MAX = 180       # s sin latido del bot = colgado
FLUJO_MAX_MIN = 15         # flujo v1 (26-dic, Orlando): aviso si pm-flujo pasa este tiempo sin guardar datos
SOMBRA_MAX = 60        # s sin estado de la sombra = caída
FRENO_N = 20           # llenadas que pide el freno automático del bot
AVISO_PERDIDA_DIA = 5.0   # aviso-perdida v1 (23-dic, Orlando): solo avisa si un bot pierde más de esto en el día; no detiene nada
ENVIAR = ("import os,sys,urllib.request,urllib.parse\n"
          "d=urllib.parse.urlencode({'chat_id':os.environ['TELEGRAM_CHAT_ID'],'text':sys.stdin.read()}).encode()\n"
          "try:\n urllib.request.urlopen('https://api.telegram.org/bot'+os.environ['TELEGRAM_BOT_TOKEN']+'/sendMessage',d,timeout=15).read()\n"
          "except Exception as e:\n sys.exit('telegram: '+type(e).__name__)\n")


def recolectar():
    with open(os.path.join(AQUI, "recolectar_narrador.py")) as f:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "narrador", "python3", "-"],
                           stdin=f, capture_output=True, text=True, timeout=90)
    if r.returncode != 0:
        raise RuntimeError(f"no pude leer el servidor narrador: {r.stderr.strip()[:200]}")
    return json.loads(r.stdout)


def enviar(texto):
    r = subprocess.run(["docker", "compose", "-f", COMPOSE, "exec", "-T", "lab", "python", "-c", ENVIAR],
                       input=texto, capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(f"no pude enviar a Telegram: {r.stderr.strip()[-200:]}")


def leer_estado():
    try:
        with open(ESTADO) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"alertas": [], "liquidadas": [], "diario": ""}


def guardar_estado(E):
    os.makedirs(os.path.dirname(ESTADO), exist_ok=True)
    tmp = ESTADO + ".tmp"
    with open(tmp, "w") as f:
        json.dump(E, f)
    os.replace(tmp, ESTADO)


def problemas(d):
    """{clave: texto} de lo que está mal ahora"""
    p = {}
    B = d.get("bot") or {}
    if "error" in B:
        p["bot_error"] = f"no pude leer el estado del bot ({B['error']})"
    else:
        if B["procesos"] == 0:
            p["bot_apagado"] = "el bot de Polymarket está APAGADO (no hay proceso). Arráncalo en tmux con tu passphrase"
        elif B["procesos"] > 1:
            p["bot_doble"] = f"hay {B['procesos']} bots corriendo a la vez: riesgo de órdenes dobles"
        elif B["latido_seg"] > LATIDO_MAX:
            p["bot_colgado"] = f"el bot no da señales de vida hace {B['latido_seg'] // 60} min"
        if B["parar"]:
            p["bot_parar"] = "existe el archivo PARAR: el bot no abre operaciones (¿freno automático?)"
        if (B.get("pnl_hoy") or 0) <= -AVISO_PERDIDA_DIA:   # aviso-perdida v1
            p["bot_perdida"] = f"el bot de Polymarket va {B['pnl_hoy']:+.2f} USD hoy (aviso a partir de −{AVISO_PERDIDA_DIA:g}; no se detiene, no tiene tope)"
        if B["limite_dia"]:
            p["bot_limite"] = f"el bot llegó al límite de pérdida del día (hoy {B['pnl_hoy']:+.2f})"
    K = d.get("kalshi") or {}   # kalshi v1
    if "error" in K:
        p["kalshi_error"] = f"no pude leer el bot de Kalshi ({K['error']})"
    elif K.get("instalado"):
        if K["procesos"] == 0:
            p["kalshi_apagado"] = "el bot de Kalshi está APAGADO (tmux kalshi)"
        elif K["procesos"] > 1:
            p["kalshi_doble"] = f"hay {K['procesos']} bots de Kalshi a la vez"
        elif K["latido_seg"] > LATIDO_MAX:
            p["kalshi_colgado"] = f"el bot de Kalshi no da señales de vida hace {K['latido_seg'] // 60} min"
        if K["parar"]:
            p["kalshi_parar"] = "existe PARAR en Kalshi: no abre operaciones (¿freno?)"
        if (K.get("pnl_hoy") or 0) <= -AVISO_PERDIDA_DIA:   # aviso-perdida v1
            p["kalshi_perdida"] = f"el bot de Kalshi va {K['pnl_hoy']:+.2f} USD hoy (aviso a partir de −{AVISO_PERDIDA_DIA:g}; no se detiene, no tiene tope)"
        if K["limite_dia"]:
            p["kalshi_limite"] = f"el bot de Kalshi llegó al límite del día (hoy {K['pnl_hoy']:+.2f})"
        sal, op = K.get("saldo"), (K.get("cfg") or {}).get("usd_por_op")   # shard v1: saldo del shard 2, no el total
        if K.get("modo") == "real" and isinstance(sal, (int, float)) and op and sal < op * 1.03:
            p["kalshi_saldo"] = (f"Kalshi: el shard del mercado BTC 15m tiene ${sal:,.2f} y cada operación pide ~${op * 1.03:,.2f}: "
                                 "las órdenes serán rechazadas. Transfiere saldo al shard 2 en la web de Kalshi")
    s = d.get("sombra_seg")
    if not isinstance(s, int) or s > SOMBRA_MAX:
        p["sombra"] = f"el Narrador (pm-sombra) no responde ({s})"
    F = d.get("flujo") or {}   # flujo v1
    if "error" in F:
        p["grabador_error"] = f"no pude revisar el grabador de flujo ({F['error']})"
    else:
        for tipo, nombre in (("trades", "las operaciones de Coinbase"), ("gex", "el GEX de Deribit")):
            if tipo in F and (F[tipo] is None or F[tipo] > FLUJO_MAX_MIN):
                hace = "no hay ningún dato" if F[tipo] is None else f"hace {F[tipo]:.0f} min que no guarda datos"
                p[f"grabador_{tipo}"] = f"el grabador pm-flujo no está guardando {nombre}: {hace}"
    if "error" in (d.get("senales") or {}):
        p["senales_error"] = f"no pude leer las señales ({d['senales']['error']})"
    return p


def usd(x):
    return "—" if x is None else f"${x:,.2f}"


def alertas(d, E):
    """mensajes nuevos y estado actualizado"""
    msgs = []
    P = problemas(d)
    for k, t in P.items():
        if k not in E["alertas"]:
            msgs.append(f"🔴 {'BTC datos' if k.startswith('grabador') else 'BTC Polymarket'}: {t}")
    for k in E["alertas"]:
        if k not in P:
            msgs.append(f"✅ {'BTC datos' if k.startswith('grabador') else 'BTC Polymarket'}: resuelto ({k.replace('_', ' ')})")
    B = d.get("bot") or {}
    nuevas = [x for x in B.get("llenadas", []) if x["pnl"] is not None and x["slug"] not in E["liquidadas"]]
    for x in nuevas:
        v = B["v6"]
        etiqueta = "🟠 VENDIDA POR STOP" if x.get("stop") else ("🟢 GANADA" if x["pnl"] > 0 else "🔴 PERDIDA")
        msgs.append(f"{etiqueta} BTC 15m {'↑' if x['lado'] == 'UP' else '↓'} a {x['precio']:.2f} · "
                    f"{x['pnl']:+.2f} USD\nPolymarket hoy {B['pnl_hoy']:+.2f} USD · saldo {usd(B['saldo'])}")   # reporte v2
    K = d.get("kalshi") or {}   # kalshi v1
    nk = [x for x in K.get("llenadas", []) if x["pnl"] is not None and "k:" + x["ticker"] not in E["liquidadas"]]
    for x in nk:
        etiqueta = "🟠 VENDIDA POR STOP" if x.get("stop") else ("🟢 GANADA" if x["pnl"] > 0 else "🔴 PERDIDA")
        msgs.append(f"{etiqueta} KALSHI{' (papel)' if K.get('modo') != 'real' else ''} BTC 15m {'↑' if x['lado'] == 'UP' else '↓'} a {x['precio']:.2f} · "
                    f"{x['pnl']:+.2f} USD\nKalshi hoy {(K.get('hoy') or {}).get('pnl', K.get('pnl_hoy') or 0):+.2f} USD"
                    + (f" · saldo {usd(K['saldo'])}" if isinstance(K.get("saldo"), (int, float)) else ""))   # reporte v2
    nuevas = nuevas + [{"slug": "k:" + x["ticker"]} for x in nk]
    liq = E["liquidadas"] + [x["slug"] for x in nuevas]
    return msgs, {**E, "alertas": sorted(P), "liquidadas": liq[-200:]}


def pct(a):
    return f"{a['pct']:.1f}% ({a['w']}/{a['n']})" if a and a.get("n") else "—"


def reporte(d):
    B, S = d.get("bot") or {}, d.get("senales") or {}
    L = [f"📊 Seguimiento BTC Polymarket · {d['ts']} ET"]
    P = problemas(d)
    L.append("Estado: " + ("todo en orden ✅" if not P else "⚠️ " + "; ".join(P.values())))
    if "v6" in B:
        v = B["v6"]
        acierto = f"{100 * v['ganadas'] / v['con_resultado']:.0f}%" if v["con_resultado"] else "—"
        c, R = B.get("cfg") or {}, B.get("desde_reinicio") or {}   # reporte v2: valores reales de bot.toml
        monto = f"${c['usd_por_op']:g} por operación" if c.get("usd_por_op") else "monto desconocido"
        L += ["", f"🤖 Bot Polymarket ({monto})",
              f"Hoy {B['pnl_hoy']:+.2f} USD · saldo {usd(B['saldo'])}"]
        if R.get("desde"):
            ar = f"{100 * R['ganadas'] / R['con_resultado']:.0f}%" if R.get("con_resultado") else "—"
            L.append(f"Desde {R['desde'][5:16]}: {R.get('ganadas', 0)}/{R.get('con_resultado', 0)} ganadas ({ar}) · {R.get('pnl', 0):+.2f} USD")
        L += [f"Histórico desde v6: {v['ganadas']}/{v['con_resultado']} ganadas ({acierto}) · {v['pnl']:+.2f} USD · llenadas {v['llenadas']} de {v['enviadas']} órdenes",
              ("Freno: solo por pérdida de dinero" if not c.get("freno_acierto") else
               f"Freno por acierto: {100 * c['freno_acierto']:.0f}% a las {c.get('freno_n') or FRENO_N} llenadas")
              + (f" · tope día −${c['perdida_max_dia']:g} · acumulado −${c['freno_perdida']:g}" if c.get("perdida_max_dia") and c.get("freno_perdida") else "")]
    K = d.get("kalshi") or {}   # kalshi v1
    if K.get("instalado"):
        ac = f"{100 * K['ganadas'] / K['con_resultado']:.0f}%" if K["con_resultado"] else "—"
        c, H, R = K.get("cfg") or {}, K.get("hoy") or {}, K.get("desde_cambio") or {}   # reporte v2: valores reales de kalshi.toml
        monto = f"${c['usd_por_op']:g} por operación" if c.get("usd_por_op") else "monto desconocido"
        L += ["", f"🟦 Bot Kalshi ({'REAL' if K['modo'] == 'real' else 'papel'}, {monto})"]
        if H:
            L.append(f"Hoy {H.get('ganadas', 0)}/{H.get('operaciones', 0)} ganadas · {H.get('pnl', 0):+.2f} USD"
                     + (f" ({H['pct']:+.1f}% sobre ${c['capital']:g})" if H.get("pct") is not None and c.get("capital") else "")
                     + (f" · saldo {usd(K['saldo'])}" if isinstance(K.get("saldo"), (int, float)) else ""))
        if R.get("desde"):
            ar = f"{100 * R['ganadas'] / R['con_resultado']:.0f}%" if R.get("con_resultado") else "—"
            L.append(f"Desde {R['desde'][5:16]}: {R.get('ganadas', 0)}/{R.get('con_resultado', 0)} ganadas ({ar}) · {R.get('pnl', 0):+.2f} USD")
        L += [f"Histórico: {K['ganadas']}/{K['con_resultado']} ganadas ({ac}) · {K['pnl']:+.2f} USD (mezcla $2 y $20) · ventanas sin orden {K['sin_orden']}",
              ("Freno: solo por pérdida de dinero" if not c.get("freno_acierto") else f"Freno por acierto: {100 * c['freno_acierto']:.0f}%")
              + (f" · tope día −${c['perdida_max_dia']:g} · acumulado −${c['freno_perdida']:g}" if c.get("perdida_max_dia") and c.get("freno_perdida") else "")]
    for w in ("5m", "15m"):
        s = S.get(w)
        if not s:
            continue
        fr = s["frenadas_sin_senal"]
        L += ["", f"📈 Señales {w}",
              f"Hoy {pct(s['hoy'])} · con filtro de impulso {pct(s['con_filtro'])} · antes del filtro {pct(s['antes_filtro'])}",
              f"Esperó por impulso y luego bloqueó: {pct(s['espero_y_bloqueo'])}",
              f"Frenadas sin señal: {fr}" + (f" · habrían ganado {s['frenadas_habrian_ganado']} ({100 * s['frenadas_habrian_ganado'] / fr:.0f}%)" if fr else "")]
    return "\n".join(L)


def main():
    modo = sys.argv[1] if len(sys.argv) > 1 else "prueba"
    ahora = datetime.now(ET)
    E = leer_estado()
    if modo == "diario" and (ahora.hour != HORA_DIARIO or E.get("diario") == ahora.strftime("%Y-%m-%d")):
        return
    try:
        d = recolectar()
    except Exception as e:  # sin datos del servidor también es una alerta
        d = {"ts": ahora.strftime("%Y-%m-%d %H:%M"), "bot": {"error": str(e)[:200]}, "sombra_seg": "sin conexión", "senales": {}}
    if modo == "prueba":
        print(reporte(d)); print("\n-- alertas --"); print("\n\n".join(alertas(d, E)[0]) or "(ninguna)")
        return
    if modo == "alerta":
        msgs, E2 = alertas(d, E)
        for m in msgs:
            enviar(m)
        guardar_estado(E2)
        if msgs:
            print(ahora.strftime("%F %T"), "enviados", len(msgs))
    elif modo == "diario":
        enviar(reporte(d))
        guardar_estado({**E, "diario": ahora.strftime("%Y-%m-%d")})
        print(ahora.strftime("%F %T"), "reporte diario enviado")


if __name__ == "__main__":
    main()
