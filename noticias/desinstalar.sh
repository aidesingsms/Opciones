#!/usr/bin/env bash
# Quita el agente y devuelve la oficina a como estaba antes de instalarlo.
set -e
cd "/opt/opciones/noticias" && env -u COMPOSE_FILE docker compose -f docker-compose.yml -p noticias down || true
cp "/opt/opciones/oficina/respaldo.noticias.20261123-171922/servidor.py" "/opt/opciones/oficina/respaldo.noticias.20261123-171922/index.html" "/opt/opciones/oficina/"
docker restart "opciones-oficina" >/dev/null && echo "Oficina restaurada. Los datos quedan en /opt/opciones/noticias/datos."
