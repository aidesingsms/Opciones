# Proyecto opciones (VPS opciones.aidesing.com)

Responde siempre en español. En trading usa CALL/PUT, nunca comprar/vender.

## Servicios (docker compose, red `opciones_default`)

| Servicio | Dónde | Nota |
|---|---|---|
| app (panel Node) | `app/server.js`, `app/private/index.html` | Reiniciarla cierra las sesiones |
| motor 24/7 | `motor/` | Calcula los gatillos |
| datos (Webull) | `http://datos:8000/tool` | POST `{"tool","args"}` |
| registro | `registro/datos/registro.db` | Tabla `gatillos` |
| Vigía (bot Telegram) | `bot/bot.py`, `bot/config.toml` | Único que hace `getUpdates` |
| lab | `lab/lab.py` | Corre a las 16:20 ET |
| oficina | `oficina/servidor.py`, `oficina/index.html` | `index.html` se sirve fresco |
| noticias | `/opt/opciones/noticias` (proyecto aparte, puerto 8200) | |

## Reglas que no se rompen

1. No cambies las reglas de Vigía ni del motor sin que Orlando lo apruebe en esta sesión.
2. Ningún código nuevo envía órdenes a brokers. Los agentes solo leen y avisan.
3. Solo Vigía usa `getUpdates` de Telegram. Lo demás solo `sendMessage` (si no, error 409).
4. Las bases de otros servicios se abren en solo lectura: `sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)`.
5. Nunca leas, muestres ni copies `.env` ni claves. Los servicios toman las claves con `${VAR:-}`.
6. Para reiniciar un servicio: `docker compose up -d --build --no-deps <servicio>`. Nunca `down`.
7. No reinicies app, motor ni Vigía entre 9:30 y 16:00 ET (horario de mercado).
8. Antes de cambiar algo: `bash ops/verificar.sh`. Después: `bash ops/guardar.sh "mensaje"`.
9. Respaldo con fecha antes de editar un archivo existente. Muestra el diff y pide confirmación antes de reiniciar.

## Costos

Usa el modelo más barato que sirva. Para revisiones pequeñas no lances subagentes.
