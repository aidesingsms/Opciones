#!/usr/bin/env bash
# Historial de GEX: guarda el estado completo del motor cada 5 min (9:25–16:05 ET, lun–vie).
# Servicio NUEVO e independiente: no reinicia ni modifica app, motor, Vigía, registro ni oficina.
# Uso:  sudo bash /opt/opciones/instalar-historial.sh
set -euo pipefail
cd /opt/opciones
D=/opt/opciones/historial
[ -f registro/config.toml ] || { echo "❌ No encuentro registro/config.toml (de ahí tomo la dirección del motor)"; exit 1; }
grep -q '^REGISTRO_TOKEN_MOTOR=' .env 2>/dev/null || echo "⚠️ No veo REGISTRO_TOKEN_MOTOR en .env; si el motor pide token, fallará la lectura"

echo "== 1. Archivos en $D"
mkdir -p "$D/datos"
echo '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' | base64 -d | tar xz -C "$D"
grep -q 'def guardar' "$D/historial.py" || { echo "❌ Archivo incompleto"; exit 1; }

echo "== 2. Servicio en docker-compose.override.yml"
O=docker-compose.override.yml
if grep -q '^  historial:' "$O" 2>/dev/null; then
  echo "   ya estaba agregado"
else
  [ -f "$O" ] && cp "$O" "$O.bak.$(date +%s)" || echo "services:" > "$O"
  grep -q '^services:' "$O" || { echo "❌ $O no tiene 'services:'; no cambié nada"; exit 1; }
  cat >> "$O" <<'YML'
  historial:
    build: ./historial
    restart: unless-stopped
    volumes:
      - ./registro/config.toml:/config/config.toml:ro
      - ./historial/datos:/app/datos
    environment:
      - REGISTRO_TOKEN_MOTOR=${REGISTRO_TOKEN_MOTOR:-}
YML
  if ! docker compose config -q; then
    B2=$(ls -t "$O".bak.* 2>/dev/null | head -1); [ -n "$B2" ] && cp "$B2" "$O"
    echo "❌ El compose quedó inválido; restauré $O"; exit 1
  fi
fi

echo "== 3. Arrancar SOLO el historial"
docker compose up -d --build --no-deps historial
sleep 3

echo "== 4. Prueba de lectura (no guarda nada)"
docker compose exec -T historial python historial.py --probar || echo "⚠️ La lectura falló: pega esta salida en el chat"

cat <<'FIN'

✅ Historial instalado. Guarda un snapshot cada 5 min de 9:25 a 16:05 ET.
Comandos útiles:
  docker compose logs -f historial                                   # ver cómo guarda
  docker compose exec historial python historial.py --resumen        # snapshots por día
  docker compose exec historial python historial.py --ahora          # guardar uno ya
Base: /opt/opciones/historial/datos/historial.db (inclúyela en tu respaldo)
FIN
