# Vigía · bot de señales CALL/PUT

Solo envía señales a Telegram. **Nunca opera ni manda órdenes.**

## Qué lee
| Fuente | Qué saca |
|---|---|
| `registro/datos/registro.db` | Gatillos (entrada, stop, parcial, final, convicción, régimen, contrato, prima), resultados en R, noticias del motor |
| `http://app:3000/interno/estado` | Estados en vivo, traza con checks y score, SPY/QQQ, salud del motor |
| `data/registro.json` | Documentos del panel (inventario con /datos) |

## Flujo
Scanner → Filtro de riesgo → Contexto → Analista → Redactor → Telegram, y el Logger guarda cada decisión en `bot/datos/bot.db` (también los rechazos con su motivo).

## Comandos en el VPS (desde /opt/opciones)
```
docker compose up -d bot                     # arrancar
docker compose logs -f bot                   # ver qué decide
docker compose restart bot                   # tras editar bot/config.toml
docker compose run --rm bot python bot.py /config/config.toml --probar
docker compose run --rm bot python bot.py /config/config.toml --analizar
docker compose stop bot                      # apagar
```

## Telegram
/estado · /hoy · /stats · /datos · /silencio 30 · /reanudar

## Revisar decisiones
```
sqlite3 bot/datos/bot.db "select ts,ticker,direccion,aprobada,conviccion_final,motivo from decisiones order by id desc limit 20"
```
