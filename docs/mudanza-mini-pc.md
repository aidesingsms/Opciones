# Mudanza del VPS al mini PC: inventario

Tomado el 22-dic-2026 en solo lectura. De las claves solo se anotan los nombres; no se abrió ningún `.env`.

## Resumen

- 29 contenedores: 27 encendidos y 2 apagados (`kronos`, `agente-futuros`).
- Todos usan la red `opciones_default` y se llaman entre sí por nombre: conviene mover juntos los que dependen unos de otros.
- Código y datos del proyecto: 1.6 GB en `/opt/opciones`, de los que 1.3 GB son `cadena.db`.
- Sistema actual: Ubuntu 26.04, Docker 29.10, x86_64, hora UTC. El mini PC también es x86_64: las imágenes sirven igual.

## Arreglar antes de mudar

1. **No se encontró respaldo automático fuera del VPS.** Git no tiene repositorio remoto y excluye las bases a propósito. Falta confirmar si el proveedor del VPS hace copias.
2. **`opciones-oficina` no está en ningún compose.** Se creó a mano con `docker run` (`python:3.12-slim`, `python -u /app/servidor.py`, variables `REGISTRO_TOKEN_MOTOR`, `APP_URL`, `TZ`). Hay que pasarla a compose para poder recrearla.
3. **`obsidian-sync` usa un volumen sin nombre** para `/var/syncthing`. La configuración y el vault sí están en `obsidian/datos/`.
4. **Las tareas de `/etc/cron.d` y el servicio `pacheco-acciones` no están en git.**
5. **Túnel SSH `18500` hacia `narrador`**: es un proceso `ssh -fN` suelto. No se encontró quién lo usa ni qué lo vuelve a abrir tras un reinicio.
6. **Cuatro copias viejas de `.env`** (`.env.bak*`). Tienen permisos correctos (600), pero no conviene llevarlas; decidir si se borran.

## Servicios

RO = lectura. "Lee de" son carpetas de otros servicios montadas directamente: deben estar en la misma máquina.

### Trading (se mudan juntos y al final)

| Servicio | Datos propios | Lee de | Claves (nombres) |
|---|---|---|---|
| app | `data/` (8 MB) | | `MOTOR_PASS` |
| motor | ninguno | app | `MOTOR_PASS` |
| datos (Webull) | `data/` (incluye el token de Webull) | | |
| registro | `registro/datos` (7 MB) | | `REGISTRO_TOKEN_MOTOR` |
| bot (Vigía) | `bot/datos` (38 MB) | registro, `data/registro.json` | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `ANTHROPIC_API_KEY`, `REGISTRO_TOKEN_MOTOR` |
| historial | `historial/datos` (19 MB) | config de registro | |
| lab | `lab/datos` | bot, registro, narrador-opciones; escribe en oficina | `LAB_COSTO_R` |
| oficina | ninguno | bot, registro | `REGISTRO_TOKEN_MOTOR` |
| ejecutor (simulado) | `ejecutor/datos` | bot | Telegram |
| simulador | `simulador/datos` | archivo de token de Tradier en `/opt/herramientas/navegador` | `REGISTRO_TOKEN_MOTOR` |
| cadena | `cadena/datos` (1.3 GB) | | |
| contexto | `contexto/datos` | | Telegram |
| noticias | `noticias/datos` | registro | `ANTHROPIC_API_KEY`, Telegram |
| narrador-opciones | `narrador-opciones/datos` (20 MB) | bot, cadena, contexto, noticias, registro | |
| gatillos-puente | ninguno (`/root/gatillos-puente`) | | `GATILLOS_KEY`; usa su propio `.env` |

### Secundarios

| Servicio | Datos propios | Lee de | Claves (nombres) |
|---|---|---|---|
| radar | `radar/datos` | | `ANTHROPIC_API_KEY`, Telegram |
| flujo | `flujo/datos` | | |
| longshort | `longshort/datos` | | Telegram |
| investigador | `investigador/datos` | | `ANTHROPIC_API_KEY`, `SEC_CONTACTO`, Telegram |
| interpreta | `interpreta/datos` | | `ANTHROPIC_API_KEY`, Telegram |
| etrade | `etrade/datos` (incluye tokens) | | `ETRADE_PROD_*`, `ETRADE_SANDBOX_*`, Telegram |
| reporte | `reporte/datos` | bot, token de etrade | Telegram |
| pacheco | `pacheco/datos` | servicio `pacheco-acciones` del sistema | `ANTHROPIC_API_KEY` |
| obsidian-mcp y obsidian-sync | `obsidian/datos` (certificados y vault) | | |
| kronos (apagado) | `kronos/datos`, `kronos/hf` | `/root/Kronos` (1.4 GB) | `KRONOS_PC_TOKEN` |
| agente-futuros (apagado) | `/root/agente-futuros/data` | | usa su propio `.env` |

