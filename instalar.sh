#!/usr/bin/env bash
# Installs / updates the panel in /opt/opciones. Safe to run again: keeps .env and data/.
set -euo pipefail
cd "$(dirname "$0")"
[ -f .env ] || { cp .env.example .env; sed -i "s|^SESSION_SECRET=.*|SESSION_SECRET=$(openssl rand -hex 32)|" .env; chmod 600 .env; echo "Creado .env con secreto aleatorio"; }
grep -q '^MOTOR_PASS=.\+' .env || { sed -i '/^MOTOR_PASS=/d' .env; echo "MOTOR_PASS=$(openssl rand -hex 24)" >> .env; echo "Creada la clave interna del motor 24/7"; }
grep -q '^ANTHROPIC_MODEL=' .env || echo 'ANTHROPIC_MODEL=claude-sonnet-5-5' >> .env
mkdir -p data && chown -R 1000:1000 data && chmod 700 data
docker compose up -d --build
sleep 5
# engine user (role motor) with the password from .env
docker compose exec -T -e NEW_PASS="$(awk -F= '$1=="MOTOR_PASS"{print $2}' .env)" app node adduser.js set motor motor >/dev/null && echo "Usuario del motor listo"
docker compose restart motor >/dev/null
docker compose ps
echo "--- puente de Webull (últimas líneas):"
docker compose logs --tail 5 datos
echo "--- motor 24/7 (últimas líneas, espera ~1 min para ver 'panel abierto'):"
sleep 20; docker compose logs --tail 5 motor
echo "=== OK INSTALACION ==="
