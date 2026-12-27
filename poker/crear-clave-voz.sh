#!/usr/bin/env bash
# Crea la clave de la voz en el .env de esta carpeta, una sola vez y sin mostrarla.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
if grep -qs '^POKER_VOZ_CLAVE=.' .env; then echo "La clave de voz ya existe"; exit 0; fi
printf 'POKER_VOZ_CLAVE=%s\n' "$(openssl rand -hex 32)" >> .env
chmod 600 .env
echo "Clave de voz creada"
