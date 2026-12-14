#!/usr/bin/env bash
# obsidian v1 — empareja el PC de Orlando con el Syncthing del VPS y le ofrece la carpeta del vault.
# Uso: bash /opt/opciones/obsidian/emparejar.sh <ID-DEL-PC>   (el ID sale en Syncthing del PC: Acciones → Mostrar ID)
set -euo pipefail
cd "$(dirname "$0")"
ID="${1:-}"
[[ "$ID" =~ ^[A-Z0-9]{7}(-[A-Z0-9]{7}){7}$ ]] || { echo "  [X] Pasa el ID del PC (8 bloques de 7 letras/números separados por guiones)"; exit 1; }
CARPETA=obsidian-vault
if ./st.sh config devices list | grep -qx "$ID"; then echo "  [OK] El PC ya estaba agregado"
else ./st.sh config devices add --device-id "$ID" --name "PC Orlando" && echo "  [OK] PC agregado"; fi
if ! ./st.sh config folders list | grep -qx "$CARPETA"; then
  ./st.sh config folders add --id "$CARPETA" --label "Obsidian" --path /var/syncthing/vault
  ./st.sh config folders "$CARPETA" versioning type set trashcan
  ./st.sh config folders "$CARPETA" versioning params set cleanoutDays 30 2>/dev/null || true
  echo "  [OK] Carpeta $CARPETA creada (versiones borradas/cambiadas desde el PC: 30 días en .stversions)"
fi
./st.sh config folders "$CARPETA" devices add --device-id "$ID" 2>/dev/null || true
echo "  [OK] Carpeta ofrecida al PC. En Syncthing del PC acepta 'Obsidian' y elige la carpeta de tu vault."
echo "  ID del VPS: $(./st.sh show system | sed -n 's/.*"myID": *"\([^"]*\)".*/\1/p')"
