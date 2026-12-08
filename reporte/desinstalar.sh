#!/usr/bin/env bash
cd "/opt/opciones/reporte" && env -u COMPOSE_FILE docker compose -f docker-compose.yml -p reporte down && echo "Reporte detenido (archivos en /opt/opciones/reporte)."
