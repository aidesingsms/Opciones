#!/usr/bin/env bash
# Detiene el ejecutor. Los archivos y ejecutor.db quedan en /opt/opciones/ejecutor.
cd "/opt/opciones/ejecutor" && env -u COMPOSE_FILE docker compose -f docker-compose.yml -p ejecutor down && echo "Ejecutor detenido (archivos en /opt/opciones/ejecutor)."