Esta tabla recoge carpetas compartidas, no las llamadas por red entre servicios. Antes de mover cada uno hay que revisar también sus llamadas HTTP (`http://datos:8000`, `http://motor`, etc.).

### Webs públicas

| Servicio | Datos propios | Lee de | Claves (nombres) |
|---|---|---|---|
| caddy | volúmenes `opciones_caddy_data` y `opciones_caddy_config` (certificados) | `Caddyfile` | |
| comunidad (CallPut Academy) | `comunidad/datos` | app de narrador-opciones | `COMUNIDAD_SECRETO`, `DISCORD_*`, `WHOP_*`, `REGISTRO_TOKEN_MOTOR` |

Dominios: `opciones.aidesing.com` y `callput.aidesing.com`, los dos apuntan a la IP del VPS. Si se conservan los dominios, no debería hacer falta cambiar los enlaces de Whop, Discord ni E*TRADE.

## Fuera de Docker

| Qué | Dónde | Frecuencia (UTC) |
|---|---|---|
| pacheco-recolector | crontab de root | cada minuto |
| registro-ballenas, registro-updown | `/etc/cron.d` | cada minuto |
| porque-gatillo | `/etc/cron.d` | cada minuto, 13–21 h, lun–vie |
| tarjeta-premercado | `/etc/cron.d` | cada 10 min, 13–21 h, lun–vie |
| seguimiento-btc | `/etc/cron.d` | cada 10 min y cada hora |
| agenda-trading | `/etc/cron.d` | cada 5 min, 13–14 h, lun–vie |
| devops-agentes | `/etc/cron.d` | cada 30 min y diario |
| limpieza de Docker | `/etc/cron.d` | diaria y semanal |
| pacheco-acciones | systemd | siempre |

- Herramientas: `/opt/herramientas` (1.7 GB), se puede reinstalar casi todo. Llevar aparte `navegador/sesion` y `navegador/tradier-real` (secretos).
- Claude: `/root/.claude` (403 MB), incluye la memoria y las reglas.
- Análisis sueltos en `/root` (`analisis_*`, `videos`, `diag-*.tgz`): revisar qué vale la pena.
- `monarx-agent` es de seguridad del proveedor: no se muda.
- Servidor `narrador` (bots BTC): es otro servidor y no está en este inventario.

## Puertos abiertos hoy

22 (SSH), 80 y 443 (webs), 22000 (Syncthing). En casa no se abre ninguno en el router: las webs entran por el VPS pequeño o por un túnel, y SSH por red privada.

## Orden propuesto

| Etapa | Qué se mueve | Condición para seguir |
|---|---|---|
| 0 | Respaldo fuera del VPS y los 6 arreglos de arriba | Una restauración probada |
| 1 | Proxmox, 3 máquinas, UPS, red privada y copias | 1 semana sin cortes |
| 2 | Claude, herramientas, pruebas y backtests (con copias de las bases) | Se trabaja cómodo ahí |
| 3 | Secundarios que no leen carpetas de otros: flujo, longshort, investigador, interpreta, obsidian | Cada uno 3 días bien |
| 4 | comunidad y caddy, con el VPS como entrada | Los miembros entran sin fallos |
| 5 | Todo el grupo de trading más etrade, reporte, radar y pacheco, en un fin de semana | 2 a 4 semanas estables antes |
| 6 | Reducir el VPS a entrada, copias y vigilancia | 2 semanas sin volver atrás |

`comunidad` lee la app de narrador-opciones: en la etapa 4 lleva una copia de esa carpeta y llama al resto por la red privada.

## Reglas para el día del cambio

- Vigía nunca en dos sitios a la vez: apagar en el VPS, comprobar que paró y luego encender en casa (si no, error 409).
- Tampoco duplicar motor, registro ni los crons que avisan por Telegram: saldrían avisos y gatillos repetidos.
- Copiar las bases con el servicio apagado o con `sqlite3 .backup`, nunca con el archivo en uso.
- Cambios de trading solo con el mercado cerrado.
- El VPS se queda intacto y apagado por servicio, no borrado, hasta terminar la etapa 6.
