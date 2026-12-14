#!/usr/bin/env bash
# obsidian v1 — quita el conector de Obsidian (deja el vault en /opt/opciones/obsidian/datos)
set -uo pipefail
echo "Quitando ruta de Caddy…"
python3 - <<'PY' && docker exec opciones-caddy-1 caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
import re; p='/opt/opciones/Caddyfile'; s=open(p).read()
n=re.sub(r'\n\t# obsidian v1[^\n]*\n\thandle /obsidian-mcp/\* \{\n\t\treverse_proxy obsidian-mcp:8080\n\t\}\n','\n',s)
open(p,'w').write(n); print('ok' if n!=s else 'no estaba')
PY
echo "Cerrando puerto 22000…"; ufw delete allow 22000/tcp; ufw delete allow 22000/udp
echo "Parando servicios…"; ( cd /opt/opciones/obsidian && env -u COMPOSE_FILE docker compose -f docker-compose.yml -p obsidian down )
echo "Listo. Borra también el conector en claude.ai (Configuración → Conectores)."
