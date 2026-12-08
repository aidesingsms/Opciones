#!/usr/bin/env bash
# etrade v1 — quita el conector E*TRADE (deja tus datos en /opt/opciones/etrade/datos)
set -uo pipefail
echo "Quitando ruta de Caddy…";  python3 "/opt/opciones/etrade/quitar.py" caddy "/opt/opciones/Caddyfile" && docker exec "opciones-caddy-1" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
echo "Quitando /etrade de Vigía…"; python3 "/opt/opciones/etrade/quitar.py" vigia "/opt/opciones/bot/bot.py" && ( cd "/opt/opciones" && docker compose up -d --build --no-deps bot )
echo "Parando servicio etrade…";  ( cd "/opt/opciones/etrade" && env -u COMPOSE_FILE docker compose -f docker-compose.yml -p etrade down )
echo "Listo. Borra también el conector en claude.ai (Configuración → Conectores)."
