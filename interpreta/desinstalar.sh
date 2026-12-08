#!/usr/bin/env bash
# interpreta v1 — quita el servicio (Vigía: restaurar con el respaldo que indicó el instalador)
set -euo pipefail
cd /opt/opciones/interpreta
env -u COMPOSE_FILE docker compose -f docker-compose.yml -p interpreta down
echo "✔ interpreta detenido. La carpeta /opt/opciones/interpreta queda; bórrala si quieres."
