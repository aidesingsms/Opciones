#!/usr/bin/env bash
# respaldo v1 — ofrece la carpeta de respaldos cifrados al PC de Orlando. No comparte el vault de Obsidian.
# Uso: bash emparejar.sh <ID-DEL-PC>   (Syncthing del PC: Acciones → Mostrar ID)
set -euo pipefail
ST=/opt/opciones/obsidian/st.sh; CARPETA=respaldos-vps; ID="${1:-}"
[[ "$ID" =~ ^[A-Z0-9]{7}(-[A-Z0-9]{7}){7}$ ]] || { echo "  [X] Pasa el ID del PC (8 bloques de 7 letras o números)"; exit 1; }
docker exec obsidian-sync test -f /var/syncthing/respaldos/.stignore || { echo "  [X] obsidian-sync aún no ve la carpeta: falta recrearlo con el compose nuevo"; exit 1; }
"$ST" config devices list | grep -qx "$ID" || "$ST" config devices add --device-id "$ID" --name "PC Orlando"
"$ST" config folders list | grep -qx "$CARPETA" || "$ST" config folders add --id "$CARPETA" --label "Respaldos VPS" --path /var/syncthing/respaldos
"$ST" config folders "$CARPETA" type set sendonly
"$ST" config folders "$CARPETA" devices list | grep -qx "$ID" || "$ST" config folders "$CARPETA" devices add --device-id "$ID"
echo "  [OK] Carpeta ofrecida. En el PC acepta 'Respaldos VPS' como 'Solo recibir'."
