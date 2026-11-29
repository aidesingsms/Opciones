#!/usr/bin/env bash
# Quita el investigador: ruta de Caddy + contenedor. Deja /opt/opciones/investigador/datos por si lo quieres volver a instalar.
set -euo pipefail
BASE="${BASE:-/opt/opciones}"; D="$BASE/investigador"
CADDYFILE="$(cat "$D/.caddyfile" 2>/dev/null || true)"
if [ -n "$CADDYFILE" ] && [ -f "$CADDYFILE" ]; then
  cp "$CADDYFILE" "$CADDYFILE.bak-desinstalar-$(date +%Y%m%d-%H%M%S)"
  python3 "$D/caddy_parche.py" quitar "$CADDYFILE"
  C="$(cat "$D/.caddycont" 2>/dev/null || true)"; DEST="$(cat "$D/.caddydest" 2>/dev/null || true)"
  [ -n "$C" ] && docker exec "$C" caddy reload --config "$DEST" --adapter caddyfile && echo "✔ Ruta /oficina/investigador quitada de Caddy"
fi
cd "$D" && env -u COMPOSE_FILE docker compose -f docker-compose.yml -p investigador --env-file "$BASE/.env" down && echo "✔ Contenedor investigador detenido y borrado"
