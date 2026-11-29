#!/usr/bin/env bash
# Parche Vigía · RUPTURA solo hasta 10:30 + 1 señal por vela (ráfagas)
# Uso en la VPS:  bash /opt/opciones/parche-vigia-franjas.sh
# Toca solo bot/bot.py y bot/config.toml (con respaldo). No toca motor, registro ni app.
set -euo pipefail
B=/opt/opciones/bot; cd "$B"
TS=$(date +%Y%m%d-%H%M%S)
cp bot.py "bot.py.bak-$TS"; cp config.toml "config.toml.bak-$TS"
echo "1) Respaldo: bot.py.bak-$TS y config.toml.bak-$TS"
cat > /tmp/parche_vigia.py <<'PYEOF'
import sys, re
from pathlib import Path
bot, cfg = Path(sys.argv[1]), Path(sys.argv[2])
s = bot.read_text()
if "ruptura_hasta" in s:
    print("bot.py ya tiene el parche"); 
else:
    a1 = "        # 4. Datos viejos\n"
    assert s.count(a1) == 1, "no encuentro '# 4. Datos viejos' en FiltroRiesgo"
    s = s.replace(a1,
'''        # 3b. RUPTURA solo en la apertura (registro 30 días: después de 10:30 pierde)
        rh = c.get("ruptura_hasta")
        if rh and str(g.get("modo") or "").upper() == "RUPTURA" and tk not in c.get("tickers_24h", []) \\
                and minutos(t) >= hm(rh):
            motivos.append(f"RUPTURA después de {rh} (solo apertura)")

''' + a1)
    a2 = "        # La señal sale YA con la convicción de reglas; la IA no frena el envío.\n"
    assert s.count(a2) == 1, "no encuentro el bloque de envío en procesar_senal"
    s = s.replace(a2,
'''        # Ráfaga: varios gatillos en la misma vela de 3 min son la misma apuesta de mercado
        mpv = int((self.cfg.get("riesgo") or {}).get("max_por_vela", 0) or 0)
        if mpv:
            vela = str(g.get("ts") or "")[:16]
            rf = self.__dict__.setdefault("_rafaga", {})
            if len(rf) > 500:
                rf.clear()
            if vela and rf.get(vela, 0) >= mpv:
                self.L.decision(**base, etapa="rafaga", aprobada=0, conviccion_final=conv,
                                motivo=f"ráfaga: ya salió {rf[vela]} señal en la vela {vela[11:16]}", detalle=detalle)
                log.info("RAFAGA #%s %s %s", g["id"], g["ticker"], g["direccion"])
                return
            if vela:
                rf[vela] = rf.get(vela, 0) + 1
''' + a2)
    bot.write_text(s); print("bot.py parchado")
k = cfg.read_text()
if "ruptura_hasta" in k:
    print("config.toml ya tiene las claves")
else:
    a3 = re.search(r"^bloquear_gex_viejo *=.*\n", k, re.M)
    assert a3, "no encuentro bloquear_gex_viejo en [riesgo]"
    k = k[:a3.end()] + ('ruptura_hasta = "10:30"         # RUPTURA solo en la apertura; "" = sin límite\n'
                        'max_por_vela = 1               # señales por vela de 3 min (ráfagas); 0 = sin límite\n') + k[a3.end():]
    cfg.write_text(k); print("config.toml actualizado")
PYEOF
if ! python3 /tmp/parche_vigia.py bot.py config.toml; then
  echo "❌ El código no coincide con lo esperado. Restauro y no reinicio."
  cp "bot.py.bak-$TS" bot.py; cp "config.toml.bak-$TS" config.toml; exit 1
fi
echo "2) Revisando sintaxis"
if ! python3 -m py_compile bot.py || ! python3 -c "import tomllib;tomllib.load(open('config.toml','rb'))"; then
  echo "❌ Error de sintaxis. Restauro y no reinicio."
  cp "bot.py.bak-$TS" bot.py; cp "config.toml.bak-$TS" config.toml; exit 1
fi
echo "3) [riesgo] quedó así:"; sed -n '/^\[riesgo\]/,/^\[contexto\]/p' config.toml
echo "4) Reiniciando solo el bot"
cd /opt/opciones && docker compose up -d --build --no-deps bot
sleep 8; docker compose ps bot; docker compose logs --tail 12 bot
echo
echo "✅ Listo. Para volver atrás:"
echo "   cp $B/bot.py.bak-$TS $B/bot.py && cp $B/config.toml.bak-$TS $B/config.toml && cd /opt/opciones && docker compose up -d --build --no-deps bot"
echo "   (o solo apagar: ruptura_hasta = \"\" y max_por_vela = 0 en config.toml)"
