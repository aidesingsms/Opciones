#!/usr/bin/env bash
# Quita el servicio cadena (deja /opt/opciones/cadena/datos con la historia)
cd "/opt/opciones/cadena" && RED_OPCIONES="opciones_default" env -u COMPOSE_FILE docker compose -f docker-compose.yml -p cadena down
echo "cadena detenida. Para borrar todo: rm -rf /opt/opciones/cadena"
