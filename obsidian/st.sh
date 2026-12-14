#!/usr/bin/env bash
# obsidian v1 — atajo a "syncthing cli" dentro del contenedor (la API key no se muestra)
set -euo pipefail
docker exec obsidian-sync sh -c 'K=$(sed -n "s:.*<apikey>\(.*\)</apikey>.*:\1:p" /var/syncthing/config/config.xml); exec syncthing cli --gui-address=127.0.0.1:8384 --gui-apikey="$K" "$@"' st "$@"
