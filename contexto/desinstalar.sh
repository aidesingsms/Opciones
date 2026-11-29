#!/usr/bin/env bash
# Detiene y elimina el servicio contexto (conserva la carpeta y su base de datos)
cd "$(dirname "$0")"
env -u COMPOSE_FILE docker compose -f docker-compose.yml -p contexto down
echo "contexto detenido. Para borrarlo del todo: rm -rf $(pwd)"
