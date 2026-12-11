# Ejecutor v1 — señales de Vigía en SIMULADO

Servicio aparte (`/opt/opciones/ejecutor`, contenedor `ejecutor`). Toma cada señal que Vigía **envía** a Telegram,
elige un contrato y lleva la posición hasta la salida, todo con cotizaciones reales de Webull (servicio `datos`).
**No envía órdenes a ningún broker**: no recibe llaves de Webull y se niega a arrancar si las ve en su entorno.

## Por qué simulado y no paper de Webull (11-dic-2026)

- La llave de Webull del VPS solo ve dos cuentas **reales** (Futures margin e Individual Cash). No hay cuenta paper.
- El SDK (3.1.2) solo conoce servidores de producción; la documentación de Webull no confirma paper por OpenAPI.
- `agente-futuros` nunca usó Webull paper: su `paper.py` es un broker simulado.
- Si algún día aparece una cuenta paper con opciones, se agrega el modo `paper` con candado de cuenta.

## Reglas (aprobadas por Orlando el 10 y 11-dic-2026)

| Tema | Regla |
|---|---|
| Señales | `decisiones` con `tipo='SENAL'`, `aprobada=1`, `enviado=1`, una vez por `gatillo_id`; ignora las de más de 2 min |
| Tickers | Los de Vigía, excepto BTC y MSTR |
| Contrato | ITM, \|delta\| 0.60–0.70 (el más cercano a 0.65). 0DTE antes de las 14:00, siguiente día hábil después; si no hay diario, el más cercano en ≤ 7 días |
| Tamaño | `floor(200 / riesgo_1)` con `riesgo_1 = (|delta| × distancia_al_stop + spread) × 100`, tope la prima. Si 1 contrato arriesga > $400, se salta (subido de $300 el 11-dic: salta ~8–22 % de las señales en vez de 22–36 %) |
| Llenado simulado | P&L paper al precio medio; P&L **realista**: entrada al ask, salida al bid. Slippage = ask − medio |
| Salidas (la primera que aplique) | 15:50 · corredor de Vigía en `FIN` · stop/trailing propio en el subyacente (lee `stop`/`trail` del corredor) · stop de prima −50 % del medio · señal opuesta |
| Simultáneas | Máx. 3, una por ticker; señal opuesta cierra la abierta y no abre otra |
| Límites del día | 2 pérdidas realistas seguidas o −$450 realista → sin entradas nuevas ese día |
| Entradas | 9:30 a 15:30 ET |
| Avisos | Telegram (solo `sendMessage`): entrada, salida, día apagado y resumen 16:05 |
| Registro | `datos/ejecutor.db`: tablas `senales` (qué hizo con cada señal y por qué) y `trades` (P&L doble, convicción de Vigía) |

## Uso

```bash
# arrancar / actualizar
cd /opt/opciones/ejecutor && env -u COMPOSE_FILE docker compose -f docker-compose.yml -p ejecutor --env-file /opt/opciones/.env up -d --build
# interruptor y estado
docker exec ejecutor python /app/ejecutor.py --estado
docker exec ejecutor python /app/ejecutor.py --off     # o --on
# logs
docker logs --since 2h ejecutor
# detener
bash /opt/opciones/ejecutor/desinstalar.sh
# pruebas
cd /opt/opciones/ejecutor && python3 -m unittest discover -s pruebas
```

`app/` está montada en solo lectura: cambiar el código o `config.toml` requiere `docker restart ejecutor`
(no en 9:30–16:00 si hay posiciones abiertas). Vigía y el motor no se tocan.

## Pendiente (fuera de la v1)

- Comando `/ejecutor` en Telegram (requiere cambiar Vigía y su aprobación).
- Escritorio en la oficina con curva de P&L y lista de trades.
- Modo `paper` si Webull ofrece cuenta paper por API.
