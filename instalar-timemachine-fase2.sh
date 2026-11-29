#!/usr/bin/env bash
# Fase 2: conecta el Time Machine a Vigía. Respaldo automático; si la prueba falla, restaura.
# Reinicia SOLO el bot (--no-deps): la app, el motor y las sesiones no se tocan.
set -euo pipefail
cd /opt/opciones || { echo "ERROR: no existe /opt/opciones"; exit 1; }
[ -f daytrader/probabilidad.py ] || { echo "ERROR: primero corre la fase 1"; exit 1; }
[ -f bot/bot.py ] || { echo "ERROR: no encuentro bot/bot.py"; exit 1; }
TS=$(date +%s); R="bot/respaldo.tm.$TS"

echo "== 1. Respaldo en $R y copia de archivos =="
mkdir -p "$R"; cp bot/bot.py bot/Dockerfile "$R/"
cp daytrader/timemachine.py daytrader/probabilidad.py bot/

echo "== 2. Parche de bot.py y Dockerfile =="
cat > /tmp/parche_tm.py <<'PATCH'
"""Fase 2: conecta el Time Machine a Vigía (bot.py + Dockerfile). Uso: python3 parche_tm.py bot/bot.py bot/Dockerfile"""
import sys
from pathlib import Path

bot, dock = Path(sys.argv[1]), Path(sys.argv[2])
s = bot.read_text()
if "def time_machine(self, g):" in s:
    print("bot.py ya tenía el Time Machine: sin cambios")
else:
    a = '        ctx["mercado"] = self.seguidor.mercado(g["ticker"], self.cfg["contexto"]["indices"])\n'
    b = "    def procesar_senal(self, g):\n"
    c = ("            L.append(f\"Historial {esc(h['grupo'])}: n={h['n']} · acierto {h['acierto']:.0f}% · "
         "R medio {h['r']:+.2f}\")\n")
    for x, n in ((a, "ctx mercado"), (b, "procesar_senal"), (c, "línea Historial")):
        assert s.count(x) == 1, "bot.py no es la versión esperada (%s)" % n
    metodo = '''    def time_machine(self, g):
        """🎲 Probabilidad (subyacente) de tocar parcial / final antes del stop. Nunca frena la señal."""
        if not (self.cfg.get("time_machine") or {}).get("activo", True):
            return None
        try:
            import probabilidad as pb
        except Exception as e:  # noqa: BLE001
            log.warning("Time Machine no disponible: %s", e)
            return None
        hora = fecha = None
        try:
            t = parse_ts(g.get("ts"))
            if t:
                hora, fecha = t.strftime("%H:%M"), t.strftime("%Y-%m-%d")
        except Exception:  # noqa: BLE001
            pass
        out = {}
        for nombre in ("parcial", "final"):
            if g.get("stop") is None or g.get(nombre) is None or g.get("entrada") is None:
                continue
            try:
                r = pb.calcular(g["ticker"], g["direccion"], g["entrada"], g["stop"], g[nombre],
                                hora=hora, fecha=fecha)
                out[nombre] = {k: r[k] for k in ("p_objetivo", "p_stop", "p_ninguno", "r_objetivo",
                                                 "r_promedio", "veredicto", "icono", "vela_usada",
                                                 "velas_atraso", "sesiones")}
            except Exception as e:  # noqa: BLE001
                out.setdefault("errores", []).append(f"{nombre}: {e}")
        if out.get("errores"):
            log.info("Time Machine #%s: %s", g.get("id"), "; ".join(out["errores"]))
        return out or None

'''
    linea_ctx = '        ctx["time_machine"] = self.time_machine(g)\n'
    render = '''        tmr = ctx.get("time_machine") or {}
        if tmr.get("parcial") or tmr.get("final"):
            tp, tf = tmr.get("parcial"), tmr.get("final")
            ref = tp or tf
            partes = []
            if tp:
                partes.append(f"parcial {tp['p_objetivo'] * 100:.0f}% vs stop {tp['p_stop'] * 100:.0f}%")
            if tf:
                partes.append(f"final {tf['p_objetivo'] * 100:.0f}%")
            L.append(f"🎲 Time Machine {ref['icono']}: " + " · ".join(partes)
                     + f" · R prom {ref['r_promedio']:+.2f} · {esc(ref['veredicto'])}")
'''
    s = s.replace(a, a + linea_ctx).replace(b, metodo + b).replace(c, c + render)
    compile(s, str(bot), "exec")
    bot.write_text(s)
    print("bot.py: Time Machine conectado")

d = dock.read_text()
if "probabilidad.py" in d:
    print("Dockerfile ya incluía probabilidad.py")
else:
    x = "COPY bot.py "
    assert d.count(x) == 1, "Dockerfile no es la versión esperada"
    dock.write_text(d.replace(x, "COPY bot.py timemachine.py probabilidad.py "))
    print("Dockerfile: agrega timemachine.py y probabilidad.py")
PATCH
python3 /tmp/parche_tm.py bot/bot.py bot/Dockerfile

restaurar() {
  echo "!! Falló: restauro bot.py y Dockerfile desde $R"
  cp "$R/bot.py" "$R/Dockerfile" bot/
  docker compose build bot >/dev/null && echo "Restaurado. Vigía sigue con la versión anterior (no se reinició)."
  exit 1
}

echo "== 3. Construir la imagen del bot =="
docker compose build bot >/dev/null || restaurar

echo "== 4. Prueba con el último gatillo real (no envía nada a Telegram) =="
docker compose run --rm --no-deps -e TELEGRAM_BOT_TOKEN= -e ANTHROPIC_API_KEY= bot python -c "
import bot
v = bot.Vigia(bot.cargar_cfg('/config/config.toml'))
g = dict(v.f.reg().execute('select * from gatillos order by id desc limit 1').fetchone())
print('Gatillo #%s %s %s %s · entrada %s stop %s parcial %s final %s' % (g['id'], g['ticker'], g['direccion'], g['ts'], g['entrada'], g['stop'], g['parcial'], g['final']))
tmr = v.time_machine(g)
print('Time Machine:', {k: (x if k == 'errores' else '%.0f%% obj / %.0f%% stop' % (100*x['p_objetivo'], 100*x['p_stop'])) for k, x in (tmr or {}).items()})
ctx = v.contexto.armar(g, v.leer_estado()); ctx['time_machine'] = tmr
print('--- Así se vería la señal ---'); print(v.redactor.senal(g, ctx, v.riesgo.evaluar(g), 'MEDIA', []))
" || restaurar

echo "== 5. Reiniciar SOLO el bot =="
docker compose up -d --no-deps bot
sleep 8; docker compose logs --tail 4 bot

cat <<FIN

=== FASE 2 LISTA ===
Cada señal de Telegram trae ahora:  🎲 Time Machine: parcial X% vs stop Y% · final Z% · R prom · veredicto
Los % quedan guardados en bot.db (decisiones.detalle → contexto.time_machine).
Apagarlo sin tocar código: en bot/config.toml agrega
  [time_machine]
  activo = false
y reinicia: docker compose up -d --no-deps bot
Volver atrás: cp $R/bot.py $R/Dockerfile bot/ && docker compose build bot && docker compose up -d --no-deps bot
FIN
