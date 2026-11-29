#!/usr/bin/env bash
# Vigía: pausa RETESTEO CALL + la señal sale sin esperar a la IA (la IA llega como 2º mensaje).
# Reinicia SOLO el bot (--no-deps). Respaldo automático y restauración si la prueba falla.
set -euo pipefail
cd /opt/opciones || { echo "ERROR: no existe /opt/opciones"; exit 1; }
TS=$(date +%s); R="bot/respaldo.rapido.$TS"; mkdir -p "$R"; cp bot/bot.py "$R/"
echo "== 1. Respaldo en $R"
cat > /tmp/parche_vigia.py <<'PATCH'
"""Vigía: (1) pausa RETESTEO CALL, (2) la señal sale sin esperar a la IA; la IA llega después como 2º mensaje.
Uso: python3 parche_vigia.py bot/bot.py   (idempotente)"""
import sys
from pathlib import Path
p = Path(sys.argv[1]); s = p.read_text(encoding="utf-8")
if "IA después de la señal" in s:
    print("bot.py ya tenía el parche: sin cambios"); sys.exit(0)
OLD = '''        conv, notas = self.analista.reglas(g, ctx, riesgo)
        motivo_ia, tokens, costo = None, 0, 0.0
        dia = ahora_et().strftime("%Y-%m-%d")
        if self.analista.ia_activa(dia) and CONV[conv] >= CONV[self.cfg["ia"].get("solo_desde", "MEDIA")]:
            r = self.analista.con_ia(g, ctx, riesgo, conv, notas)
            if r:
                conv, motivo_ia, tokens, costo = r
        detalle = {"riesgo": riesgo, "contexto": ctx, "notas": notas}
        if CONV[conv] < CONV[self.cfg["analista"]["enviar_desde"]]:
            self.L.decision(**base, etapa="analista", aprobada=0, conviccion_final=conv,
                            motivo=f"convicción {conv} < {self.cfg['analista']['enviar_desde']}: " + "; ".join(notas),
                            detalle=detalle, tokens=tokens, costo=costo)
            return
        texto = self.redactor.senal(g, ctx, riesgo, conv, notas, motivo_ia)
        did = self.L.decision(**base, etapa="redactor", aprobada=1, conviccion_final=conv,
                              motivo="; ".join(notas) or "pasa filtros", detalle=detalle, mensaje=texto,
                              tokens=tokens, costo=costo)
        if self.silenciado():
            log.info("Silenciado: no envío #%s", g["id"])
        elif self.tg.enviar(texto):
            self.L.marcar_enviado(did)
        log.info("SEÑAL #%s %s %s conv=%s", g["id"], g["ticker"], g["direccion"], conv)
'''
NEW = '''        conv, notas = self.analista.reglas(g, ctx, riesgo)
        dia = ahora_et().strftime("%Y-%m-%d")
        detalle = {"riesgo": riesgo, "contexto": ctx, "notas": notas}
        # Pausa por desempeño del registro (se reactiva con [pausas] retesteo_call = false en config.toml)
        pz = self.cfg.get("pausas") or {}
        if pz.get("retesteo_call", True) and str(g.get("modo") or "").upper() == "RETESTEO" and g.get("direccion") == "CALL":
            self.L.decision(**base, etapa="pausa", aprobada=0, conviccion_final=conv,
                            motivo="RETESTEO CALL en pausa por su desempeño en el registro", detalle=detalle)
            log.info("PAUSA #%s %s RETESTEO CALL", g["id"], g["ticker"])
            return
        if CONV[conv] < CONV[self.cfg["analista"]["enviar_desde"]]:
            self.L.decision(**base, etapa="analista", aprobada=0, conviccion_final=conv,
                            motivo=f"convicción {conv} < {self.cfg['analista']['enviar_desde']}: " + "; ".join(notas),
                            detalle=detalle)
            return
        # La señal sale YA con la convicción de reglas; la IA no frena el envío.
        texto = self.redactor.senal(g, ctx, riesgo, conv, notas, None)
        did = self.L.decision(**base, etapa="redactor", aprobada=1, conviccion_final=conv,
                              motivo="; ".join(notas) or "pasa filtros", detalle=detalle, mensaje=texto)
        enviado = False
        if self.silenciado():
            log.info("Silenciado: no envío #%s", g["id"])
        elif self.tg.enviar(texto):
            self.L.marcar_enviado(did); enviado = True
        log.info("SEÑAL #%s %s %s conv=%s", g["id"], g["ticker"], g["direccion"], conv)
        # IA después de la señal: segundo mensaje con su opinión (no cambia la señal ya enviada)
        if self.analista.ia_activa(dia) and CONV[conv] >= CONV[self.cfg["ia"].get("solo_desde", "MEDIA")]:
            r = None
            try:
                r = self.analista.con_ia(g, ctx, riesgo, conv, notas)
            except Exception as e:  # noqa: BLE001
                log.warning("IA después de la señal #%s: %s", g["id"], e)
            if r:
                conv_ia, motivo_ia, tokens, costo = r
                msg = (f"🤖 <b>IA · {esc(g['ticker'])} {g['direccion']}</b>: convicción <b>{conv_ia}</b>"
                       + (f" (reglas: {conv})" if conv_ia != conv else "")
                       + (f"\\n{esc(str(motivo_ia))[:700]}" if motivo_ia else ""))
                did2 = None
                try:
                    did2 = self.L.decision(**dict(base, tipo="IA"), etapa="ia_post", aprobada=1, conviccion_final=conv_ia,
                                           motivo=str(motivo_ia or "")[:500], detalle={"conv_reglas": conv},
                                           mensaje=msg, tokens=tokens, costo=costo)
                except Exception as e:  # noqa: BLE001
                    log.warning("No pude registrar la IA de #%s: %s", g["id"], e)
                if enviado and self.tg.enviar(msg) and did2:
                    try:
                        self.L.marcar_enviado(did2)
                    except Exception:  # noqa: BLE001
                        pass
'''
assert s.count(OLD) == 1, "bot.py no es la versión esperada (bloque de procesar_senal)"
s = s.replace(OLD, NEW)
compile(s, str(p), "exec")
p.write_text(s, encoding="utf-8")
print("bot.py: RETESTEO CALL en pausa + señal sin esperar a la IA")
PATCH
python3 /tmp/parche_vigia.py bot/bot.py
restaurar() { echo "!! $1 · restauro bot.py"; cp "$R/bot.py" bot/; docker compose build bot >/dev/null; exit 1; }
echo "== 2. Construir y probar (no envía nada)"
docker compose build bot >/dev/null || restaurar "falló la construcción"
docker compose run --rm --no-deps -e TELEGRAM_BOT_TOKEN= -e ANTHROPIC_API_KEY= bot python -c "import bot; print('bot.py carga OK')" || restaurar "bot.py no carga"
docker compose run --rm --no-deps -e TELEGRAM_BOT_TOKEN= -e ANTHROPIC_API_KEY= bot python prueba_simulada.py 2>&1 | tail -2 || true
echo "== 3. Reiniciar SOLO el bot"
docker compose up -d --no-deps bot && sleep 8 && docker compose logs --tail 3 bot
cat <<FIN

=== LISTO ===
· RETESTEO CALL: en pausa (quedan en bot.db con etapa 'pausa'). Reactivar: en bot/config.toml agrega
    [pausas]
    retesteo_call = false
  y luego: docker compose up -d --no-deps bot
· Cada señal sale sin esperar a Claude; la opinión de la IA llega después como "🤖 IA · TICKER".
Volver atrás: cp $R/bot.py bot/ && docker compose build bot && docker compose up -d --no-deps bot
FIN
